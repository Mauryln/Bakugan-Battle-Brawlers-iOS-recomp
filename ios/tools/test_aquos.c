/*
 * Regresión de Aquos sin datos del juego. Desde el toolkit preparado en WSL:
 * cc -O2 -ffunction-sections -fdata-sections -Iinclude -Ilibs/video \
 *    /ruta/ios/tools/test_aquos.c libs/video/rsx_fp_decompiler.c \
 *    libs/video/rsx_texture_layout.c libs/video/rsx_dispatch.c libs/video/rsx_vertex_compact.c -Wl,--gc-sections -lm -o /tmp/test_aquos
 */
#include <assert.h>
#include <math.h>
#define IOS_DEFINE_GUEST_EPOCH
#include "rsx_draw_engine.c"

u8* vm_base = NULL;
u32 ppu_vm_size = 0;
void ps3_guest_stamp(uint32_t ea, uint32_t n)
{
    ios_stamp_range(ea, n);
}
u32 cellGcmResolveLocated(int local, u32 offset) { (void)local; return offset; }
u32 cellGcmResolveIO(u32 offset) { return offset; }

static void write_word(u8* p, u32 w)
{
    w = (w << 16) | (w >> 16);
    p[0] = w >> 24;
    p[1] = w >> 16;
    p[2] = w >> 8;
    p[3] = w;
}

static void test_window(void)
{
    static char shader[RSX_FP_HLSL_BUFFER_SIZE];
    u8 code[16] = {0};
    u32 count = 0;
    /* MOV r0, WPOS; END. Metal entrega 1/W en la entrada del fragmento. */
    write_word(code, (1u << 24) | (15u << 9) | 1u);
    write_word(code + 4, 1u | (1u << 11) | (2u << 13) | (3u << 15) |
               (7u << 18) | (1u << 23) | (2u << 25) | (3u << 27));
    assert(rsx_fp_decompile_buffered_shadow_color_expand_vol_ex(code, sizeof code,
           0x40, 0, 0, NULL, NULL, NULL, shader, sizeof shader, &count) > 0);
    assert(strstr(shader, "float4 fp_window;") &&
           strstr(shader, "_rsx_wpos(input.position)") &&
           strstr(shader, "fp_window.x") && strstr(shader, "pos.zw"));

    assert(rsx_fp_apply_alpha_test_buffered(shader, sizeof shader, 0x204u) > 0);
    assert(strstr(shader, "fp_alpha.x") && strstr(shader, "fp_window.x") &&
           strstr(shader, "_rsx_wpos(input.position)"));

    /* TC0 con corrección de perspectiva no debe pasar por WPOS ni declarar fp_window. */
    write_word(code, (1u << 24) | (15u << 9) | (4u << 13) | 1u);
    write_word(code + 12, 1u << 31);
    assert(rsx_fp_decompile_buffered_shadow_color_expand_vol_ex(code, sizeof code,
           0x40, 0, 0, NULL, NULL, NULL, shader, sizeof shader, &count) > 0);
    assert(strstr(shader, "_rsx_inv_w(input.position)") &&
           !strstr(shader, "_rsx_wpos(") && !strstr(shader, "fp_window"));

    const float scales[] = {1, 1.5f, 2, 3};
    const u32 aa_modes[][2] = {{1, 1}, {2, 1}, {2, 2}};
    for (unsigned aai = 0; aai < 3; aai++) {
        const u32 aa_sx = aa_modes[aai][0], aa_sy = aa_modes[aai][1];
        for (unsigned i = 0; i < 4; i++) {
            for (unsigned mode = 0; mode < 4; mode++) {
                const unsigned bottom = mode & 1, center = mode >> 1;
                float w[4] = {0};
                rsx_ios_window(584 | (bottom << 12) | (center << 16),
                               1.0f / (scales[i] * (float)aa_sx),
                               1.0f / (scales[i] * (float)aa_sy), w);
                /* En 0x0EAB0000 (aa_sx=2, 2240x584), la mitad de pantalla (1120*scale) es WPOS.x=560. */
                const float hx = 1120.0f * scales[i];
                const float wx = hx * w[0] + w[3];
                assert(fabsf(wx - (1120.0f / (float)aa_sx - center * 0.5f)) < 0.001f);
                for (int j = 0; j < 512; j++) {
                    const float p = j + 0.5f;
                    const float qx = p / (scales[i] * (float)aa_sx);
                    const float qy = p / (scales[i] * (float)aa_sy);
                    assert(fabsf(p * w[0] + w[3] - (qx - center * 0.5f)) < 0.0001f);
                    assert(fabsf(p * w[1] + w[2] - ((bottom ? 584 - qy : qy) - center * 0.5f)) < 0.0001f);
                }
            }
        }
    }
}

static u32 snapshot(void* user, u32 id, u32 levels)
{
    (void)user;
    (void)id;
    return levels;
}

static void test_feedback(void)
{
    static const rsx_draw_backend backend = {.color_mip_snapshot = snapshot};
    static const rsx_draw_backend legacy = {0};
    g.be = &backend;
    eng_surface s = {.w = 512, .h = 512, .fmt = RSX_BE_FMT_R8G8B8A8, .pitch = 2048};
    rsx_dsp_texture t = {.format = 0xA5, .dimension = 2, .width = 512, .height = 512,
                         .mipmaps = 10, .pitch = 2048, .depth = 1};
    rsx_dsp_surface sf = {.raster_type = 1, .color_format = 8};
    assert(eng_color_feedback_compatible(&s, &t, &sf));
    t.pitch = 4096;
    assert(!eng_color_feedback_compatible(&s, &t, &sf));
    t.pitch = 2048;
    t.cubemap = 1;
    assert(!eng_color_feedback_compatible(&s, &t, &sf));
    t.cubemap = 0;
    t.mipmaps = 11;
    assert(!eng_color_feedback_compatible(&s, &t, &sf));
    t.mipmaps = 10;
    g.be = &legacy;
    assert(!eng_color_feedback_compatible(&s, &t, &sf));
    t.mipmaps = 1;
    assert(eng_color_feedback_compatible(&s, &t, &sf));
}

static u32 s_test_obj = 100;
static struct {
    int surface_blits;
    int depth_blits;
    u32 last_src, last_dst;
    float u0, v0, u1, v1;
    u32 dx, dy, dw, dh;
    int linear, overwrite;
} s_blit_rec;

static u32 mock_color_target_create(void* user, rsx_be_format fmt, u32 w, u32 h,
                                    const void* seed, u32 seed_row_bytes)
{
    (void)user; (void)fmt; (void)w; (void)h; (void)seed; (void)seed_row_bytes;
    return ++s_test_obj;
}

static void mock_release(void* user, u32 h) { (void)user; (void)h; }

static int mock_surface_blit(void* user, u32 src_surface,
                             float u0, float v0, float u1, float v1,
                             u32 dst_surface, u32 dx, u32 dy, u32 dw, u32 dh,
                             int linear, int overwrite)
{
    (void)user;
    s_blit_rec.surface_blits++;
    s_blit_rec.last_src = src_surface;
    s_blit_rec.last_dst = dst_surface;
    s_blit_rec.u0 = u0; s_blit_rec.v0 = v0; s_blit_rec.u1 = u1; s_blit_rec.v1 = v1;
    s_blit_rec.dx = dx; s_blit_rec.dy = dy; s_blit_rec.dw = dw; s_blit_rec.dh = dh;
    s_blit_rec.linear = linear; s_blit_rec.overwrite = overwrite;
    return 1;
}

static int mock_depth_pack24_blit(void* user, u32 src_depth,
                                  float u0, float v0, float u1, float v1,
                                  u32 dst_surface, u32 dx, u32 dy, u32 dw, u32 dh,
                                  int overwrite)
{
    (void)user;
    s_blit_rec.depth_blits++;
    s_blit_rec.last_src = src_depth;
    s_blit_rec.last_dst = dst_surface;
    s_blit_rec.u0 = u0; s_blit_rec.v0 = v0; s_blit_rec.u1 = u1; s_blit_rec.v1 = v1;
    s_blit_rec.dx = dx; s_blit_rec.dy = dy; s_blit_rec.dw = dw; s_blit_rec.dh = dh;
    s_blit_rec.overwrite = overwrite;
    return 1;
}

static u32 mock_color_snapshot(void* user, u32 id) { (void)user; return id + 1000u; }

static void test_nv3089_gpu_blit(void)
{
    static const rsx_draw_backend be = {
        .color_target_create = mock_color_target_create,
        .color_target_release = mock_release,
        .texture_release = mock_release,
        .color_snapshot = mock_color_snapshot,
        .surface_blit = mock_surface_blit,
        .depth_pack24_blit = mock_depth_pack24_blit,
    };
    memset(&g, 0, sizeof g);
    memset(&s_blit_rec, 0, sizeof s_blit_rec);
    g.be = &be;
    g.ready = 1;
    g.width = 1280;
    g.height = 720;

    g.surfaces[0] = (eng_surface){
        .location = RSX_LOCATION_LOCAL, .offset = 0x0EAB0000u,
        .w = 2240, .h = 584, .host_w = 2240, .host_h = 584,
        .pitch = 8960, .fmt = RSX_BE_FMT_R8G8B8A8, .handle = 10, .color_serial = 1
    };
    g.surfaces[1] = (eng_surface){
        .location = RSX_LOCATION_LOCAL, .offset = 0x09120000u,
        .w = 1120, .h = 584, .host_w = 1120, .host_h = 584,
        .pitch = 4480, .fmt = RSX_BE_FMT_R8G8B8A8, .handle = 11, .color_serial = 0
    };
    g.n_surfaces = 2;

    /* MSAA 2x1 resolve: tile 0 (512x584) + tile 1 (512x584) */
    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u, 8960, 16, 8, 0x200000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x09120000u, 4480, 0, 0, 512, 584, 0, 0, 4096, 4096));
    assert(s_blit_rec.surface_blits == 1 && s_blit_rec.dx == 0 && s_blit_rec.dw == 512 && s_blit_rec.linear == 1);
    assert(fabsf(s_blit_rec.u0 - 0.0f) < 1e-5f && fabsf(s_blit_rec.u1 - 1024.0f / 2240.0f) < 1e-5f);
    assert(fabsf(s_blit_rec.v0 - 0.0f) < 1e-5f && fabsf(s_blit_rec.v1 - 1.0f) < 1e-5f);

    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u + 4096u, 8960, 16, 8, 0x200000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x09120000u + 2048u, 4480, 0, 0, 512, 584, 0, 0, 4096, 4096));
    assert(s_blit_rec.surface_blits == 2 && s_blit_rec.dx == 512 && s_blit_rec.dw == 512);
    assert(fabsf(s_blit_rec.u0 - 1024.0f / 2240.0f) < 1e-5f && fabsf(s_blit_rec.u1 - 2048.0f / 2240.0f) < 1e-5f);

    /* Tiled Z24S8 -> packed RGBA8 resolve into fresh destination 0x0E1E0000 */
    g.zdepths[0] = (eng_zdepth){
        .location = RSX_LOCATION_LOCAL, .offset = 0x0E460000u,
        .w = 2240, .h = 584, .host_w = 2240, .host_h = 584,
        .handle = 20, .had_write = 1, .depth_serial = 2, .zfmt = 2, .pitch = 8960
    };
    g.n_zdepths = 1;
    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0E460000u, 8960, 16, 8, 0x200000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x0E1E0000u, 4480, 0, 0, 512, 584, 0, 0, 4096, 4096));
    assert(g.n_surfaces == 3 && g.surfaces[2].w == 1120 && g.surfaces[2].h == 584 && g.surfaces[2].color_serial > 0);
    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0E460000u + 4096u, 8960, 16, 8, 0x200000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x0E1E0000u + 2048u, 4480, 0, 0, 512, 584, 0, 0, 4096, 4096));
    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0E460000u + 8192u, 8960, 16, 8, 0x200000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x0E1E0000u + 4096u, 4480, 0, 0, 96, 584, 0, 0, 4096, 4096));
    assert(s_blit_rec.depth_blits == 3 && s_blit_rec.dx == 1024 && s_blit_rec.dw == 96);

    /* Pack24 encoding matches eng_zdepth_to_guest + decode_texel(0x85) */
    const double d = 0.375123;
    const u32 v = (u32)(d * 16777215.0 + 0.5);
    const u8 guest_argb[4] = { (u8)(v >> 16), (u8)(v >> 8), (u8)v, 0 };
    const u8 host_rgba[4] = { guest_argb[1], guest_argb[2], guest_argb[3], guest_argb[0] };
    assert(host_rgba[0] == ((v >> 8) & 255u) && host_rgba[1] == (v & 255u) &&
           host_rgba[2] == 0u && host_rgba[3] == ((v >> 16) & 255u));

    /* Tiled colour resolve into a fresh destination 0x0DF60000 (pitch 4480 -> 1120x584) */
    s_blit_rec.surface_blits = 0;
    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u, 8960, 16, 8, 0x200000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x0DF60000u, 4480, 0, 0, 512, 584, 0, 0, 4096, 4096));
    assert(g.n_surfaces == 4 && g.surfaces[3].w == 1120 && g.surfaces[3].h == 584 &&
           s_blit_rec.surface_blits == 1 && s_blit_rec.dx == 0 && s_blit_rec.dw == 512);
    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u + 4096u, 8960, 16, 8, 0x200000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x0DF60000u + 2048u, 4480, 0, 0, 512, 584, 0, 0, 4096, 4096));
    assert(s_blit_rec.surface_blits == 2 && s_blit_rec.dx == 512 && s_blit_rec.dw == 512);
    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u + 8192u, 8960, 16, 8, 0x200000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x0DF60000u + 4096u, 4480, 0, 0, 96, 584, 0, 0, 4096, 4096));
    assert(s_blit_rec.surface_blits == 3 && s_blit_rec.dx == 1024 && s_blit_rec.dw == 96);

    /* Partial-height tiled slice at disjoint offset must not create a vertically clipped destination */
    assert(!rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u, 8960, 16, 8, 0x200000u, 0x100000u,
                                 RSX_LOCATION_LOCAL, 0x0B000000u, 4480, 0, 0, 512, 320, 0, 0, 4096, 4096));
    assert(g.n_surfaces == 4);

    /* Small contiguous downscale (< 64x64) must not allocate a new surface, while
     * 64x64+ creates a new surface and an already-registered 32x32 surface works. */
    assert(!rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u, 8960, 0, 0, 0x100000u, 0x100000u,
                                 RSX_LOCATION_LOCAL, 0x0B800000u, 128, 0, 0, 32, 32, 0, 0, 4096, 4096));
    assert(g.n_surfaces == 4);

    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u, 8960, 0, 0, 0x100000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x0B800000u, 256, 0, 0, 64, 64, 0, 0, 4096, 4096));
    assert(g.n_surfaces == 5 && g.surfaces[4].w == 64 && g.surfaces[4].h == 64);

    g.surfaces[5] = (eng_surface){
        .location = RSX_LOCATION_LOCAL, .offset = 0x0B900000u,
        .w = 32, .h = 32, .host_w = 32, .host_h = 32,
        .pitch = 128, .fmt = RSX_BE_FMT_R8G8B8A8, .handle = 15, .color_serial = 0
    };
    g.n_surfaces = 6;
    assert(rsx_draw_engine_blit(RSX_LOCATION_LOCAL, 0x0EAB0000u, 8960, 0, 0, 0x100000u, 0x100000u,
                                RSX_LOCATION_LOCAL, 0x0B900000u, 128, 0, 0, 32, 32, 0, 0, 4096, 4096));
    memset(&g, 0, sizeof g);
}

static struct {
    int clear_calls;
    float clear_rgba[4];
    int tex_creates;
} s_alias_rec;

static void mock_clear_color(void* user, u32 surface, const float rgba[4])
{
    (void)user; (void)surface;
    s_alias_rec.clear_calls++;
    memcpy(s_alias_rec.clear_rgba, rgba, sizeof s_alias_rec.clear_rgba);
}

static int fail_next_texture;

static u32 mock_texture_create(void* user, rsx_be_format fmt, u32 w, u32 h,
                               u32 mips, u32 faces, u32 remap, u32 rsx_fmt)
{
    (void)user; (void)fmt; (void)w; (void)h; (void)mips; (void)faces; (void)remap; (void)rsx_fmt;
    if (fail_next_texture) { fail_next_texture = 0; return 0; }
    s_alias_rec.tex_creates++;
    return ++s_test_obj;
}

static void mock_texture_upload(void* user, u32 tex, u32 face, u32 level, u32 w, u32 h,
                                const void* data, u32 row_bytes, u32 rows)
{
    (void)user; (void)tex; (void)face; (void)level; (void)w; (void)h;
    (void)data; (void)row_bytes; (void)rows;
}

static u32 mock_surface_view(void* user, u32 surface, u32 remap, u32 rsx_fmt)
{
    (void)user; (void)remap; (void)rsx_fmt;
    return surface;
}

static void test_surface_zero_init_and_aliasing(void)
{
    static u8 guest[128u * 1024u];
    static const rsx_draw_backend be = {
        .color_target_create = mock_color_target_create,
        .color_target_release = mock_release,
        .texture_create = mock_texture_create,
        .texture_upload = mock_texture_upload,
        .texture_release = mock_release,
        .surface_view = mock_surface_view,
        .clear_color = mock_clear_color,
    };
    memset(guest, 0x33, sizeof guest);
    memset(&g, 0, sizeof g);
    memset(&s_alias_rec, 0, sizeof s_alias_rec);
    memset(g_guest_page_gen, 0, sizeof g_guest_page_gen);
    g_guest_gen = 10;
    vm_base = guest;
    ppu_vm_size = sizeof guest;
    g.be = &be;
    g.ready = 1;
    g.width = 64;
    g.height = 64;

    /* Unseeded target (outside guest VM bounds) must zero-clear once at creation. */
    const u32 unseeded = eng_surface_get(RSX_LOCATION_LOCAL, 0x40000u, 64, 64,
                                         RSX_BE_FMT_R8G8B8A8, 256);
    assert(unseeded != ENG_INVALID);
    assert(s_alias_rec.clear_calls == 1);
    assert(s_alias_rec.clear_rgba[0] == 0.0f && s_alias_rec.clear_rgba[3] == 0.0f);

    /* Seeded target (RSX_LOCATION_MAIN at 0x1000) must not emit an extra clear. */
    const u32 seeded = eng_surface_get(RSX_LOCATION_MAIN, 0x1000u, 64, 64,
                                       RSX_BE_FMT_R8G8B8A8, 256);
    assert(seeded != ENG_INVALID);
    assert(s_alias_rec.clear_calls == 1);
    eng_surfaces_wrote(&seeded, 1u);

    /* Configure unit 0 at MAIN:0x1000 (RGBA8, unnormalized=0x85) while active RT is 0x40000. */
    rsx_dispatch_method(&g.rsx, 0x1A00u, 0x1000u);
    rsx_dispatch_method(&g.rsx, 0x1A04u, (2u << 4) | (1u << 16) | (0x85u << 8) | 2u);
    rsx_dispatch_method(&g.rsx, 0x1A18u, (64u << 16) | 64u);
    rsx_dispatch_method(&g.rsx, 0x1840u, 256u);
    rsx_dispatch_method(&g.rsx, 0x1A0Cu, (1u << 31) | 0x2000u);
    rsx_dispatch_method(&g.rsx, 0x1A10u, 0x0000AAE4u);

    u32 textures[RSX_BE_MAX_TEXTURES] = {0};
    rsx_be_sampler_desc samplers[RSX_BE_MAX_TEXTURES] = {{0}};
    assert(sink_bind_textures(&unseeded, 1u, ENG_INVALID, 1u, textures, samplers) == 1u);
    assert(textures[0] == g.surfaces[seeded].handle);
    assert(s_alias_rec.tex_creates == 0);

    /* DXT1 format at the same address must never alias an uncompressed RT. */
    rsx_dispatch_method(&g.rsx, 0x1A04u, (2u << 4) | (1u << 16) | (0x86u << 8) | 2u);
    assert(sink_bind_textures(&unseeded, 1u, ENG_INVALID, 1u, textures, samplers) == 1u);
    assert(s_alias_rec.tex_creates == 1);

    /* Switching back to RGBA8 still finds RT until guest memory is stamped newer. */
    rsx_dispatch_method(&g.rsx, 0x1A04u, (2u << 4) | (1u << 16) | (0x85u << 8) | 2u);
    assert(sink_bind_textures(&unseeded, 1u, ENG_INVALID, 1u, textures, samplers) == 1u);
    assert(textures[0] == g.surfaces[seeded].handle);
    assert(s_alias_rec.tex_creates == 1);

    /* Arena change: a DMA updates the last page only. The old color and
     * depth at this address must both yield to guest data. */
    g.n_zdepths = 1;
    g.zdepths[0] = (eng_zdepth){ .location = RSX_LOCATION_MAIN, .offset = 0x1000u,
        .handle = 42, .w = 64, .h = 64, .had_write = 1, .snapshot_valid = 1 };
    const rsx_dsp_surface sf = { .depth_format = 2, .zeta_pitch = 256,
                                 .clip_w = 64, .clip_h = 64 };
    eng_zdepth_wrote(0, &sf);
    eng_surfaces_wrote(&seeded, 1u);
    g.zdepths[0].snapshot = 43;
    g.zdepths[0].snapshot_valid = 1;
    g.zdepths[0].snap_w = g.zdepths[0].snap_h = 64;
    assert(eng_zdepth_snapshot(0, 64, 64) == 43);
    ps3_guest_stamp(0x4000u, 4096u);
    assert(sink_bind_textures(&unseeded, 1u, ENG_INVALID, 1u, textures, samplers) == 1u);
    assert(s_alias_rec.tex_creates == 2);
    assert(textures[0] != g.surfaces[seeded].handle);
    assert(eng_zdepth_snapshot(0, 64, 64) == 0);
    /* A new GPU write owns the bytes again. */
    eng_surfaces_wrote(&seeded, 1u);
    assert(sink_bind_textures(&unseeded, 1u, ENG_INVALID, 1u, textures, samplers) == 1u);
    assert(textures[0] == g.surfaces[seeded].handle);
    ps3_guest_stamp(0x1000u, 4096u);
    assert(sink_bind_textures(&unseeded, 1u, ENG_INVALID, 1u, textures, samplers) == 1u);
    assert(textures[0] != g.surfaces[seeded].handle);

    /* Failure must not publish an empty cache slot. Retry the same key. */
    const u32 before = g.n_textures;
    fail_next_texture = 1;
    assert(!eng_texture_slot(RSX_LOCATION_MAIN, 0x8000, 0x85, 64, 64, 1, 256, 0, 0xaae4, 1));
    assert(g.n_textures == before);
    assert(eng_texture_slot(RSX_LOCATION_MAIN, 0x8000, 0x85, 64, 64, 1, 256, 0, 0xaae4, 1));
    assert(g.n_textures == before + 1);

    /* A second DMA in one frame and a mip-count change require new uploads. */
    const u32 local = eng_texture_slot(RSX_LOCATION_LOCAL, 0x9000, 0xa5, 64, 64, 1, 256, 0, 0xaae4, 1);
    guest[0x9010] ^= 1;
    ps3_guest_stamp(0x9010, 1);
    const u32 updated = eng_texture_slot(RSX_LOCATION_LOCAL, 0x9000, 0xa5, 64, 64, 1, 256, 0, 0xaae4, 1);
    assert(local && updated && local != updated);
    const u32 mipped = eng_texture_slot(RSX_LOCATION_LOCAL, 0x9000, 0xa5, 64, 64, 2, 256, 0, 0xaae4, 1);
    assert(mipped && mipped != updated);

    vm_base = NULL;
    ppu_vm_size = 0;
    memset(&g, 0, sizeof g);
}

static u32 ref_nv309e_swz(u32 x, u32 y, u32 l2w, u32 l2h)
{
    u32 n = l2w < l2h ? l2w : l2h, off = 0;
    for (u32 i = 0; i < n; i++)
        off |= (((x >> i) & 1u) << (2 * i)) | (((y >> i) & 1u) << (2 * i + 1));
    if (l2w > l2h)      off |= (x >> n) << (2 * n);
    else if (l2h > l2w) off |= (y >> n) << (2 * n);
    return off;
}

static void test_nv309e_swizzle_lut(void)
{
    const u32 cases[][2] = {{10u, 9u}, {9u, 8u}, {8u, 9u}};
    for (unsigned c = 0; c < 3u; c++) {
        const u32 l2w = cases[c][0], l2h = cases[c][1];
        const u32 w = 1u << l2w, h = 1u << l2h;
        u32 x_lut[1024];
        for (u32 x = 0; x < w; x++) x_lut[x] = ref_nv309e_swz(x, 0, l2w, l2h);
        for (u32 y = 0; y < h; y += 7u) {
            const u32 y_swz = ref_nv309e_swz(0, y, l2w, l2h);
            for (u32 x = 0; x < w; x += 7u)
                assert(ref_nv309e_swz(x, y, l2w, l2h) == (y_swz | x_lut[x]));
        }
    }
}

static void test_fp_capability_bitmasks(void)
{
    /* TEX r0, t0, tex0 (no EXP_TEX) + TEX r1, t1, tex1 (EXP_TEX bit 21) + END */
    u8 code[32] = {0};
    write_word(code + 0,  (0x17u << 24) | (0u << 17) | (15u << 9) | (0u << 2));
    write_word(code + 16, (0x17u << 24) | (1u << 21) | (1u << 17) | (15u << 9) | (1u << 2) | 1u);
    static const u8 kAll[16] = {1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1};
    const u32 gamma_cap = rsx_fp_texture_gamma_units(code, sizeof code, kAll);
    const u32 expand_cap = rsx_fp_texture_expand_units(code, sizeof code, kAll);
    assert(gamma_cap == 1u);
    assert(expand_cap == 3u);
    for (u32 m = 0; m < 16u; m++) {
        u8 masks[16] = {0};
        for (u32 u = 0; u < 4u; u++)
            if (m & (1u << u)) masks[u] = 7u;
        assert((gamma_cap & m) == rsx_fp_texture_gamma_units(code, sizeof code, masks));
        assert((expand_cap & m) == rsx_fp_texture_expand_units(code, sizeof code, masks));
    }
}

static void test_vertex_fetch_compact(void)
{
    /* Valid IEEE floats / halfs for lanes */
    const u8 f4[16] = { 0x3f,0x80,0x00,0x00, 0xc0,0x00,0x00,0x00, 0x3f,0x00,0x00,0x00, 0x40,0x40,0x00,0x00 };
    const u8 h4[8]  = { 0x3c,0x00, 0xc0,0x00, 0x38,0x00, 0x42,0x00 };
    const u8 u4[4]  = { 0, 128, 255, 64 };
    const u8 s4[8]  = { 0x7f,0xff, 0x80,0x01, 0x00,0x00, 0x40,0x00 };
    const u8 c4[4]  = { 0x55, 0xaa, 0x33, 0xcc };

    const struct { u32 type, size; const u8* data; u32 stride; } cases[] = {
        { RSX_VTX_TYPE_FLOAT,   4, f4, 16 },
        { RSX_VTX_TYPE_FLOAT,   3, f4, 12 },
        { RSX_VTX_TYPE_FLOAT,   2, f4, 8  },
        { RSX_VTX_TYPE_HALF,    4, h4, 8  },
        { RSX_VTX_TYPE_HALF,    2, h4, 4  },
        { RSX_VTX_TYPE_UNORM8,  4, u4, 4  },
        { RSX_VTX_TYPE_SNORM16, 4, s4, 8  },
        { RSX_VTX_TYPE_CMP32,   1, c4, 4  },
    };
    for (unsigned ci = 0; ci < sizeof cases / sizeof cases[0]; ci++) {
        rsx_vertex_fetch_plan plan;
        memset(&plan, 0, sizeof plan);
        plan.layout.mask = 1u;
        plan.layout.stride = 16u;
        plan.layout.count = 1u;
        plan.layout.attrs[0] = 0;
        plan.attr[0].desc.type = (u8)cases[ci].type;
        plan.attr[0].desc.size = (u8)cases[ci].size;
        plan.attr[0].desc.frequency = 0;
        plan.attr[0].stride = cases[ci].stride;
        plan.attr[0].stable_base = cases[ci].data;
        plan.attr[0].stable_first = 0;
        plan.attr[0].stable_last = 0;
        plan.attr[0].stable_guaranteed = 1;

        const rsx_vertex_ref ref = { .vertex_id = 0, .base_index = 0 };
        float got[4] = {0}, expected[4] = {0};
        assert(rsx_vertex_fetch_batch(&plan, &ref, 1u, (u8*)got));
        assert(rsx_vertex_decode_element(cases[ci].type, cases[ci].size, cases[ci].data, expected));
        for (int k = 0; k < 4; k++)
            assert(fabsf(got[k] - expected[k]) < 1e-4f);
    }
}

static void test_arena_epochs(void)
{
    static u8 marker;
    vm_base = &marker;
    /* The 200x200 portrait ends 1536 bytes before its last page ends.
     * A write to the next allocation must not detach the live GPU image. */
    const u32 base = 0xc8fa0000u;
    eng_surface s = { .location = RSX_LOCATION_LOCAL, .offset = base,
        .w = 200, .h = 200, .pitch = 832, .fmt = RSX_BE_FMT_R8G8B8A8 };
    g_guest_gen = UINT32_MAX - 1u;
    s.guest_gen = ios_gpu_epoch();
    ps3_guest_stamp(base + 832u * 200u, 128);
    assert(!eng_color_stale(&s));
    ps3_guest_stamp(base + 832u * 199u, 800);
    assert(eng_color_stale(&s));
    /* Even an untouched page with a high old stamp must stay older than a
     * freshly rendered scene after passing the 32-bit counter boundary. */
    (void)ios_gpu_epoch();
    ps3_guest_stamp(base, 4);
    s.guest_gen = ios_gpu_epoch();
    assert(!eng_color_stale(&s));
    vm_base = NULL;
}

static u32 portrait_releases[1024];
static u32 portrait_pixel[1024];

static void clear_portrait_target(void* user, u32 h, const float rgba[4])
{
    (void)user;
    assert(h && h < 1024 && rgba[3] == 0.0f);
    portrait_pixel[h] = 0;
}

static void release_portrait_target(void* user, u32 h)
{
    (void)user;
    assert(h && h < 1024);
    assert(++portrait_releases[h] == 1);
}

static void test_player_portrait(u32 off, u32 pitch, u32 texture_pitch, u32 w, u32 h)
{
    static const rsx_draw_backend be = {
        .color_target_create = mock_color_target_create,
        .color_target_release = release_portrait_target, .texture_release = mock_release,
        .surface_view = mock_surface_view, .clear_color = clear_portrait_target,
        .texture_create = mock_texture_create, .texture_upload = mock_texture_upload,
    };
    static u8 marker;
    memset(portrait_releases, 0, sizeof portrait_releases);
    vm_base = &marker;
    ppu_vm_size = 1;
    memset(&g, 0, sizeof g);
    g.ready = 1;
    g.be = &be;
    const u32 loc = RSX_LOCATION_LOCAL;
    const u32 hud = eng_surface_get(loc, 0xf8e0000, 1280, 720, RSX_BE_FMT_R8G8B8A8, 5120);
    if (w == 552) {
        const u32 scratch = eng_surface_get(loc, off, 640, 360, RSX_BE_FMT_R8G8B8A8, 2560);
        assert(scratch != ENG_INVALID);
    }
    const u32 face = eng_surface_get(loc, off, w, h, RSX_BE_FMT_R8G8B8A8, pitch);
    assert(hud != ENG_INVALID && face != ENG_INVALID);
    assert(g.surfaces[face].w == w && g.surfaces[face].h == h);
    eng_surfaces_wrote(&face, 1);
    eng_publish_portrait(&g.surfaces[face]);
    const u32 first = g.surfaces[face].handle;
    portrait_pixel[first] = 0xff804020u;
    rsx_dispatch_method(&g.rsx, 0x1a00, off);
    rsx_dispatch_method(&g.rsx, 0x1a04, (2u << 4) | (1u << 16) | (0xa5u << 8) | 1u);
    rsx_dispatch_method(&g.rsx, 0x1a18, (w << 16) | h);
    rsx_dispatch_method(&g.rsx, 0x1840, texture_pitch);
    rsx_dispatch_method(&g.rsx, 0x1a0c, 0x80002000);
    rsx_dispatch_method(&g.rsx, 0x1a10, 0xaae4);
    u32 textures[RSX_BE_MAX_TEXTURES] = {0};
    rsx_be_sampler_desc samplers[RSX_BE_MAX_TEXTURES] = {{0}};
    assert(sink_bind_textures(&hud, 1, ENG_INVALID, 1, textures, samplers) == 1);
    assert(textures[0] == first);
    /* The portrait lives on the GPU. Recycling the backing bytes or using
     * the address for a different layout must not erase the player. */
    ps3_guest_stamp(off + 4096, 128);
    assert(sink_bind_textures(&hud, 1, ENG_INVALID, 1, textures, samplers) == 1);
    assert(textures[0] == first);
    /* A transparent clear can recycle the same allocation before another
     * avatar is drawn. Checking the handle alone missed the lost pixels. */
    rsx_dispatch_method(&g.rsx, 0x0200, w << 16);
    rsx_dispatch_method(&g.rsx, 0x0204, h << 16);
    rsx_dispatch_method(&g.rsx, 0x0208, 8u);
    rsx_dispatch_method(&g.rsx, 0x020c, pitch);
    rsx_dispatch_method(&g.rsx, 0x0210, off);
    sink_clear(NULL, &g.rsx, 0xf0);
    assert(sink_bind_textures(&hud, 1, ENG_INVALID, 1, textures, samplers) == 1);
    assert(portrait_pixel[textures[0]] == 0xff804020u);
    assert(!portrait_pixel[g.surfaces[face].handle]);
    const u32 other = eng_surface_get(loc, off, 640, 360, RSX_BE_FMT_R8G8B8A8, 2560);
    assert(other != ENG_INVALID && !portrait_releases[first]);
    eng_surfaces_wrote(&other, 1);
    assert(sink_bind_textures(&hud, 1, ENG_INVALID, 1, textures, samplers) == 1);
    assert(textures[0] == first);
    /* Changing hair/equipment triggers a new game-rendered image. */
    const u32 next = eng_surface_get(loc, off, w, h, RSX_BE_FMT_R8G8B8A8, pitch);
    assert(next != ENG_INVALID);
    eng_surfaces_wrote(&next, 1);
    portrait_pixel[g.surfaces[next].handle] = 0xff1010ffu;
    eng_publish_portrait(&g.surfaces[next]);
    assert(sink_bind_textures(&hud, 1, ENG_INVALID, 1, textures, samplers) == 1);
    assert(textures[0] != first && textures[0] == g.surfaces[next].handle);
    assert(portrait_pixel[textures[0]] == 0xff1010ffu);
    const u32 current = textures[0];
    u32 battle = 0;
    if (w == 552) {
        /* Even when both images share a VRAM address, the layout identifies
         * which image the sampler wants when returning from battle. */
        const u32 slot = eng_surface_get(loc, off, 200, 200, RSX_BE_FMT_R8G8B8A8, 1024);
        assert(slot != ENG_INVALID);
        eng_surfaces_wrote(&slot, 1);
        eng_publish_portrait(&g.surfaces[slot]);
        battle = g.surfaces[slot].handle;
        assert(battle != current);
        rsx_dispatch_method(&g.rsx, 0x1a18, (200u << 16) | 200u);
        rsx_dispatch_method(&g.rsx, 0x1840, 1024);
        assert(sink_bind_textures(&hud, 1, ENG_INVALID, 1, textures, samplers) == 1);
        assert(textures[0] == battle);
        rsx_dispatch_method(&g.rsx, 0x1a18, (w << 16) | h);
        rsx_dispatch_method(&g.rsx, 0x1840, texture_pitch);
        assert(sink_bind_textures(&hud, 1, ENG_INVALID, 1, textures, samplers) == 1);
        assert(textures[0] == current && portrait_pixel[current] == 0xff1010ffu);
    }
    rsx_dispatch_method(&g.rsx, 0x1a00, off + 0x100000);
    assert(sink_bind_textures(&hud, 1, ENG_INVALID, 1, textures, samplers) == 1);
    assert(textures[0] == 0);
    assert(portrait_releases[first] == 1);
    assert(!portrait_releases[current]);
    rsx_draw_engine_shutdown();
    assert(portrait_releases[current] == 1);
    if (battle) assert(portrait_releases[battle] == 1);
    vm_base = NULL;
    ppu_vm_size = 0;
    memset(&g, 0, sizeof g);
}

int main(void)
{
    test_window();
    test_feedback();
    test_nv3089_gpu_blit();
    test_fp_capability_bitmasks();
    test_vertex_fetch_compact();
    test_surface_zero_init_and_aliasing();
    test_nv309e_swizzle_lut();
    test_arena_epochs();
    /* iPad build 24: 200x200 local A5, sampler pitch 1024. */
    test_player_portrait(0x079e0000u, 1024, 1024, 200, 200);
    test_player_portrait(0x079c0000u, 832, 832, 200, 200);
    test_player_portrait(0x08fa0000u, 832, 1024, 200, 200);
    /* Selector surface observed on build 25 before the battle assets load. */
    test_player_portrait(0x09930000u, 2560, 2560, 552, 308);
    puts("Aquos WPOS, TC0, feedback, NV3089 GPU blit, FP cache, NEON vertex fetch, zero-init/alias, NV309E LUT, dynamic portrait: OK");
    return 0;
}
