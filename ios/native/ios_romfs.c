#if !defined(__APPLE__) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif

#include "ios_romfs.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct {
    uint64_t a;
    uint64_t b;
    uint32_t name;
    uint16_t nlen;
    uint8_t type;
    uint8_t flags;
} __attribute__((packed)) dm_romfs_ent_t;

_Static_assert(sizeof(dm_romfs_ent_t) == 24, "DMROMFS1 entry must be 24 bytes");

typedef struct {
    int fd;
    uint64_t n;
    dm_romfs_ent_t* ents;
    const char* names;
} dm_romfs_img_t;

static dm_romfs_img_t* s_romfs = NULL;

static int pread_exact(int fd, void* buf, size_t size, off_t off)
{
    size_t got = 0;
    while (got < size) {
        ssize_t r = pread(fd, (char*)buf + got, size - got, off + (off_t)got);
        if (r < 0 && errno == EINTR)
            continue;
        if (r <= 0)
            return 0;
        got += (size_t)r;
    }
    return 1;
}

static dm_romfs_img_t* romfs_open_internal(const char* path)
{
    if (!path || !*path)
        return NULL;
    int fd = open(path, O_RDONLY);
    if (fd < 0)
        return NULL;

    struct stat st;
    uint8_t h[32];
    dm_romfs_img_t* m = NULL;
    if (fstat(fd, &st) != 0 || st.st_size < (off_t)sizeof h || !pread_exact(fd, h, sizeof h, 0))
        goto fail;
    if (memcmp(h, "DMROMFS1", 8) != 0)
        goto fail;

    uint64_t ioff = 0, isz = 0, n = 0;
    memcpy(&ioff, h + 8, 8);
    memcpy(&isz, h + 16, 8);
    memcpy(&n, h + 24, 8);
    if (!n || n > UINT32_MAX || ioff < sizeof h || ioff > (uint64_t)st.st_size ||
        isz != (uint64_t)st.st_size - ioff || isz > SIZE_MAX || n > isz / sizeof(dm_romfs_ent_t))
        goto fail;

    m = (dm_romfs_img_t*)calloc(1, sizeof *m);
    if (!m)
        goto fail;
    m->fd = fd;
    m->ents = (dm_romfs_ent_t*)malloc((size_t)isz);
    if (!m->ents || !pread_exact(fd, m->ents, (size_t)isz, (off_t)ioff))
        goto fail;
    m->n = n;
    m->names = (const char*)m->ents + (size_t)n * sizeof(dm_romfs_ent_t);

    const uint64_t pool = isz - n * sizeof(dm_romfs_ent_t);
    uint64_t next_child = 1;
    if (m->ents[0].type != 0 || m->ents[0].nlen != 0)
        goto fail;

    for (uint64_t k = 0; k < n; k++) {
        const dm_romfs_ent_t* x = &m->ents[k];
        if ((uint64_t)x->name + x->nlen > pool || x->type > 1 || x->flags > (x->type ? 1u : 0u))
            goto fail;
        const char* nm = m->names + x->name;
        if (k && (!x->nlen || x->nlen > 0x300 || memchr(nm, 0, x->nlen) || memchr(nm, '/', x->nlen)))
            goto fail;
        if (x->type) {
            if (x->a < sizeof h || x->a > ioff || x->b > ioff - x->a)
                goto fail;
        } else {
            if (x->a != next_child || x->a <= k || x->a > n || x->b > n - x->a)
                goto fail;
            next_child += x->b;
        }
    }
    if (next_child != n)
        goto fail;
    return m;

fail:
    if (m) {
        close(m->fd);
        free(m->ents);
        free(m);
    } else {
        close(fd);
    }
    return NULL;
}

void bakugan_ios_romfs_unmount(void)
{
    if (!s_romfs)
        return;
    close(s_romfs->fd);
    free(s_romfs->ents);
    free(s_romfs);
    s_romfs = NULL;
}

int bakugan_ios_romfs_mount(const char* img_path)
{
    bakugan_ios_romfs_unmount();
    s_romfs = romfs_open_internal(img_path);
    return s_romfs ? 0 : -1;
}

int bakugan_ios_romfs_is_mounted(void)
{
    return s_romfs != NULL ? 1 : 0;
}

static int find_child(const dm_romfs_img_t* m, uint32_t dir_idx, const char* comp, size_t clen,
                      uint32_t* out_idx)
{
    const dm_romfs_ent_t* dir = &m->ents[dir_idx];
    if (dir->type != 0 || dir->b == 0)
        return 0;

    uint64_t lo = 0;
    uint64_t hi = dir->b;
    while (lo < hi) {
        const uint64_t mid = lo + ((hi - lo) >> 1);
        const dm_romfs_ent_t* e = &m->ents[dir->a + mid];
        const size_t minl = clen < e->nlen ? clen : e->nlen;
        const int cmp = memcmp(comp, m->names + e->name, minl);
        if (cmp < 0 || (cmp == 0 && clen < e->nlen)) {
            hi = mid;
        } else if (cmp > 0 || (cmp == 0 && clen > e->nlen)) {
            lo = mid + 1;
        } else {
            *out_idx = (uint32_t)(dir->a + mid);
            return 1;
        }
    }

    // Fallback for Windows-case dumps vs guest paths.
    for (uint64_t i = 0; i < dir->b; i++) {
        const dm_romfs_ent_t* e = &m->ents[dir->a + i];
        if (e->nlen == clen && strncasecmp(comp, m->names + e->name, clen) == 0) {
            *out_idx = (uint32_t)(dir->a + i);
            return 1;
        }
    }
    return 0;
}

int bakugan_ios_romfs_lookup(const char* rel_path, uint32_t* out_idx, int* out_is_dir,
                             uint64_t* out_off, uint64_t* out_size)
{
    const dm_romfs_img_t* m = s_romfs;
    if (!m || !rel_path)
        return -1;

    uint32_t cur = 0;
    const char* p = rel_path;
    while (*p == '/' || *p == '\\')
        p++;

    while (*p) {
        const char* sep = p;
        while (*sep && *sep != '/' && *sep != '\\')
            sep++;
        const size_t clen = (size_t)(sep - p);
        if (clen == 0 || (clen == 1 && p[0] == '.')) {
            p = (*sep) ? (sep + 1) : sep;
            continue;
        }
        if (clen == 2 && p[0] == '.' && p[1] == '.')
            return -1;
        if (m->ents[cur].type != 0)
            return -1;
        uint32_t next_idx = 0;
        if (!find_child(m, cur, p, clen, &next_idx))
            return -1;
        cur = next_idx;
        p = sep;
        while (*p == '/' || *p == '\\')
            p++;
    }

    const dm_romfs_ent_t* e = &m->ents[cur];
    if (out_idx)
        *out_idx = cur;
    if (out_is_dir)
        *out_is_dir = (e->type == 0) ? 1 : 0;
    if (out_off)
        *out_off = (e->type == 1) ? e->a : 0;
    if (out_size)
        *out_size = (e->type == 1) ? e->b : 0;
    return 0;
}

ssize_t bakugan_ios_romfs_pread(uint64_t file_off, uint64_t file_size, uint64_t pos,
                                void* buf, size_t nbytes)
{
    const dm_romfs_img_t* m = s_romfs;
    if (!m || !buf)
        return -1;
    if (pos >= file_size || nbytes == 0)
        return 0;
    const uint64_t avail = file_size - pos;
    size_t want = nbytes;
    if ((uint64_t)want > avail)
        want = (size_t)avail;

    size_t got = 0;
    while (got < want) {
        const ssize_t r = pread(m->fd, (char*)buf + got, want - got,
                                (off_t)(file_off + pos + (uint64_t)got));
        if (r < 0 && errno == EINTR)
            continue;
        if (r <= 0)
            return got > 0 ? (ssize_t)got : -1;
        got += (size_t)r;
    }
    return (ssize_t)got;
}

int bakugan_ios_romfs_dir_info(uint32_t dir_idx, uint32_t* out_first, uint32_t* out_count)
{
    const dm_romfs_img_t* m = s_romfs;
    if (!m || dir_idx >= m->n || m->ents[dir_idx].type != 0)
        return -1;
    if (out_first)
        *out_first = (uint32_t)m->ents[dir_idx].a;
    if (out_count)
        *out_count = (uint32_t)m->ents[dir_idx].b;
    return 0;
}

int bakugan_ios_romfs_entry_info(uint32_t idx, char* name_out, size_t cap,
                                 int* out_is_dir, uint64_t* out_size)
{
    const dm_romfs_img_t* m = s_romfs;
    if (!m || idx >= m->n)
        return -1;
    const dm_romfs_ent_t* e = &m->ents[idx];
    if (name_out && cap > 0) {
        size_t copy = e->nlen;
        if (copy >= cap)
            copy = cap - 1;
        memcpy(name_out, m->names + e->name, copy);
        name_out[copy] = '\0';
    }
    if (out_is_dir)
        *out_is_dir = (e->type == 0) ? 1 : 0;
    if (out_size)
        *out_size = (e->type == 1) ? e->b : 0;
    return 0;
}

int bakugan_ios_romfs_read_all(const char* rel_path, uint8_t** out_buf, size_t* out_size)
{
    if (!out_buf || !out_size)
        return -1;
    *out_buf = NULL;
    *out_size = 0;
    int is_dir = 0;
    uint64_t foff = 0, fsz = 0;
    if (bakugan_ios_romfs_lookup(rel_path, NULL, &is_dir, &foff, &fsz) != 0 || is_dir)
        return -1;
    if (fsz > (uint64_t)(256u << 20))
        return -1;
    uint8_t* buf = (uint8_t*)malloc(fsz ? (size_t)fsz : 1u);
    if (!buf)
        return -1;
    const ssize_t got = fsz ? bakugan_ios_romfs_pread(foff, fsz, 0, buf, (size_t)fsz) : 0;
    if (got < 0 || (uint64_t)got != fsz) {
        free(buf);
        return -1;
    }
    *out_buf = buf;
    *out_size = (size_t)fsz;
    return 0;
}

static void ensure_parent_dirs(const char* file_path)
{
    char dir[1200];
    snprintf(dir, sizeof dir, "%s", file_path);
    for (char* p = dir + 1; *p; ++p) {
        if (*p == '/') {
            *p = '\0';
            mkdir(dir, 0755);
            *p = '/';
        }
    }
}

int bakugan_ios_romfs_extract(const char* rel_path, const char* dst_path)
{
    if (!rel_path || !dst_path)
        return -1;
    int is_dir = 0;
    uint64_t foff = 0, fsz = 0;
    if (bakugan_ios_romfs_lookup(rel_path, NULL, &is_dir, &foff, &fsz) != 0 || is_dir)
        return -1;

    ensure_parent_dirs(dst_path);
    char part[1200];
    snprintf(part, sizeof part, "%s.part", dst_path);
    FILE* out = fopen(part, "wb");
    if (!out)
        return -1;

    uint8_t buf[65536];
    uint64_t pos = 0;
    int ok = 1;
    while (pos < fsz) {
        const ssize_t n = bakugan_ios_romfs_pread(foff, fsz, pos, buf, sizeof buf);
        if (n <= 0 || fwrite(buf, 1, (size_t)n, out) != (size_t)n) {
            ok = 0;
            break;
        }
        pos += (uint64_t)n;
    }
    if (fclose(out) != 0)
        ok = 0;
    if (!ok || rename(part, dst_path) != 0) {
        remove(part);
        return -1;
    }
    return 0;
}
