#include "ios_tex_override.h"

#include <ctype.h>
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>

#include "rsx_draw_engine.h"
#include "rsx_texture_layout.h"
#include "stb_image.h"

#define HD_TEX_MAX 4096u
#define PROMPT_MAX 256u
#define HDP_HEADER_BYTES 32u

typedef struct {
    u64 hash;
    u64 base_hash;
    u32 w, h, mips, data_off, file_size;
    int is_png;
    int is_hdp;
    int is_base;
    int loaded;
    int failed;
    u8* data; /* Cached only for base DDS entries needed by HDP deltas */
    u32 payload_bytes;
    char path[512];
} HDEntry;

typedef struct {
    u64 hash;
    u32 w, h;
    u8* rgba;
    int rgba_checked;
    u8* hdp;
    u32 hdp_size, hdp_w, hdp_h, hdp_mips;
    int hdp_checked;
    char path[512];
} PromptEntry;

typedef struct {
    int scanned;
    u32 count;
    PromptEntry entries[PROMPT_MAX];
} PromptList;

static HDEntry s_hd[HD_TEX_MAX];
static u32 s_hd_count;
static int s_hd_enabled;
static u64 s_hd_budget_bytes = 512ull << 20;
static u64 s_hd_budget_used;
static int s_prompt_style = BAKUGAN_PROMPT_PLAYSTATION;
static PromptList s_prompts[3];
static unsigned s_hd_hits;
static unsigned s_prompt_hits;

static u32 rd32(const u8* p)
{
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

static u64 rd64(const u8* p)
{
    return (u64)rd32(p) | ((u64)rd32(p + 4) << 32);
}

static u64 fnv1a64(u64 h, const u8* p, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        h ^= (u64)p[i];
        h *= 0x100000001b3ULL;
    }
    return h;
}

static u64 tex_content_hash(const u8* src, u32 w, u32 h, u32 rsx_fmt, u32 pitch)
{
    rsx_tex_layout tl;
    rsx_texture_layout_pitched(rsx_fmt, w, h, pitch, &tl);
    u64 hv = 0xcbf29ce484222325ULL;
    u8 hdr[12];
    const u32 bf = tl.base_format;
    hdr[0] = (u8)w;         hdr[1] = (u8)(w >> 8);
    hdr[2] = (u8)(w >> 16); hdr[3] = (u8)(w >> 24);
    hdr[4] = (u8)h;         hdr[5] = (u8)(h >> 8);
    hdr[6] = (u8)(h >> 16); hdr[7] = (u8)(h >> 24);
    hdr[8] = (u8)bf;        hdr[9] = (u8)(bf >> 8);
    hdr[10] = (u8)(bf >> 16); hdr[11] = (u8)(bf >> 24);
    hv = fnv1a64(hv, hdr, sizeof hdr);
    if (!tl.compressed && !tl.swizzled) {
        const u32 tight = w * tl.bytes_per_texel;
        for (u32 y = 0; y < h; y++)
            hv = fnv1a64(hv, src + (size_t)y * tl.row_bytes, tight);
    } else if (tl.compressed) {
        const u32 tight = ((w + 3u) / 4u) * tl.block_bytes;
        for (u32 by = 0; by < tl.rows; by++)
            hv = fnv1a64(hv, src + (size_t)by * tl.row_bytes, tight);
    } else {
        hv = fnv1a64(hv, src, tl.face_bytes);
    }
    return hv;
}

static int parse_hex16(const char* s, u64* out)
{
    if (!s || strlen(s) < 16)
        return 0;
    u64 v = 0;
    for (size_t i = 0; i < 16; i++) {
        const unsigned char c = (unsigned char)s[i];
        u64 d;
        if (c >= '0' && c <= '9') d = (u64)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (u64)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') d = (u64)(c - 'A' + 10);
        else return 0;
        v = (v << 4) | d;
    }
    *out = v;
    return 1;
}

static int ext_eq(const char* name, const char* ext)
{
    const size_t nl = strlen(name), el = strlen(ext);
    if (nl <= el)
        return 0;
    return strcasecmp(name + nl - el, ext) == 0;
}

static u32 full_mips_count(u32 w, u32 h)
{
    u32 levels = 1u;
    while ((w > 1u || h > 1u) && levels < RSX_MAX_TEXTURE_LEVELS) {
        w = w > 1u ? (w >> 1) : 1u;
        h = h > 1u ? (h >> 1) : 1u;
        levels++;
    }
    return levels;
}

static u32 bc7_chain_bytes(u32 w, u32 h, u32 mips)
{
    u64 total = 0;
    for (u32 m = 0; m < mips; m++) {
        const u32 mw = w > (1u << m) ? (w >> m) : 1u;
        const u32 mh = h > (1u << m) ? (h >> m) : 1u;
        total += (u64)((mw + 3u) / 4u) * ((mh + 3u) / 4u) * 16u;
    }
    return total > 0xFFFFFFFFull ? 0u : (u32)total;
}

static int parse_dds_bc7(const u8* h, u32 head_bytes, u64 file_bytes,
                         u32* w, u32* hh, u32* mips, u32* off)
{
    if (head_bytes < 128u || memcmp(h, "DDS ", 4) != 0)
        return 0;
    const u32 height = rd32(h + 12);
    const u32 width = rd32(h + 16);
    u32 levels = rd32(h + 28);
    const u32 fourcc = rd32(h + 84);
    u32 data_off = 128u;
    if (fourcc == 0x30315844u) { /* DX10 */
        if (head_bytes < 148u)
            return 0;
        const u32 dxgi = rd32(h + 128);
        /* DXGI_FORMAT_BC7_UNORM = 98, DXGI_FORMAT_BC7_UNORM_SRGB = 99 */
        if (dxgi != 98u && dxgi != 99u)
            return 0;
        data_off = 148u;
    } else if (fourcc != 0x20374342u) { /* 'BC7 ' */
        return 0;
    }
    if (!width || !height || width > 8192u || height > 8192u)
        return 0;
    if (!levels)
        levels = 1u;
    const u32 allowed = full_mips_count(width, height);
    if (levels > allowed)
        levels = allowed;
    const u32 needed = bc7_chain_bytes(width, height, levels);
    if (!needed || (u64)data_off + needed > file_bytes)
        return 0;
    *w = width;
    *hh = height;
    *mips = levels;
    *off = data_off;
    return 1;
}

static int parse_hdp(const u8* h, u32 head_bytes, u64 file_bytes,
                     u64* base_hash, u32* w, u32* hh, u32* mips, u32* count)
{
    if (head_bytes < HDP_HEADER_BYTES || memcmp(h, "HDP1", 4) != 0)
        return 0;
    const u32 width = rd32(h + 16);
    const u32 height = rd32(h + 20);
    const u32 levels = rd32(h + 24);
    const u32 n = rd32(h + 28);
    if (!width || !height || width > 8192u || height > 8192u)
        return 0;
    const u32 allowed = full_mips_count(width, height);
    if (!levels || levels > allowed)
        return 0;
    if (HDP_HEADER_BYTES + (u64)n * 20u > file_bytes)
        return 0;
    if (base_hash)
        *base_hash = rd64(h + 8);
    *w = width;
    *hh = height;
    *mips = levels;
    if (count)
        *count = n;
    return 1;
}

static void apply_hdp_to_bc7(u8* dst, u32 dst_bytes, const u8* hdp, u32 hdp_size)
{
    if (!dst || !hdp || hdp_size < HDP_HEADER_BYTES)
        return;
    const u32 count = rd32(hdp + 28);
    if (HDP_HEADER_BYTES + (u64)count * 20u > (u64)hdp_size)
        return;
    const u64 blocks = dst_bytes / 16u;
    const u8* rec = hdp + HDP_HEADER_BYTES;
    for (u32 i = 0; i < count; i++, rec += 20u) {
        const u32 idx = rd32(rec);
        if ((u64)idx < blocks)
            memcpy(dst + (size_t)idx * 16u, rec + 4u, 16u);
    }
}

static u8* read_file_bytes(const char* path, u32* out_size, u32 max_bytes)
{
    FILE* f = fopen(path, "rb");
    if (!f)
        return NULL;
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        return NULL;
    }
    const long fsz = ftell(f);
    if (fsz <= 0 || (u64)fsz > max_bytes || fseek(f, 0, SEEK_SET) != 0) {
        fclose(f);
        return NULL;
    }
    u8* buf = (u8*)malloc((size_t)fsz);
    if (!buf) {
        fclose(f);
        return NULL;
    }
    const size_t rd = fread(buf, 1, (size_t)fsz, f);
    fclose(f);
    if (rd != (size_t)fsz) {
        free(buf);
        return NULL;
    }
    *out_size = (u32)fsz;
    return buf;
}

static HDEntry* find_hd_entry(u64 hash)
{
    for (u32 i = 0; i < s_hd_count; i++) {
        if (s_hd[i].hash == hash)
            return &s_hd[i];
    }
    return NULL;
}

static int ensure_hd_loaded(HDEntry* e)
{
    if (!e || e->failed)
        return 0;
    if (e->loaded)
        return e->data != NULL;

    e->loaded = 1;
    if (e->is_png) {
        u32 fsz = 0;
        u8* raw = read_file_bytes(e->path, &fsz, 64u << 20);
        if (!raw) { e->failed = 1; return 0; }
        int pw = 0, ph = 0, comp = 0;
        u8* rgba = stbi_load_from_memory(raw, (int)fsz, &pw, &ph, &comp, 4);
        free(raw);
        if (!rgba || (u32)pw != e->w || (u32)ph != e->h) {
            if (rgba) stbi_image_free(rgba);
            e->failed = 1;
            return 0;
        }
        const u64 need = (u64)e->w * e->h * 4u;
        if (s_hd_budget_used + need > s_hd_budget_bytes) {
            stbi_image_free(rgba);
            e->failed = 1;
            return 0;
        }
        e->data = rgba;
        e->payload_bytes = (u32)need;
        s_hd_budget_used += need;
        return 1;
    }

    if (e->is_hdp) {
        HDEntry* base = find_hd_entry(e->base_hash);
        if (!base || base == e || base->is_png || base->is_hdp || !ensure_hd_loaded(base) ||
            base->w != e->w || base->h != e->h || base->mips != e->mips) {
            e->failed = 1;
            return 0;
        }
        u32 hdp_sz = 0;
        u8* hdp = read_file_bytes(e->path, &hdp_sz, 64u << 20);
        if (!hdp) { e->failed = 1; return 0; }
        if (s_hd_budget_used + base->payload_bytes > s_hd_budget_bytes) {
            free(hdp);
            e->failed = 1;
            return 0;
        }
        u8* copy = (u8*)malloc(base->payload_bytes);
        if (!copy) { free(hdp); e->failed = 1; return 0; }
        memcpy(copy, base->data, base->payload_bytes);
        apply_hdp_to_bc7(copy, base->payload_bytes, hdp, hdp_sz);
        free(hdp);
        e->data = copy;
        e->payload_bytes = base->payload_bytes;
        s_hd_budget_used += base->payload_bytes;
        return 1;
    }

    u32 fsz = 0;
    u8* raw = read_file_bytes(e->path, &fsz, 128u << 20);
    if (!raw) { e->failed = 1; return 0; }
    u32 fw = 0, fh = 0, fmips = 0, doff = 0;
    if (!parse_dds_bc7(raw, fsz, (u64)fsz, &fw, &fh, &fmips, &doff)) {
        free(raw);
        e->failed = 1;
        return 0;
    }
    const u32 bytes = bc7_chain_bytes(fw, fh, fmips);
    if (s_hd_budget_used + bytes > s_hd_budget_bytes) {
        free(raw);
        e->failed = 1;
        return 0;
    }
    u8* copy = (u8*)malloc(bytes);
    if (!copy) { free(raw); e->failed = 1; return 0; }
    memcpy(copy, raw + doff, bytes);
    free(raw);
    e->w = fw;
    e->h = fh;
    e->mips = fmips;
    e->data = copy;
    e->payload_bytes = bytes;
    s_hd_budget_used += bytes;
    return 1;
}

static int stream_hd_payload(HDEntry* e, const u8** out_data,
                             u32* out_w, u32* out_h, u32* out_mips,
                             int* out_is_bc7, void** out_free_ptr)
{
    if (!e || e->failed)
        return 0;
    if (e->is_base) {
        if (!ensure_hd_loaded(e))
            return 0;
        *out_data = e->data;
        *out_w = e->w;
        *out_h = e->h;
        *out_mips = e->mips;
        *out_is_bc7 = 1;
        *out_free_ptr = NULL;
        return 1;
    }
    if (e->is_png) {
        u32 fsz = 0;
        u8* raw = read_file_bytes(e->path, &fsz, 64u << 20);
        if (!raw) { e->failed = 1; return 0; }
        int pw = 0, ph = 0, comp = 0;
        u8* rgba = stbi_load_from_memory(raw, (int)fsz, &pw, &ph, &comp, 4);
        free(raw);
        if (!rgba || (u32)pw != e->w || (u32)ph != e->h) {
            if (rgba) stbi_image_free(rgba);
            e->failed = 1;
            return 0;
        }
        *out_data = rgba;
        *out_w = e->w;
        *out_h = e->h;
        *out_mips = 1u;
        *out_is_bc7 = 0;
        *out_free_ptr = rgba;
        return 1;
    }
    if (e->is_hdp) {
        HDEntry* base = find_hd_entry(e->base_hash);
        if (!base || base == e || base->is_png || base->is_hdp || !ensure_hd_loaded(base) ||
            base->w != e->w || base->h != e->h || base->mips != e->mips) {
            e->failed = 1;
            return 0;
        }
        u32 hdp_sz = 0;
        u8* hdp = read_file_bytes(e->path, &hdp_sz, 64u << 20);
        if (!hdp) { e->failed = 1; return 0; }
        u8* copy = (u8*)malloc(base->payload_bytes);
        if (!copy) { free(hdp); return 0; }
        memcpy(copy, base->data, base->payload_bytes);
        apply_hdp_to_bc7(copy, base->payload_bytes, hdp, hdp_sz);
        free(hdp);
        *out_data = copy;
        *out_w = e->w;
        *out_h = e->h;
        *out_mips = e->mips;
        *out_is_bc7 = 1;
        *out_free_ptr = copy;
        return 1;
    }

    u32 fsz = 0;
    u8* raw = read_file_bytes(e->path, &fsz, 128u << 20);
    if (!raw) { e->failed = 1; return 0; }
    u32 fw = 0, fh = 0, fmips = 0, doff = 0;
    if (!parse_dds_bc7(raw, fsz, (u64)fsz, &fw, &fh, &fmips, &doff)) {
        free(raw);
        e->failed = 1;
        return 0;
    }
    const u32 bytes = bc7_chain_bytes(fw, fh, fmips);
    memmove(raw, raw + doff, bytes);
    *out_data = raw;
    *out_w = fw;
    *out_h = fh;
    *out_mips = fmips;
    *out_is_bc7 = 1;
    *out_free_ptr = raw;
    return 1;
}

static void scan_hd_dir(const char* dir_path)
{
    DIR* d = opendir(dir_path);
    if (!d)
        return;
    struct dirent* ent;
    while ((ent = readdir(d)) != NULL) {
        if (s_hd_count >= HD_TEX_MAX)
            break;
        const char* name = ent->d_name;
        if (name[0] == '.')
            continue;
        u64 hash = 0;
        if (!parse_hex16(name, &hash))
            continue;
        const int is_dds = ext_eq(name, ".dds");
        const int is_hdp = ext_eq(name, ".hdp");
        const int is_png = ext_eq(name, ".png");
        if (!is_dds && !is_hdp && !is_png)
            continue;
        if (find_hd_entry(hash))
            continue;

        char full[512];
        snprintf(full, sizeof full, "%s/%s", dir_path, name);
        u8 head[148];
        FILE* f = fopen(full, "rb");
        if (!f)
            continue;
        const size_t rd = fread(head, 1, sizeof head, f);
        fseek(f, 0, SEEK_END);
        const long fsz = ftell(f);
        fclose(f);
        if (fsz <= 0)
            continue;

        u32 fw = 0, fh = 0, fmips = 1, doff = 0;
        u64 base_hash = 0;
        if (is_dds) {
            if (!parse_dds_bc7(head, (u32)(rd < 148 ? rd : 148), (u64)fsz, &fw, &fh, &fmips, &doff))
                continue;
        } else if (is_hdp) {
            u32 cnt = 0;
            if (!parse_hdp(head, (u32)rd, (u64)fsz, &base_hash, &fw, &fh, &fmips, &cnt))
                continue;
        } else {
            int pw = 0, ph = 0, comp = 0;
            if (!stbi_info(full, &pw, &ph, &comp) || pw <= 0 || ph <= 0)
                continue;
            fw = (u32)pw;
            fh = (u32)ph;
        }

        HDEntry* e = &s_hd[s_hd_count++];
        memset(e, 0, sizeof *e);
        e->hash = hash;
        e->base_hash = base_hash;
        e->w = fw;
        e->h = fh;
        e->mips = fmips;
        e->data_off = doff;
        e->file_size = (u32)fsz;
        e->is_png = is_png;
        e->is_hdp = is_hdp;
        snprintf(e->path, sizeof e->path, "%s", full);
    }
    closedir(d);
}

static void scan_prompt_dir(int style, const char* dir_path)
{
    PromptList* pl = &s_prompts[style];
    DIR* d = opendir(dir_path);
    if (!d)
        return;
    pl->scanned = 1;
    struct dirent* ent;
    while ((ent = readdir(d)) != NULL) {
        if (pl->count >= PROMPT_MAX)
            break;
        const char* name = ent->d_name;
        u64 hash = 0;
        if (strlen(name) != 20 || !ext_eq(name, ".png") || !parse_hex16(name, &hash))
            continue;
        int dup = 0;
        for (u32 i = 0; i < pl->count; i++) {
            if (pl->entries[i].hash == hash) { dup = 1; break; }
        }
        if (dup)
            continue;
        int pw = 0, ph = 0, comp = 0;
        char full[512];
        snprintf(full, sizeof full, "%s/%s", dir_path, name);
        if (!stbi_info(full, &pw, &ph, &comp) || pw <= 0 || ph <= 0)
            continue;
        PromptEntry* pe = &pl->entries[pl->count++];
        memset(pe, 0, sizeof *pe);
        pe->hash = hash;
        pe->w = (u32)pw;
        pe->h = (u32)ph;
        snprintf(pe->path, sizeof pe->path, "%s", full);
    }
    closedir(d);
}

static PromptEntry* find_prompt_entry(int style, u64 hash, u32 w, u32 h)
{
    if (style != BAKUGAN_PROMPT_XBOX && style != BAKUGAN_PROMPT_NINTENDO)
        return NULL;
    PromptList* pl = &s_prompts[style];
    for (u32 i = 0; i < pl->count; i++) {
        PromptEntry* e = &pl->entries[i];
        if (e->hash == hash && e->w == w && e->h == h)
            return e;
    }
    return NULL;
}

static int ensure_prompt_rgba(PromptEntry* e)
{
    if (e->rgba_checked)
        return e->rgba != NULL;
    e->rgba_checked = 1;
    u32 fsz = 0;
    u8* raw = read_file_bytes(e->path, &fsz, 16u << 20);
    if (!raw)
        return 0;
    int pw = 0, ph = 0, comp = 0;
    u8* rgba = stbi_load_from_memory(raw, (int)fsz, &pw, &ph, &comp, 4);
    free(raw);
    if (!rgba || (u32)pw != e->w || (u32)ph != e->h) {
        if (rgba) stbi_image_free(rgba);
        return 0;
    }
    e->rgba = rgba;
    return 1;
}

static const u8* lookup_prompt_hdp(PromptEntry* e, u32 hd_w, u32 hd_h, u32 hd_mips, u32* out_size)
{
    if (!e->hdp_checked) {
        e->hdp_checked = 1;
        const size_t plen = strlen(e->path);
        if (plen > 4 && plen < sizeof(e->path) && strcasecmp(e->path + plen - 4, ".png") == 0) {
            char hpath[512];
            memcpy(hpath, e->path, plen - 4);
            memcpy(hpath + plen - 4, ".hdp", 5);
            u32 fsz = 0;
            u8* buf = read_file_bytes(hpath, &fsz, 64u << 20);
            if (buf) {
                u32 pw = 0, ph = 0, pm = 0, pc = 0;
                if (parse_hdp(buf, fsz, (u64)fsz, NULL, &pw, &ph, &pm, &pc)) {
                    e->hdp = buf;
                    e->hdp_size = fsz;
                    e->hdp_w = pw;
                    e->hdp_h = ph;
                    e->hdp_mips = pm;
                } else {
                    free(buf);
                }
            }
        }
    }
    if (e->hdp && e->hdp_w == hd_w && e->hdp_h == hd_h && e->hdp_mips == hd_mips) {
        if (out_size) *out_size = e->hdp_size;
        return e->hdp;
    }
    return NULL;
}

static int tex_override_callback(
    const u8* src, u32 w, u32 h, u32 rsx_fmt, u32 pitch, int cube,
    u32* out_be_fmt, u32* out_w, u32* out_h, u32* out_mips,
    const u8** out_data, u32* out_is_bc7, int* out_prompt_eligible,
    void** out_free_ptr)
{
    if (cube || !src || !w || !h)
        return 0;

    const u64 hash = tex_content_hash(src, w, h, rsx_fmt, pitch);
    const int style = __atomic_load_n(&s_prompt_style, __ATOMIC_RELAXED);

    PromptEntry* xbox_pe = find_prompt_entry(BAKUGAN_PROMPT_XBOX, hash, w, h);
    PromptEntry* nint_pe = find_prompt_entry(BAKUGAN_PROMPT_NINTENDO, hash, w, h);
    const int prompt_eligible = (xbox_pe != NULL || nint_pe != NULL);
    if (out_prompt_eligible)
        *out_prompt_eligible = prompt_eligible;

    HDEntry* hd = s_hd_enabled ? find_hd_entry(hash) : NULL;
    if (hd && (u64)hd->w * h != (u64)hd->h * w)
        hd = NULL;

    PromptEntry* active_pe = (style == BAKUGAN_PROMPT_XBOX) ? xbox_pe :
                             (style == BAKUGAN_PROMPT_NINTENDO) ? nint_pe : NULL;

    if (hd && active_pe && !hd->is_png) {
        const u8* bdata = NULL;
        u32 bw = 0, bh = 0, bmips = 1;
        int is_bc7 = 1;
        void* bfree = NULL;
        const u8* hdp = NULL;
        u32 hdp_sz = 0;
        if (hd->is_base && ensure_hd_loaded(hd)) {
            bdata = hd->data;
            bw = hd->w; bh = hd->h; bmips = hd->mips;
        } else if (!hd->is_base && stream_hd_payload(hd, &bdata, &bw, &bh, &bmips, &is_bc7, &bfree)) {
        }
        if (bdata && is_bc7 &&
            (hdp = lookup_prompt_hdp(active_pe, bw, bh, bmips, &hdp_sz)) != NULL) {
            const u32 payload_bytes = bc7_chain_bytes(bw, bh, bmips);
            u8* copy = bfree ? (u8*)bfree : (u8*)malloc(payload_bytes);
            if (copy) {
                if (!bfree)
                    memcpy(copy, bdata, payload_bytes);
                apply_hdp_to_bc7(copy, payload_bytes, hdp, hdp_sz);
                *out_be_fmt = RSX_BE_FMT_BC7;
                *out_w = bw;
                *out_h = bh;
                *out_mips = bmips;
                *out_data = copy;
                *out_is_bc7 = 1u;
                *out_free_ptr = copy;
                __atomic_fetch_add(&s_prompt_hits, 1u, __ATOMIC_RELAXED);
                return 1;
            }
        }
        if (bfree) free(bfree);
    }

    if (active_pe && ensure_prompt_rgba(active_pe)) {
        *out_be_fmt = RSX_BE_FMT_R8G8B8A8;
        *out_w = active_pe->w;
        *out_h = active_pe->h;
        *out_mips = 1u;
        *out_data = active_pe->rgba;
        *out_is_bc7 = 0u;
        *out_free_ptr = NULL;
        __atomic_fetch_add(&s_prompt_hits, 1u, __ATOMIC_RELAXED);
        return 1;
    }

    if (hd) {
        const u8* hdata = NULL;
        u32 hw = 0, hh = 0, hmips = 1;
        int is_bc7 = 0;
        void* hfree = NULL;
        if (stream_hd_payload(hd, &hdata, &hw, &hh, &hmips, &is_bc7, &hfree)) {
            *out_be_fmt = is_bc7 ? RSX_BE_FMT_BC7 : RSX_BE_FMT_R8G8B8A8;
            *out_w = hw;
            *out_h = hh;
            *out_mips = hmips;
            *out_data = hdata;
            *out_is_bc7 = is_bc7 ? 1u : 0u;
            *out_free_ptr = hfree;
            __atomic_fetch_add(&s_hd_hits, 1u, __ATOMIC_RELAXED);
            return 1;
        }
    }

    return 0;
}

void bakugan_ios_tex_override_init(const char* docs_dir, const char* bundle_dir,
                                   int hd_enabled, int prompt_style)
{
    s_hd_enabled = hd_enabled ? 1 : 0;
    s_hd_count = 0;
    s_hd_budget_used = 0;
    memset(s_prompts, 0, sizeof s_prompts);
    __atomic_store_n(&s_prompt_style, prompt_style, __ATOMIC_RELAXED);

    const char* env_b = getenv("PS3_HD_TEX_BUDGET_MB");
    if (env_b && *env_b) {
        const u64 mb = strtoull(env_b, NULL, 10);
        if (mb >= 16u)
            s_hd_budget_bytes = mb << 20;
    }

    if (docs_dir && *docs_dir) {
        const char* hd_roots[] = {
            "%s/hd_textures",
            "%s/mods/hd_textures",
            "%s/game/hd_textures",
        };
        char path[512];
        for (size_t i = 0; i < sizeof hd_roots / sizeof hd_roots[0]; i++) {
            snprintf(path, sizeof path, hd_roots[i], docs_dir);
            scan_hd_dir(path);
        }
        const char* bp_roots[] = {
            "%s/button_prompts",
            "%s/mods/button_prompts",
            "%s/game/button_prompts",
        };
        for (size_t i = 0; i < sizeof bp_roots / sizeof bp_roots[0]; i++) {
            snprintf(path, sizeof path, "%s/xbox", bp_roots[i]);
            char xbox_p[512], nint_p[512];
            snprintf(xbox_p, sizeof xbox_p, path, docs_dir);
            if (!s_prompts[BAKUGAN_PROMPT_XBOX].count)
                scan_prompt_dir(BAKUGAN_PROMPT_XBOX, xbox_p);
            snprintf(path, sizeof path, "%s/nintendo", bp_roots[i]);
            snprintf(nint_p, sizeof nint_p, path, docs_dir);
            if (!s_prompts[BAKUGAN_PROMPT_NINTENDO].count)
                scan_prompt_dir(BAKUGAN_PROMPT_NINTENDO, nint_p);
        }
    }

    if (bundle_dir && *bundle_dir) {
        char path[512];
        snprintf(path, sizeof path, "%s/hd_textures", bundle_dir);
        scan_hd_dir(path);
        if (!s_prompts[BAKUGAN_PROMPT_XBOX].count) {
            snprintf(path, sizeof path, "%s/button_prompts/xbox", bundle_dir);
            scan_prompt_dir(BAKUGAN_PROMPT_XBOX, path);
        }
        if (!s_prompts[BAKUGAN_PROMPT_NINTENDO].count) {
            snprintf(path, sizeof path, "%s/button_prompts/nintendo", bundle_dir);
            scan_prompt_dir(BAKUGAN_PROMPT_NINTENDO, path);
        }
    }

    for (u32 i = 0; i < s_hd_count; i++) {
        if (s_hd[i].is_hdp && s_hd[i].base_hash) {
            HDEntry* base = find_hd_entry(s_hd[i].base_hash);
            if (base && !base->is_hdp && !base->is_png)
                base->is_base = 1;
        }
    }

    rsx_draw_engine_set_tex_override(tex_override_callback);
    fprintf(stderr, "[tex_override] hd=%s (%u assets, %llu MB budget) prompts=(xbox=%u, nintendo=%u) style=%d\n",
            s_hd_enabled ? "on" : "off", s_hd_count,
            (unsigned long long)(s_hd_budget_bytes >> 20),
            s_prompts[BAKUGAN_PROMPT_XBOX].count,
            s_prompts[BAKUGAN_PROMPT_NINTENDO].count,
            prompt_style);
}

void bakugan_ios_set_button_prompts(int style)
{
    if (style < BAKUGAN_PROMPT_PLAYSTATION || style > BAKUGAN_PROMPT_NINTENDO)
        style = BAKUGAN_PROMPT_PLAYSTATION;
    if (__atomic_exchange_n(&s_prompt_style, style, __ATOMIC_RELAXED) != style)
        rsx_draw_engine_bump_prompt_gen();
}

int bakugan_ios_get_button_prompts(void)
{
    return __atomic_load_n(&s_prompt_style, __ATOMIC_RELAXED);
}

void bakugan_ios_tex_override_stats(unsigned* hd_files,
                                    unsigned* xbox_files,
                                    unsigned* nintendo_files,
                                    unsigned* hd_hits,
                                    unsigned* prompt_hits)
{
    if (hd_files) *hd_files = s_hd_count;
    if (xbox_files) *xbox_files = s_prompts[BAKUGAN_PROMPT_XBOX].count;
    if (nintendo_files) *nintendo_files = s_prompts[BAKUGAN_PROMPT_NINTENDO].count;
    if (hd_hits) *hd_hits = __atomic_load_n(&s_hd_hits, __ATOMIC_RELAXED);
    if (prompt_hits) *prompt_hits = __atomic_load_n(&s_prompt_hits, __ATOMIC_RELAXED);
}
