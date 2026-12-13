/*
 * Regresión de Aquos sin datos del juego. Desde el toolkit preparado en WSL:
 * cc -O2 -ffunction-sections -fdata-sections -Iinclude -Ilibs/video \
 *    /ruta/ios/tools/test_aquos.c libs/video/rsx_fp_decompiler.c \
 *    libs/video/rsx_texture_layout.c -Wl,--gc-sections -lm -o /tmp/test_aquos
 */
#include <assert.h>
#include <math.h>
#include "rsx_draw_engine.c"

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
    assert(strstr(shader, "_rsx_wpos(input.position)") && strstr(shader, "pos.zw"));

    assert(rsx_fp_apply_alpha_test_buffered(shader, sizeof shader, 0x204u) > 0);
    assert(strstr(shader, "fp_alpha.x") && strstr(shader, "_rsx_wpos(input.position)"));

    /* TC0 con corrección de perspectiva no debe pasar por WPOS. */
    write_word(code, (1u << 24) | (15u << 9) | (4u << 13) | 1u);
    write_word(code + 12, 1u << 31);
    assert(rsx_fp_decompile_buffered_shadow_color_expand_vol_ex(code, sizeof code,
           0x40, 0, 0, NULL, NULL, NULL, shader, sizeof shader, &count) > 0);
    assert(strstr(shader, "_rsx_inv_w(input.position)") && !strstr(shader, "_rsx_wpos("));

    const float scales[] = {1, 1.5f, 2, 3};
    for (unsigned i = 0; i < 4; i++) {
        for (unsigned mode = 0; mode < 4; mode++) {
            const unsigned bottom = mode & 1, center = mode >> 1;
            float a[4] = {0.25f};
            rsx_ios_window(584 | (bottom << 12) | (center << 16), 1 / scales[i], a);
            assert(a[0] == 0.25f);
            for (int j = 0; j < 512; j++) {
                const float p = j + 0.5f, q = p / scales[i];
                assert(fabsf(p * fabsf(a[1]) + a[3] - (q - center * 0.5f)) < 0.0001f);
                assert(fabsf(p * a[1] + a[2] - ((bottom ? 584 - q : q) - center * 0.5f)) < 0.0001f);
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

int main(void)
{
    test_window();
    test_feedback();
    puts("Aquos WPOS, TC0, feedback: OK");
    return 0;
}
