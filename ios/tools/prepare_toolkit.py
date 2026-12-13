"""Prepare the iOS host adaptation in an isolated toolkit checkout."""

import sys
from pathlib import Path


def replace(path, old, new):
    source = path.read_text(encoding="utf-8")
    if source.count(old) != 1:
        raise SystemExit(f"Unexpected source at {path}: {old!r}")
    path.write_text(source.replace(old, new), encoding="utf-8", newline="\n")


root = Path(sys.argv[1])
replace(
    root / "CMakeLists.txt",
    '        "-framework AppKit"\n',
    """        "$<$<NOT:$<PLATFORM_ID:iOS>>:-framework AppKit>"
        "$<$<PLATFORM_ID:iOS>:-framework MetalFX>"
""",
)

backend = root / "libs/video/rsx_metal_backend.m"
replace(
    backend,
    """#if !TARGET_OS_IPHONE
#  import <AppKit/AppKit.h>
#endif""",
    """#if !TARGET_OS_IPHONE
#  import <AppKit/AppKit.h>
#else
#  import <MetalFX/MetalFX.h>
#endif""",
)
replace(
    backend,
    "static NSWindow*           s_window;",
    """#if TARGET_OS_IPHONE
// The UIKit host owns the layer and sets it before starting the RSX thread.
static CAMetalLayer* s_host_layer;
static int s_host_probe;
static unsigned s_ios_present_frames;
static u32 s_ios_out_w;
static u32 s_ios_out_h;
static double s_ios_perf_ms[120];
static unsigned s_ios_perf_n;
static double s_ios_last_present_t;
static pthread_mutex_t s_ios_perf_mu = PTHREAD_MUTEX_INITIALIZER;

void bakugan_metal_attach_layer(void* layer)
{
    s_host_layer = (__bridge CAMetalLayer*)layer;
}

void bakugan_metal_probe_mode(int enabled)
{
    s_host_probe = enabled;
}

unsigned bakugan_ios_present_frame_count(void)
{
    return __atomic_load_n(&s_ios_present_frames, __ATOMIC_RELAXED);
}

void bakugan_metal_set_output_pixels(u32 w, u32 h)
{
    if (w > 2560u) {
        h = (u32)((u64)h * 2560u / w);
        w = 2560u;
    }
    if (h > 1440u) {
        w = (u32)((u64)w * 1440u / h);
        h = 1440u;
    }
    __atomic_store_n(&s_ios_out_w, w, __ATOMIC_RELAXED);
    __atomic_store_n(&s_ios_out_h, h, __ATOMIC_RELAXED);
}

const char* bakugan_ios_gpu_name(void)
{
    return s_dev ? [[s_dev name] UTF8String] : "unknown";
}

double bakugan_ios_perf_sample(double* out_avg_ms, double* out_p95_ms, double* out_max_ms)
{
    double tmp[120];
    unsigned n = 0;
    pthread_mutex_lock(&s_ios_perf_mu);
    n = s_ios_perf_n < 120u ? s_ios_perf_n : 120u;
    if (n)
        memcpy(tmp, s_ios_perf_ms, (size_t)n * sizeof(double));
    pthread_mutex_unlock(&s_ios_perf_mu);
    if (!n) {
        if (out_avg_ms) *out_avg_ms = 0.0;
        if (out_p95_ms) *out_p95_ms = 0.0;
        if (out_max_ms) *out_max_ms = 0.0;
        return 0.0;
    }
    double sum = 0.0, mx = 0.0;
    for (unsigned i = 0; i < n; i++) {
        sum += tmp[i];
        if (tmp[i] > mx) mx = tmp[i];
    }
    for (unsigned i = 0; i < n; i++) {
        for (unsigned j = i + 1; j < n; j++) {
            if (tmp[j] < tmp[i]) {
                double t = tmp[i]; tmp[i] = tmp[j]; tmp[j] = t;
            }
        }
    }
    const double avg = sum / (double)n;
    const unsigned idx95 = (n * 95u) / 100u;
    if (out_avg_ms) *out_avg_ms = avg;
    if (out_p95_ms) *out_p95_ms = tmp[idx95 < n ? idx95 : (n - 1u)];
    if (out_max_ms) *out_max_ms = mx;
    return avg > 0.0 ? (1000.0 / avg) : 0.0;
}
#else
static NSWindow*           s_window;
#endif""",
)
replace(
    backend,
    """        if (rsx_draw_engine_enabled() &&
            rsx_draw_engine_init(s_width, s_height) == 0) {""",
    """        if (
#if TARGET_OS_IPHONE
            !s_host_probe &&
#endif
            rsx_draw_engine_enabled() &&
            rsx_draw_engine_init(s_width, s_height) == 0) {""",
)
replace(
    backend,
    """    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    s_offscreen""",
    """    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
#if TARGET_OS_IPHONE
    td.storageMode = MTLStorageModeShared;
#endif
    s_offscreen""",
)

rsx = root / "libs/video/rsx_commands.c"
replace(
    rsx,
    "        { extern u32 g_draw_surf_eab, g_draw_surf_disp, g_draw_surf_other;",
    "#ifdef _WIN32\n        { extern u32 g_draw_surf_eab, g_draw_surf_disp, g_draw_surf_other;",
)
replace(rsx, "          else g_draw_surf_other++; }", "          else g_draw_surf_other++; }\n#endif")
replace(
    backend,
    """            if (!drawable) {            /* compositor is busy; skip this frame */
                dispatch_semaphore_signal(s_inflight);""",
    """            if (!drawable) {            /* compositor is busy; skip this frame */
#if TARGET_OS_IPHONE
                if (s_host_probe)
                    fprintf(stderr, "[probe] CAMetalLayer returned no drawable\\n");
#endif
                dispatch_semaphore_signal(s_inflight);""",
)
replace(
    backend,
    """            [cb waitUntilCompleted];
        } else {
            dispatch_semaphore_t sem = s_inflight;
            [cb addCompletedHandler:^(id<MTLCommandBuffer> _unused) {""",
    """            [cb waitUntilCompleted];
        } else {
            dispatch_semaphore_t sem = s_inflight;
#if TARGET_OS_IPHONE
            const bool log_probe_result = s_host_probe != 0;
#endif
            [cb addCompletedHandler:^(id<MTLCommandBuffer> _unused) {
#if TARGET_OS_IPHONE
                if (log_probe_result)
                    fprintf(stderr, "[probe] Visible command buffer status=%ld error=%s\\n",
                            (long)_unused.status, _unused.error.description.UTF8String ?: "none");
#endif""",
)
replace(
    backend,
    """#if TARGET_OS_IPHONE
        s_headless = 1;
        rc = create_offscreen();
#else""",
    """#if TARGET_OS_IPHONE
        s_headless = s_headless || s_host_layer == nil;
        if (s_headless) {
            rc = create_offscreen();
        } else {
            s_layer = s_host_layer;
            s_layer.device = s_dev;
            s_layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
            s_layer.framebufferOnly = YES;
            s_layer.drawableSize = CGSizeMake(s_width, s_height);
            rc = 0;
        }
#else""",
)

# The device SDK makes the desktop mach_vm inspection header unavailable.
# Keep the same bounds and permissions check through the system export.
compat = root / "runtime/platform/win32_compat.c"
replace(
    compat,
    "#  include <mach/mach_vm.h>",
    """#  include <TargetConditionals.h>
#  if TARGET_OS_IPHONE
extern kern_return_t mach_vm_region(vm_map_read_t, mach_vm_address_t*, mach_vm_size_t*,
                                    vm_region_flavor_t, vm_region_info_t,
                                    mach_msg_type_number_t*, mach_port_t*);
#  else
#    include <mach/mach_vm.h>
#  endif""",
)

pad = root / "libs/input/cellPad.c"
replace(
    pad,
    "    PadHostState* hs = &local_state;",
    """#if TARGET_OS_IPHONE
    // The virtual first pad remains connected without an SDL controller. Its
    // initial and disconnected state must represent centered analog sticks.
    if (port_no == 0 && !external_valid && !local_state.connected) {
        local_state = (PadHostState){
            .analog_lx = 128, .analog_ly = 128, .analog_rx = 128, .analog_ry = 128,
        };
    }
#endif
    PadHostState* hs = &local_state;""",
)
replace(
    pad,
    '#include "ps3emu/log_first.h"\n',
    """#include "ps3emu/log_first.h"
#include <TargetConditionals.h>

#if TARGET_OS_IPHONE
static atomic_uint s_ios_touch_buttons;
static atomic_uint s_ios_touch_sticks = 0x80808080u;
static atomic_uint_least64_t s_ios_touch_sensors;
static atomic_int s_ios_sixaxis_mode = 0; /* 0=hybrid, 1=sensors, 2=rstick */

void bakugan_ios_touch_button(uint16_t button, int pressed)
{
    if (pressed)
        atomic_fetch_or_explicit(&s_ios_touch_buttons, (unsigned)button, memory_order_relaxed);
    else
        atomic_fetch_and_explicit(&s_ios_touch_buttons, ~(unsigned)button, memory_order_relaxed);
}

void bakugan_ios_touch_set_sticks(uint8_t lx, uint8_t ly, uint8_t rx, uint8_t ry)
{
    const unsigned packed = (unsigned)lx | ((unsigned)ly << 8) | ((unsigned)rx << 16) | ((unsigned)ry << 24);
    atomic_store_explicit(&s_ios_touch_sticks, packed, memory_order_relaxed);
}

void bakugan_ios_touch_set_sensors(int enabled, uint16_t sx, uint16_t sy, uint16_t sz, uint16_t sg)
{
    uint64_t packed = 0;
    if (enabled) {
        const uint64_t cx = sx > 1023u ? 1023u : sx;
        const uint64_t cy = sy > 1023u ? 1023u : sy;
        const uint64_t cz = sz > 1023u ? 1023u : sz;
        const uint64_t cg = sg > 1023u ? 1023u : sg;
        packed = (1ULL << 40) | cx | (cy << 10) | (cz << 20) | (cg << 30);
    }
    atomic_store_explicit(&s_ios_touch_sensors, packed, memory_order_relaxed);
}

void bakugan_ios_set_sixaxis_mode(int mode)
{
    if (mode < 0 || mode > 2)
        mode = 0;
    atomic_store_explicit(&s_ios_sixaxis_mode, mode, memory_order_relaxed);
}

void bakugan_ios_touch_reset(void)
{
    atomic_store_explicit(&s_ios_touch_buttons, 0, memory_order_relaxed);
    atomic_store_explicit(&s_ios_touch_sticks, 0x80808080u, memory_order_relaxed);
    atomic_store_explicit(&s_ios_touch_sensors, 0, memory_order_relaxed);
}
#endif
""",
)
replace(
    pad,
    "    /* PAD_REPLAY: a recorded playthrough overrides the host pad. Applied here,",
    """#if TARGET_OS_IPHONE
    if (port_no == 0) {
        const unsigned touch = atomic_load_explicit(&s_ios_touch_buttons, memory_order_relaxed);
        data->button[CELL_PAD_BTN_OFFSET_DIGITAL1] |= (u16)(touch & 0xFF);
        data->button[CELL_PAD_BTN_OFFSET_DIGITAL2] |= (u16)(touch >> 8);
        const unsigned sticks = atomic_load_explicit(&s_ios_touch_sticks, memory_order_relaxed);
        const u8 tlx = (u8)(sticks & 0xFFu);
        const u8 tly = (u8)((sticks >> 8) & 0xFFu);
        const u8 trx = (u8)((sticks >> 16) & 0xFFu);
        const u8 try_ = (u8)((sticks >> 24) & 0xFFu);
        if (tlx != 128u || tly != 128u) {
            data->button[CELL_PAD_BTN_OFFSET_ANALOG_LEFT_X] = tlx;
            data->button[CELL_PAD_BTN_OFFSET_ANALOG_LEFT_Y] = tly;
        }
        if (trx != 128u || try_ != 128u) {
            data->button[CELL_PAD_BTN_OFFSET_ANALOG_RIGHT_X] = trx;
            data->button[CELL_PAD_BTN_OFFSET_ANALOG_RIGHT_Y] = try_;
        }
        static atomic_uint last_touch;
        if (atomic_exchange_explicit(&last_touch, touch, memory_order_relaxed) != touch)
            fprintf(stderr, "[touch] cellPad port=0 buttons=%04x sticks=%u,%u/%u,%u\\n",
                    touch, hs->analog_lx, hs->analog_ly, hs->analog_rx, hs->analog_ry);
    }
#endif
    /* PAD_REPLAY: a recorded playthrough overrides the host pad. Applied here,""",
)
replace(
    pad,
    """        pad_direction_motion(&data->button[CELL_PAD_BTN_OFFSET_SENSOR_X],
            up, down, left, right);""",
    """        pad_direction_motion(&data->button[CELL_PAD_BTN_OFFSET_SENSOR_X],
            up, down, left, right);
#if TARGET_OS_IPHONE
        if (port_no == 0 && !(data->button[CELL_PAD_BTN_OFFSET_DIGITAL1] & CELL_PAD_CTRL_R3)) {
            const int smode = atomic_load_explicit(&s_ios_sixaxis_mode, memory_order_relaxed);
            const int rx = (int)data->button[CELL_PAD_BTN_OFFSET_ANALOG_RIGHT_X] - 128;
            const int ry = (int)data->button[CELL_PAD_BTN_OFFSET_ANALOG_RIGHT_Y] - 128;
            const int rs_deflected = (rx < -16 || rx > 16 || ry < -16 || ry > 16);
            int sx = 512, sy = 399, sz = 512, sg = 512;
            int apply = 0;

            if (smode != 2) {
                const uint64_t sens = atomic_load_explicit(&s_ios_touch_sensors, memory_order_relaxed);
                if (sens & (1ULL << 40)) {
                    sx = (int)(sens & 0x3FFu);
                    sy = (int)((sens >> 10) & 0x3FFu);
                    sz = (int)((sens >> 20) & 0x3FFu);
                    sg = (int)((sens >> 30) & 0x3FFu);
                    apply = 1;
                }
            }
            if ((smode == 2) || (smode == 0 && rs_deflected)) {
                const float fx = (float)rx / 127.0f;
                const float fy = (float)ry / 127.0f;
                sx += (int)(fx * 113.0f);
                sz += (int)(fy * 113.0f);
                sg += (int)(fx * 123.0f);
                apply = 1;
            }
            if (apply) {
                data->button[CELL_PAD_BTN_OFFSET_SENSOR_X] = (u16)(sx < 0 ? 0 : (sx > 1023 ? 1023 : sx));
                data->button[CELL_PAD_BTN_OFFSET_SENSOR_Y] = (u16)(sy < 0 ? 0 : (sy > 1023 ? 1023 : sy));
                data->button[CELL_PAD_BTN_OFFSET_SENSOR_Z] = (u16)(sz < 0 ? 0 : (sz > 1023 ? 1023 : sz));
                data->button[CELL_PAD_BTN_OFFSET_SENSOR_G] = (u16)(sg < 0 ? 0 : (sg > 1023 ? 1023 : sg));
            }
        }
#endif""",
)

audio = root / "libs/audio/cellAudio.c"
replace(
    audio,
    """static void audio_backend_submit(const float* stereo_samples, u32 num_samples)
{
    if (s_sdl_audio_dev) {
        SDL_QueueAudio(s_sdl_audio_dev, stereo_samples,
                       num_samples * 2 * sizeof(float));
    }
}""",
    """#ifdef __APPLE__
static int s_ios_audio_mute = -1;

void bakugan_ios_set_mute(int muted)
{
    __atomic_store_n(&s_ios_audio_mute, muted ? 1 : 0, __ATOMIC_RELAXED);
}

int bakugan_ios_is_muted(void)
{
    int cur = __atomic_load_n(&s_ios_audio_mute, __ATOMIC_RELAXED);
    if (cur < 0) {
        const char* env = getenv("PS3_MUTE");
        cur = (env && atoi(env) != 0) ? 1 : 0;
        __atomic_store_n(&s_ios_audio_mute, cur, __ATOMIC_RELAXED);
    }
    return cur;
}
#endif

static void audio_backend_submit(const float* stereo_samples, u32 num_samples)
{
    if (!s_sdl_audio_dev)
        return;
#ifdef __APPLE__
    if (bakugan_ios_is_muted()) {
        static const float silence[512];
        u32 left = num_samples * 2u;
        while (left > 0u) {
            const u32 chunk = left > 512u ? 512u : left;
            SDL_QueueAudio(s_sdl_audio_dev, silence, chunk * (u32)sizeof(float));
            left -= chunk;
        }
        return;
    }
#endif
    SDL_QueueAudio(s_sdl_audio_dev, stereo_samples,
                   num_samples * 2 * sizeof(float));
}""",
)

engine_h = root / "libs/video/rsx_draw_engine.h"
engine = root / "libs/video/rsx_draw_engine.c"
replace(
    engine_h,
    """    RSX_BE_FMT_BC2,
    RSX_BE_FMT_BC3,""",
    """    RSX_BE_FMT_BC2,
    RSX_BE_FMT_BC3,
    RSX_BE_FMT_BC7,""",
)
replace(
    engine_h,
    "u32  rsx_draw_engine_readback_center(void);",
    """u32  rsx_draw_engine_readback_center(void);

typedef int (*rsx_eng_tex_override_fn)(
    const u8* src, u32 w, u32 h, u32 rsx_fmt, u32 pitch, int cube,
    u32* out_be_fmt, u32* out_w, u32* out_h, u32* out_mips,
    const u8** out_data, u32* out_is_bc7, int* out_prompt_eligible,
    void** out_free_ptr);
void rsx_draw_engine_set_tex_override(rsx_eng_tex_override_fn fn);
void rsx_draw_engine_bump_prompt_gen(void);""",
)
replace(
    engine,
    """typedef struct {
    u32 location, offset;
    u32 w, h;
    u32 pitch;              /* guest bytes per row, from SET_SURFACE_PITCH */""",
    """typedef struct {
    u32 location, offset;
    u32 w, h;
    u32 host_w, host_h;
    u32 pitch;              /* guest bytes per row, from SET_SURFACE_PITCH */""",
)
replace(
    engine,
    """typedef struct {
    u32 location, offset;
    u32 w, h;
    u32 handle;""",
    """typedef struct {
    u32 location, offset;
    u32 w, h;
    u32 host_w, host_h;
    u32 handle;""",
)
replace(
    engine,
    """    u64 last_use_serial;
    u32 depth;                  /* slices of a 3D texture, else 1 */
} eng_texture;""",
    """    u64 last_use_serial;
    u32 depth;                  /* slices of a 3D texture, else 1 */
    u32 prompt_gen;
    u8 prompt_eligible;
} eng_texture;

static rsx_eng_tex_override_fn s_tex_override_fn;
static u32 s_prompt_gen = 1;

void rsx_draw_engine_set_tex_override(rsx_eng_tex_override_fn fn)
{
    s_tex_override_fn = fn;
}

void rsx_draw_engine_bump_prompt_gen(void)
{
    __atomic_fetch_add(&s_prompt_gen, 1u, __ATOMIC_RELAXED);
}

static u32 eng_render_scale_pct(void)
{
    static u32 sc = 0;
    if (!sc) {
        const char* e = getenv("PS3_RENDER_RESOLUTION");
        if (e && !strcmp(e, "2160p")) sc = 200u;
        else if (e && !strcmp(e, "1440p")) sc = 200u;
        else if (e && !strcmp(e, "1080p")) sc = 150u;
        else sc = 100u;
        fprintf(stderr, "[RSX scale] internal=%u%% (%s)\\n", sc, (e && *e) ? e : "720p");
    }
    return sc;
}

static u32 eng_scale_dim(u32 v, u32 sc)
{
    return (sc > 100u) ? ((v * sc + 50u) / 100u) : v;
}

static int eng_can_scale_rt(u32 w, u32 h, u32 sc)
{
    return sc > 100u && w >= 16u && h >= 16u &&
           eng_scale_dim(w, sc) <= 8192u && eng_scale_dim(h, sc) <= 8192u;
}

#ifdef __APPLE__
extern void bakugan_metal_readback_scaled(u32 surface, u32 guest_w, u32 guest_h,
                                          u32 x, u32 y, u32 w, u32 h,
                                          void* out, u32 out_pitch);
#endif""",
)
replace(
    engine,
    """    u32 seed_row = 0;
    const void* seed = eng_surface_seed(location, offset, want_w, want_h,
                                        want_fmt, &seed_row);
    const u32 handle = g.be->color_target_create(g.be->user, want_fmt,
                                                 want_w, want_h, seed, seed_row);
    if (!handle)
        return (slot < g.n_surfaces && g.surfaces[slot].handle) ? slot : ENG_INVALID;

    eng_surface* s = &g.surfaces[slot];
    if (s->feedback) { g.be->texture_release(g.be->user, s->feedback); s->feedback = 0; }
    if (s->handle) g.be->color_target_release(g.be->user, s->handle);
    s->location = location; s->offset = offset;
    s->w = want_w; s->h = want_h; s->fmt = want_fmt;""",
    """    const u32 sc = eng_render_scale_pct();
    const int scaled = eng_can_scale_rt(want_w, want_h, sc);
    const u32 host_w = scaled ? eng_scale_dim(want_w, sc) : want_w;
    const u32 host_h = scaled ? eng_scale_dim(want_h, sc) : want_h;
    u32 seed_row = 0;
    const void* seed = scaled ? NULL : eng_surface_seed(location, offset, want_w, want_h,
                                                        want_fmt, &seed_row);
    const u32 handle = g.be->color_target_create(g.be->user, want_fmt,
                                                 host_w, host_h, seed, seed_row);
    if (!handle)
        return (slot < g.n_surfaces && g.surfaces[slot].handle) ? slot : ENG_INVALID;

    eng_surface* s = &g.surfaces[slot];
    if (s->feedback) { g.be->texture_release(g.be->user, s->feedback); s->feedback = 0; }
    if (s->handle) g.be->color_target_release(g.be->user, s->handle);
    s->location = location; s->offset = offset;
    s->w = want_w; s->h = want_h; s->host_w = host_w; s->host_h = host_h; s->fmt = want_fmt;""",
)
replace(
    engine,
    """    g.be->submit_and_wait(g.be->user, RSX_BE_FLUSH_GUEST_REFERENCE);
    g.be->readback(g.be->user, s->handle, x, y, n, h, rows, n * bpp);""",
    """    g.be->submit_and_wait(g.be->user, RSX_BE_FLUSH_GUEST_REFERENCE);
#ifdef __APPLE__
    if (s->host_w && (s->host_w != s->w || s->host_h != s->h))
        bakugan_metal_readback_scaled(s->handle, s->w, s->h, x, y, n, h, rows, n * bpp);
    else
#endif
        g.be->readback(g.be->user, s->handle, x, y, n, h, rows, n * bpp);""",
)
replace(
    engine,
    """    const u32 handle = g.be->depth_target_create(g.be->user, want_w, want_h);
    if (!handle)
        return (slot < g.n_zdepths && g.zdepths[slot].handle) ? slot : ENG_INVALID;

    eng_zdepth* z = &g.zdepths[slot];
    if (z->handle) g.be->depth_target_release(g.be->user, z->handle);
    z->location = location; z->offset = offset;
    z->w = want_w; z->h = want_h;""",
    """    const u32 sc = eng_render_scale_pct();
    const int scaled = eng_can_scale_rt(want_w, want_h, sc);
    const u32 host_w = scaled ? eng_scale_dim(want_w, sc) : want_w;
    const u32 host_h = scaled ? eng_scale_dim(want_h, sc) : want_h;
    const u32 handle = g.be->depth_target_create(g.be->user, host_w, host_h);
    if (!handle)
        return (slot < g.n_zdepths && g.zdepths[slot].handle) ? slot : ENG_INVALID;

    eng_zdepth* z = &g.zdepths[slot];
    if (z->handle) g.be->depth_target_release(g.be->user, z->handle);
    z->location = location; z->offset = offset;
    z->w = want_w; z->h = want_h; z->host_w = host_w; z->host_h = host_h;""",
)
replace(
    engine,
    "    const u32 tex = g.be->depth_snapshot(g.be->user, z->handle, z->w, z->h);",
    "    const u32 tex = g.be->depth_snapshot(g.be->user, z->handle, z->host_w ? z->host_w : z->w, z->host_h ? z->host_h : z->h);",
)
replace(
    engine,
    """static u32 eng_texture_upload(u32 location, u32 offset, u32 fmt, u32 w, u32 h,
                              u32 levels, u32 pitch, int cube, u32 remap, u32 depth)""",
    """static u32 eng_texture_upload(u32 location, u32 offset, u32 fmt, u32 w, u32 h,
                              u32 levels, u32 pitch, int cube, u32 remap, u32 depth,
                              int* out_prompt_eligible)""",
)
replace(
    engine,
    """    const u32 handle = g.be->texture_create(g.be->user, eng_texfmt(lv[0].tl.fmt),
                                            w, h, nlv, faces, remap, fmt);""",
    """    if (out_prompt_eligible) *out_prompt_eligible = 0;
    if (!cube && s_tex_override_fn) {
        u32 ov_fmt = 0, ov_w = 0, ov_h = 0, ov_mips = 0, ov_bc7 = 0;
        const u8* ov_data = NULL;
        void* ov_free = NULL;
        int pel = 0;
        if (s_tex_override_fn(src, w, h, fmt, pitch, cube, &ov_fmt, &ov_w, &ov_h,
                              &ov_mips, &ov_data, &ov_bc7, &pel, &ov_free) &&
            ov_data && ov_w && ov_h && ov_mips) {
            if (out_prompt_eligible) *out_prompt_eligible = pel;
            const u32 ov_handle = g.be->texture_create(
                g.be->user, (rsx_be_format)ov_fmt, ov_w, ov_h, ov_mips, 1u,
                0x0000AAE4u, RSX_TEX_FMT_A8R8G8B8);
            if (ov_handle) {
                const u8* ptr = ov_data;
                for (u32 m = 0; m < ov_mips; m++) {
                    const u32 mw = (ov_w >> m) ? (ov_w >> m) : 1u;
                    const u32 mh = (ov_h >> m) ? (ov_h >> m) : 1u;
                    const u32 rbytes = ov_bc7 ? (((mw + 3u) / 4u) * 16u) : (mw * 4u);
                    const u32 rows = ov_bc7 ? ((mh + 3u) / 4u) : mh;
                    g.be->texture_upload(g.be->user, ov_handle, 0u, m, mw, mh, ptr, rbytes, rows);
                    ptr += (size_t)rbytes * rows;
                }
                if (ov_free) free(ov_free);
                return ov_handle;
            }
        }
        if (ov_free) free(ov_free);
    }

    const u32 handle = g.be->texture_create(g.be->user, eng_texfmt(lv[0].tl.fmt),
                                            w, h, nlv, faces, remap, fmt);""",
)
replace(
    engine,
    """            if (readable && hash != e->content_hash) {
                const u32 fresh = eng_texture_upload(location, offset, fmt, w, h,
                                                     levels, pitch, cube, remap, depth);
                if (fresh) {
                    g.be->texture_release(g.be->user, e->handle);
                    e->handle = fresh;
                    e->content_hash = hash;
                }
            }
        }
        e->last_use_serial = ++g.texture_use_serial;""",
    """            if (readable && hash != e->content_hash) {
                int pel = 0;
                const u32 fresh = eng_texture_upload(location, offset, fmt, w, h,
                                                     levels, pitch, cube, remap, depth, &pel);
                if (fresh) {
                    g.be->texture_release(g.be->user, e->handle);
                    e->handle = fresh;
                    e->content_hash = hash;
                    e->prompt_eligible = (u8)pel;
                    e->prompt_gen = __atomic_load_n(&s_prompt_gen, __ATOMIC_RELAXED);
                }
            }
        }
        if (e->handle && e->prompt_eligible) {
            const u32 cur_pgen = __atomic_load_n(&s_prompt_gen, __ATOMIC_RELAXED);
            if (e->prompt_gen != cur_pgen) {
                int pel = 1;
                const u32 fresh = eng_texture_upload(location, offset, fmt, w, h,
                                                     levels, pitch, cube, remap, depth, &pel);
                if (fresh) {
                    g.be->texture_release(g.be->user, e->handle);
                    e->handle = fresh;
                    e->prompt_eligible = (u8)pel;
                    e->prompt_gen = cur_pgen;
                }
            }
        }
        e->last_use_serial = ++g.texture_use_serial;""",
)
replace(
    engine,
    """    e.handle = eng_texture_upload(location, offset, fmt, w, h, levels, pitch,
                                  cube, remap, depth);""",
    """    { int pel = 0;
      e.handle = eng_texture_upload(location, offset, fmt, w, h, levels, pitch,
                                    cube, remap, depth, &pel);
      e.prompt_eligible = (u8)pel;
      e.prompt_gen = __atomic_load_n(&s_prompt_gen, __ATOMIC_RELAXED); }""",
)
replace(
    engine,
    """    g.be->set_viewport(g.be->user, 0.0f, 0.0f, W, H);

    /* The guest scissor intersected with the surface. The nv40 reset is a
     * full 4096x4096 window and a never-written register reads 0 here, which
     * the w == 0 test treats as no scissor, so only a real game scissor
     * narrows anything (rsx_live_draw.c:6180-6197). */
    {
        u32 sx = 0, sy = 0;
        u32 sw = g.surfaces[target].w, sh = g.surfaces[target].h;
        const u32 h = rsx_dsp_reg(&g.rsx, M_SCISSOR_HORIZONTAL);
        const u32 v = rsx_dsp_reg(&g.rsx, M_SCISSOR_VERTICAL);
        /* The scissor is in pixels: scale it to the sample grid. */
        const u32 gx = (h & 0xFFFFu) * sf.aa_sx, gw = (h >> 16) * sf.aa_sx;
        const u32 gy = (v & 0xFFFFu) * sf.aa_sy, gh = (v >> 16) * sf.aa_sy;
        if (gw > 0 && gh > 0) {
            u32 right = sx + sw, bottom = sy + sh;
            if (gx > sx) sx = gx;
            if (gy > sy) sy = gy;
            if (gx + gw < right)  right = gx + gw;
            if (gy + gh < bottom) bottom = gy + gh;
            sw = right > sx ? right - sx : 0;
            sh = bottom > sy ? bottom - sy : 0;
        }
        g.be->set_scissor(g.be->user, sx, sy, sw, sh);
    }""",
    """    const eng_surface* ts = &g.surfaces[target];
    const float sx_scale = (ts->host_w && ts->w) ? ((float)ts->host_w / (float)ts->w) : 1.0f;
    const float sy_scale = (ts->host_h && ts->h) ? ((float)ts->host_h / (float)ts->h) : 1.0f;
    g.be->set_viewport(g.be->user, 0.0f, 0.0f, W * sx_scale, H * sy_scale);

    /* The guest scissor intersected with the surface. The nv40 reset is a
     * full 4096x4096 window and a never-written register reads 0 here, which
     * the w == 0 test treats as no scissor, so only a real game scissor
     * narrows anything (rsx_live_draw.c:6180-6197). */
    {
        u32 sx = 0, sy = 0;
        u32 sw = ts->w, sh = ts->h;
        const u32 h = rsx_dsp_reg(&g.rsx, M_SCISSOR_HORIZONTAL);
        const u32 v = rsx_dsp_reg(&g.rsx, M_SCISSOR_VERTICAL);
        /* The scissor is in pixels: scale it to the sample grid. */
        const u32 gx = (h & 0xFFFFu) * sf.aa_sx, gw = (h >> 16) * sf.aa_sx;
        const u32 gy = (v & 0xFFFFu) * sf.aa_sy, gh = (v >> 16) * sf.aa_sy;
        if (gw > 0 && gh > 0) {
            u32 right = sx + sw, bottom = sy + sh;
            if (gx > sx) sx = gx;
            if (gy > sy) sy = gy;
            if (gx + gw < right)  right = gx + gw;
            if (gy + gh < bottom) bottom = gy + gh;
            sw = right > sx ? right - sx : 0;
            sh = bottom > sy ? bottom - sy : 0;
        }
        const u32 hmax_w = ts->host_w ? ts->host_w : ts->w;
        const u32 hmax_h = ts->host_h ? ts->host_h : ts->h;
        u32 hsx = (u32)(sx * sx_scale + 0.5f);
        u32 hsy = (u32)(sy * sy_scale + 0.5f);
        u32 hsw = (u32)(sw * sx_scale + 0.5f);
        u32 hsh = (u32)(sh * sy_scale + 0.5f);
        if (hsx > hmax_w) hsx = hmax_w;
        if (hsy > hmax_h) hsy = hmax_h;
        if (hsx + hsw > hmax_w) hsw = hmax_w - hsx;
        if (hsy + hsh > hmax_h) hsh = hmax_h - hsy;
        g.be->set_scissor(g.be->user, hsx, hsy, hsw, hsh);
    }""",
)
replace(
    engine,
    "    g.be->readback(g.be->user, s->handle, s->w / 2u, s->h / 2u, 1, 1, px, 4);",
    """#ifdef __APPLE__
    if (s->host_w && (s->host_w != s->w || s->host_h != s->h))
        bakugan_metal_readback_scaled(s->handle, s->w, s->h, s->w / 2u, s->h / 2u, 1, 1, px, 4);
    else
#endif
        g.be->readback(g.be->user, s->handle, s->w / 2u, s->h / 2u, 1, 1, px, 4);""",
)
replace(
    backend,
    """    case RSX_BE_FMT_BC2:             return MTLPixelFormatBC2_RGBA;
    case RSX_BE_FMT_BC3:             return MTLPixelFormatBC3_RGBA;""",
    """    case RSX_BE_FMT_BC2:             return MTLPixelFormatBC2_RGBA;
    case RSX_BE_FMT_BC3:             return MTLPixelFormatBC3_RGBA;
    case RSX_BE_FMT_BC7:             return MTLPixelFormatBC7_RGBAUnorm;""",
)
replace(
    backend,
    """static int   s_eng_fxaa = -1;
static float s_eng_sharpen = -1.0f;
static id<MTLRenderPipelineState> s_eng_fxaa_pso;
static MTLPixelFormat             s_eng_fxaa_pso_fmt;
static id<MTLTexture>             s_eng_fxaa_tex;

static float eng_sharpen_from(const char* e)
{
    if (!e || !*e) return 0.0f;
    const double v = strtod(e, NULL);
    return !(v > 0.0) ? 0.0f : v > 1.0 ? 1.0f : (float)v;
}

static void eng_post_options(void)
{
    if (s_eng_fxaa < 0) {
        const char* e = getenv("PS3_AA");
        s_eng_fxaa = (e && !strcasecmp(e, "fxaa"));
        if (e && *e && !s_eng_fxaa && strcasecmp(e, "off") && strcmp(e, "0"))
            fprintf(stderr, "[RSX metal] PS3_AA=%s unknown (fxaa); off\\n", e);
    }
    if (s_eng_sharpen < 0.0f) s_eng_sharpen = eng_sharpen_from(getenv("PS3_SHARPEN"));
    static int logged;
    if (!logged++ && (s_eng_fxaa || s_eng_sharpen > 0.0f))
        fprintf(stderr, "[RSX metal] present: AA %s, sharpen %.2f\\n",
                s_eng_fxaa ? "FXAA" : "off", (double)s_eng_sharpen);
}""",
    """static int   s_eng_fxaa = -1;
static float s_eng_sharpen = -1.0f;
static int   s_eng_upscale = -1;
static float s_eng_grade_sat = 1.0f;
static float s_eng_grade_con = 1.0f;
static float s_eng_grade_gam = 1.0f;
static int   s_eng_grade_init = 0;
static id<MTLRenderPipelineState> s_eng_fxaa_pso;
static MTLPixelFormat             s_eng_fxaa_pso_fmt;
static id<MTLTexture>             s_eng_fxaa_tex;
static id<MTLRenderPipelineState> s_eng_scale_pso;
static MTLPixelFormat             s_eng_scale_pso_fmt;
static id<MTLTexture>             s_eng_scale_rt;
#if TARGET_OS_IPHONE
static id<MTLFXSpatialScaler>     s_eng_mfx API_AVAILABLE(ios(16.0));
static MTLPixelFormat             s_eng_mfx_fmt;
static u32                        s_eng_mfx_iw, s_eng_mfx_ih, s_eng_mfx_ow, s_eng_mfx_oh;
static id<MTLTexture>             s_eng_mfx_out;
#endif

static float eng_sharpen_from(const char* e)
{
    if (!e || !*e) return 0.0f;
    const double v = strtod(e, NULL);
    return !(v > 0.0) ? 0.0f : v > 1.0 ? 1.0f : (float)v;
}

static void eng_post_options(void)
{
    if (s_eng_fxaa < 0) {
        const char* e = getenv("PS3_AA");
        s_eng_fxaa = (e && !strcasecmp(e, "fxaa"));
        if (e && *e && !s_eng_fxaa && strcasecmp(e, "off") && strcmp(e, "0"))
            fprintf(stderr, "[RSX metal] PS3_AA=%s unknown (fxaa); off\\n", e);
    }
    if (s_eng_sharpen < 0.0f) s_eng_sharpen = eng_sharpen_from(getenv("PS3_SHARPEN"));
    if (s_eng_upscale < 0) {
        const char* u = getenv("PS3_UPSCALE");
        s_eng_upscale = (u && !strcasecmp(u, "metalfx")) ? 1 : 0;
    }
    if (!s_eng_grade_init) {
        s_eng_grade_init = 1;
        const char* g = getenv("PS3_GRADE");
        if (g && !strcasecmp(g, "vivid")) {
            s_eng_grade_sat = 1.18f; s_eng_grade_con = 1.06f; s_eng_grade_gam = 1.0f;
        } else if (g && !strcasecmp(g, "anime")) {
            s_eng_grade_sat = 1.32f; s_eng_grade_con = 1.14f; s_eng_grade_gam = 0.94f;
        }
    }
    static int logged;
    if (!logged++)
        fprintf(stderr, "[RSX metal] present: AA=%s upscale=%s sharpen=%.2f grade=%.2f/%.2f/%.2f\\n",
                s_eng_fxaa ? "FXAA" : "off", s_eng_upscale ? "MetalFX" : "off",
                (double)s_eng_sharpen, (double)s_eng_grade_sat,
                (double)s_eng_grade_con, (double)s_eng_grade_gam);
}""",
)
replace(
    backend,
    r'''"struct PresentP { float gamma; float sharp; float2 px; };\n"
"fragment float4 eng_present_fs(BOut i [[stage_in]],\n"
"                               texture2d<float> src [[texture(0)]],\n"
"                               sampler s [[sampler(0)]],\n"
"                               constant PresentP& p [[buffer(0)]]) {\n"''',
    r'''"struct PresentP { float gamma; float sharp; float2 px; float sat; float con; float gam; float pad; };\n"
"fragment float4 eng_present_fs(BOut i [[stage_in]],\n"
"                               texture2d<float> src [[texture(0)]],\n"
"                               sampler s [[sampler(0)]],\n"
"                               constant PresentP& p [[buffer(0)]]) {\n"''',
)
replace(
    backend,
    r'''"    if (p.gamma != 1.0) c.rgb = pow(max(c.rgb, 0.0), float3(p.gamma));\n"
"    return c;\n"
"}\n"''',
    r'''"    if (p.sat != 1.0 || p.con != 1.0 || p.gam != 1.0) {\n"
"        float luma = dot(c.rgb, float3(0.2126, 0.7152, 0.0722));\n"
"        c.rgb = saturate(mix(float3(luma), c.rgb, p.sat));\n"
"        c.rgb = saturate((c.rgb - 0.5) * p.con + 0.5);\n"
"        if (p.gam != 1.0) c.rgb = pow(max(c.rgb, 0.0), float3(p.gam));\n"
"    }\n"
"    if (p.gamma != 1.0) c.rgb = pow(max(c.rgb, 0.0), float3(p.gamma));\n"
"    return c;\n"
"}\n"''',
)
replace(
    backend,
    """    if (!src || !dst || !s_eng_helper_lib) return;
    eng_post_options();
    if (s_eng_fxaa) { id<MTLTexture> t = eng_fxaa(cb, src); if (t) src = t; }
    if (!s_eng_blit_pso || s_eng_blit_pso_fmt != [dst pixelFormat]) {""",
    """    if (!src || !dst || !s_eng_helper_lib) return;
    eng_post_options();
    if (s_eng_fxaa) { id<MTLTexture> t = eng_fxaa(cb, src); if (t) src = t; }
#if TARGET_OS_IPHONE
    if (s_eng_upscale && [dst width] > [src width] && [dst height] > [src height]) {
        if (@available(iOS 16.0, *)) {
            if ([MTLFXSpatialScalerDescriptor supportsDevice:s_dev]) {
                const u32 iw = (u32)[src width], ih = (u32)[src height];
                const u32 ow = (u32)[dst width], oh = (u32)[dst height];
                const MTLPixelFormat fmt = [src pixelFormat];
                if (!s_eng_mfx || s_eng_mfx_fmt != fmt ||
                    s_eng_mfx_iw != iw || s_eng_mfx_ih != ih ||
                    s_eng_mfx_ow != ow || s_eng_mfx_oh != oh) {
                    MTLFXSpatialScalerDescriptor* md = [MTLFXSpatialScalerDescriptor new];
                    md.colorTextureFormat  = fmt;
                    md.outputTextureFormat = fmt;
                    md.inputWidth          = iw;
                    md.inputHeight         = ih;
                    md.outputWidth         = ow;
                    md.outputHeight        = oh;
                    md.colorProcessingMode = MTLFXSpatialScalerColorProcessingModePerceptual;
                    s_eng_mfx = [md newSpatialScalerWithDevice:s_dev];
                    s_eng_mfx_fmt = fmt;
                    s_eng_mfx_iw = iw; s_eng_mfx_ih = ih;
                    s_eng_mfx_ow = ow; s_eng_mfx_oh = oh;
                    s_eng_mfx_out = nil;
                    if (s_eng_mfx) {
                        MTLTextureDescriptor* td =
                            [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:fmt
                                                                               width:ow height:oh
                                                                           mipmapped:NO];
                        td.storageMode = MTLStorageModePrivate;
                        td.usage = s_eng_mfx.outputTextureUsage | MTLTextureUsageShaderRead;
                        s_eng_mfx_out = [s_dev newTextureWithDescriptor:td];
                    }
                }
                if (s_eng_mfx && s_eng_mfx_out &&
                    ([src usage] & s_eng_mfx.colorTextureUsage) == s_eng_mfx.colorTextureUsage) {
                    s_eng_mfx.colorTexture = src;
                    s_eng_mfx.inputContentWidth = iw;
                    s_eng_mfx.inputContentHeight = ih;
                    s_eng_mfx.outputTexture = s_eng_mfx_out;
                    [s_eng_mfx encodeToCommandBuffer:cb];
                    src = s_eng_mfx_out;
                }
            }
        }
    }
#endif
    if (!s_eng_blit_pso || s_eng_blit_pso_fmt != [dst pixelFormat]) {""",
)
replace(
    backend,
    """    [e setFragmentSamplerState:s_eng_point_sampler atIndex:0];
    /* The video out's gamma (cellVideoOutSetGamma, the title's brightness
     * setting): out = in^gamma, as RPCS3's calibration pass applies it. The
     * sharpening taps are one source texel apart. */
    { extern float cellAvconfExt_display_gamma(void);
      const struct { float gamma, sharp, px[2]; } p = {
          cellAvconfExt_display_gamma(), s_eng_sharpen,
          { 1.0f / (float)[src width], 1.0f / (float)[src height] } };
      [e setFragmentBytes:&p length:sizeof p atIndex:0]; }""",
    """    const bool diffSize = ([src width] != [dst width] || [src height] != [dst height]);
    [e setFragmentSamplerState:(diffSize ? s_eng_linear_sampler : s_eng_point_sampler) atIndex:0];
    /* The video out's gamma (cellVideoOutSetGamma, the title's brightness
     * setting): out = in^gamma, as RPCS3's calibration pass applies it. The
     * sharpening taps are one source texel apart. */
    { extern float cellAvconfExt_display_gamma(void);
      const struct { float gamma, sharp, px[2], sat, con, gam, pad; } p = {
          cellAvconfExt_display_gamma(), s_eng_sharpen,
          { 1.0f / (float)[src width], 1.0f / (float)[src height] },
          s_eng_grade_sat, s_eng_grade_con, s_eng_grade_gam, 0.0f };
      [e setFragmentBytes:&p length:sizeof p atIndex:0]; }""",
)
replace(
    backend,
    """static void eng_encode_and_commit(id<MTLTexture> present_dst)
{
    s_eng_checked_completed = 0;
    @autoreleasepool {
        id<CAMetalDrawable> drawable = nil;
        id<MTLTexture> dst = nil;
        const int windowed_present = (present_dst && !s_headless);
        { const uint64_t w0 = PS3_FT_ON() ? ps3_ft_now() : 0;
          if (windowed_present) dispatch_semaphore_wait(s_inflight, DISPATCH_TIME_FOREVER);
          if (w0 && windowed_present) { const uint64_t w1 = ps3_ft_now();
              if (w1 - w0 >= ps3_ft_min_ns()) ps3_ft_span(PS3_FT_GPU_WAIT, 0, 2, 0, w0, w1); } }
        if (present_dst) {
            if (s_headless) {
                dst = s_offscreen;
            } else {
                drawable = [s_layer nextDrawable];""",
    """#if TARGET_OS_IPHONE
void bakugan_metal_readback_scaled(u32 surface, u32 guest_w, u32 guest_h,
                                   u32 x, u32 y, u32 w, u32 h,
                                   void* out, u32 out_pitch)
{
    id<MTLTexture> src = eng_obj(surface);
    if (!src || !s_dev || !s_queue || !s_eng_helper_lib || !guest_w || !guest_h ||
        !out || !out_pitch || !w || !h)
        return;
    if (x + w > guest_w || y + h > guest_h) return;
    @autoreleasepool {
        const MTLPixelFormat fmt = [src pixelFormat];
        if (!s_eng_scale_pso || s_eng_scale_pso_fmt != fmt) {
            MTLRenderPipelineDescriptor* pd = [MTLRenderPipelineDescriptor new];
            pd.vertexFunction = [s_eng_helper_lib newFunctionWithName:@"eng_fullscreen_vs"];
            pd.fragmentFunction = [s_eng_helper_lib newFunctionWithName:@"eng_blit_fs"];
            pd.colorAttachments[0].pixelFormat = fmt;
            NSError* err = nil;
            s_eng_scale_pso = [s_dev newRenderPipelineStateWithDescriptor:pd error:&err];
            if (!s_eng_scale_pso) return;
            s_eng_scale_pso_fmt = fmt;
        }
        if (!s_eng_scale_rt || [s_eng_scale_rt width] != guest_w ||
            [s_eng_scale_rt height] != guest_h || [s_eng_scale_rt pixelFormat] != fmt) {
            MTLTextureDescriptor* td =
                [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:fmt
                                                                   width:guest_w height:guest_h
                                                               mipmapped:NO];
            td.storageMode = MTLStorageModePrivate;
            td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
            s_eng_scale_rt = [s_dev newTextureWithDescriptor:td];
            if (!s_eng_scale_rt) return;
        }
        const size_t row_bytes = (size_t)w * 4u;
        const size_t copy_pitch = (row_bytes + 255u) & ~(size_t)255u;
        id<MTLBuffer> staging = [s_dev newBufferWithLength:copy_pitch * h
                                                 options:MTLResourceStorageModeShared];
        id<MTLCommandBuffer> cb = [s_queue commandBuffer];
        if (!staging || !cb) return;
        MTLRenderPassDescriptor* rp = [MTLRenderPassDescriptor renderPassDescriptor];
        rp.colorAttachments[0].texture = s_eng_scale_rt;
        rp.colorAttachments[0].loadAction = MTLLoadActionDontCare;
        rp.colorAttachments[0].storeAction = MTLStoreActionStore;
        id<MTLRenderCommandEncoder> enc = [cb renderCommandEncoderWithDescriptor:rp];
        if (!enc) return;
        [enc setRenderPipelineState:s_eng_scale_pso];
        [enc setFragmentTexture:src atIndex:0];
        [enc setFragmentSamplerState:s_eng_linear_sampler atIndex:0];
        [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [enc endEncoding];
        id<MTLBlitCommandEncoder> blit = [cb blitCommandEncoder];
        if (!blit) return;
        [blit copyFromTexture:s_eng_scale_rt sourceSlice:0 sourceLevel:0
                 sourceOrigin:MTLOriginMake(x, y, 0) sourceSize:MTLSizeMake(w, h, 1)
                     toBuffer:staging destinationOffset:0
          destinationBytesPerRow:copy_pitch destinationBytesPerImage:copy_pitch * h];
        [blit endEncoding];
        [cb commit];
        [cb waitUntilCompleted];
        if ([cb status] == MTLCommandBufferStatusCompleted && ![cb error]) {
            const u8* bytes = [staging contents];
            for (u32 r = 0; r < h; r++)
                memcpy((u8*)out + (size_t)r * out_pitch, bytes + (size_t)r * copy_pitch, row_bytes);
        }
    }
}
#endif

static void eng_encode_and_commit(id<MTLTexture> present_dst)
{
    s_eng_checked_completed = 0;
    @autoreleasepool {
        id<CAMetalDrawable> drawable = nil;
        id<MTLTexture> dst = nil;
        const int windowed_present = (present_dst && !s_headless);
        { const uint64_t w0 = PS3_FT_ON() ? ps3_ft_now() : 0;
          if (windowed_present) dispatch_semaphore_wait(s_inflight, DISPATCH_TIME_FOREVER);
          if (w0 && windowed_present) { const uint64_t w1 = ps3_ft_now();
              if (w1 - w0 >= ps3_ft_min_ns()) ps3_ft_span(PS3_FT_GPU_WAIT, 0, 2, 0, w0, w1); } }
        if (present_dst) {
            if (s_headless) {
                dst = s_offscreen;
            } else {
#if TARGET_OS_IPHONE
                eng_post_options();
                u32 tw = (u32)[present_dst width], th = (u32)[present_dst height];
                if (s_eng_upscale) {
                    const u32 ow = __atomic_load_n(&s_ios_out_w, __ATOMIC_RELAXED);
                    const u32 oh = __atomic_load_n(&s_ios_out_h, __ATOMIC_RELAXED);
                    if (ow > tw && oh > th) { tw = ow; th = oh; }
                }
                if (tw && th &&
                    ((u32)s_layer.drawableSize.width != tw || (u32)s_layer.drawableSize.height != th))
                    s_layer.drawableSize = CGSizeMake((CGFloat)tw, (CGFloat)th);
#endif
                drawable = [s_layer nextDrawable];""",
)
gcm = root / "libs/video/cellGcmSys.c"
replace(
    gcm,
    """                { static int eng = -1;
                  if (eng < 0) eng = rsx_draw_engine_enabled();
                  if (eng) rsx_draw_engine_method((subch << 13) | m, vm_read32(dea)); }""",
    """                { static int eng = -1;
                  if (eng < 0) eng = rsx_draw_engine_enabled();
                  const u32 eng_m = (subch << 13) | m;
                  if (eng && (subch == 0 || (subch == 1 && !s1_2d) ||
                              eng_m == 0xE920u || eng_m == 0xE924u || eng_m == 0xE944u))
                      rsx_draw_engine_method(eng_m, vm_read32(dea)); }""",
)
replace(
    engine,
    """void rsx_draw_engine_guest_wrote(u32 location, u32 offset, u32 pitch, u32 w, u32 h)
{
    if (!g.ready || !g.be->color_target_write || !pitch || !w || !h) return;""",
    """static void eng_textures_touch(u32 location, u32 offset, u32 bytes);

void rsx_draw_engine_guest_wrote(u32 location, u32 offset, u32 pitch, u32 w, u32 h)
{
    if (!g.ready || !pitch || !w || !h) return;
    eng_textures_touch(location, offset, pitch * h);
    if (!g.be->color_target_write) return;""",
)
replace(
    engine,
    """static void eng_textures_touch(u32 location, u32 offset, u32 bytes)
{
    for (u32 i = 0; i < g.n_textures; i++) {
        eng_texture* e = &g.textures[i];
        if (e->location == location && e->offset >= offset && e->offset - offset < bytes) {
            e->last_hash_frame = g.frames - 1u;
            e->last_full_frame = g.frames - ENG_TEXHASH_FULL_EVERY;   /* hash it all */
        }
    }
}""",
    """static void eng_textures_touch(u32 location, u32 offset, u32 bytes)
{
    for (u32 i = 0; i < g.n_textures; i++) {
        eng_texture* e = &g.textures[i];
        const u64 span = e->pitch ? (u64)e->pitch * e->height : (u64)e->width * e->height * 4u;
        if (e->location == location &&
            ((e->offset >= offset && (u64)(e->offset - offset) < bytes) ||
             (offset >= e->offset && (u64)(offset - e->offset) < span))) {
            e->last_hash_frame = g.frames - 1u;
            e->last_full_frame = g.frames - ENG_TEXHASH_FULL_EVERY;   /* hash it all */
        }
    }
}""",
)
fp = root / "libs/video/rsx_fp_decompiler.c"
replace(
    fp,
    """int rsx_fp_apply_alpha_test_buffered(
    char* hlsl, u32 out_size, u32 func)""",
    """int rsx_fp_apply_alpha_test_buffered_format(
    char* hlsl, u32 out_size, u32 func, int unorm8)""",
)
replace(
    fp,
    "static void fp_alpha_pass_expr(u32 cmp, const char* alpha, char* out, u32 out_size)",
    "static void fp_alpha_pass_expr(u32 cmp, const char* result, char* out, u32 out_size)",
)
replace(
    fp,
    'snprintf(out, out_size, "%s.a %s _rsx_alpha_ref", alpha, op[cmp]);',
    'snprintf(out, out_size, "%s %s _rsx_alpha_ref", result, op[cmp]);',
)
replace(
    fp,
    """    char pass[96];
    fp_alpha_pass_expr(cmp, mrt ? "_rsx_out.t0" : "_rsx_out", pass, sizeof(pass));
    char suffix[512];
    const int n = snprintf(suffix, sizeof(suffix),""",
    """    char pass[96];
    fp_alpha_pass_expr(cmp, mrt ? "_rsx_out.t0.a" : "_rsx_out.a", pass, sizeof(pass));
    char suffix[512];
    const int n = snprintf(suffix, sizeof(suffix),""",
)
replace(
    fp,
    """    char pass[96];
    fp_alpha_pass_expr(cmp, mrt ? "_rsx_out.t0" : "_rsx_out", pass, sizeof(pass));
    char suffix[512];
    const int n = snprintf(
        suffix, sizeof(suffix),
        "    %s _rsx_out = %s;\\n"
        "    const float _rsx_alpha_ref = fp_alpha.x;\\n" """.rstrip(),
    """    const char* alpha = mrt ? "_rsx_out.t0.a" : "_rsx_out.a";
    char result[80], pass[120];
    // Match the normalized color ROP while retaining the alpha used for blending.
    if (unorm8) {
        snprintf(result, sizeof result, "(floor(saturate(%s) * 255.0 + 0.5) / 255.0)", alpha);
        alpha = result;
    }
    fp_alpha_pass_expr(cmp, alpha, pass, sizeof pass);
    char suffix[512];
    const int n = snprintf(
        suffix, sizeof(suffix),
        "    %s _rsx_out = %s;\\n"
        "    const float _rsx_alpha_ref = fp_alpha.x;\\n" """.rstrip(),
)
replace(
    fp,
    "int rsx_fp_apply_alpha_test_buffered_format(",
    """int rsx_fp_apply_alpha_test_buffered_format(char* hlsl, u32 out_size, u32 func, int unorm8);

int rsx_fp_apply_alpha_test_buffered(char* hlsl, u32 out_size, u32 func)
{
    return rsx_fp_apply_alpha_test_buffered_format(hlsl, out_size, func, 0);
}

int rsx_fp_apply_alpha_test_buffered_format(""",
)
replace(
    engine,
    "static u32 eng_pipeline_get(",
    """extern int rsx_fp_apply_alpha_test_buffered_format(char*, u32, u32, int);

static u32 eng_pipeline_get(""",
)
replace(
    engine,
    """            rsx_fp_apply_alpha_test_buffered(s_ps_hlsl, sizeof s_ps_hlsl,
                                             rs->alpha_func) < 0)""",
    """            rsx_fp_apply_alpha_test_buffered_format(s_ps_hlsl, sizeof s_ps_hlsl,
                rs->alpha_func, rt_fmt == RSX_BE_FMT_R8G8B8A8) < 0)""",
)
replace(
    engine,
    '        fprintf(f, "P6\\n%u %u\\n255\\n", s->w, s->h);',
    """        size_t nonblack = 0;
        for (size_t i = 0; i < (size_t)s->w * s->h; i++)
            nonblack += (rgb[i * 3] | rgb[i * 3 + 1] | rgb[i * 3 + 2]) != 0;
        fprintf(stderr, "[scanout] capture %s target=%08x size=%ux%u nonblack=%zu\\n",
                strrchr(path, '/') ? strrchr(path, '/') + 1 : path, s->offset, s->w, s->h, nonblack);
        fprintf(f, "P6\\n%u %u\\n255\\n", s->w, s->h);""",
)
replace(
    engine,
    """    pd_present(target);
    g.last_present_surface = target;""",
    """#if defined(__APPLE__)
    if ((g.frames >= 30 && g.frames <= 150 && g.frames % 30 == 0) ||
        (g.frames > 150 && g.frames % 900 == 0))
        fprintf(stderr, "[scanout] frame=%u flip=%u target=%08x draws=%u\\n",
                g.frames, buffer_id, g.surfaces[target].offset, g.guest_draws);
#endif
    pd_present(target);
    g.last_present_surface = target;""",
)
replace(
    backend,
    """                if (!drawable) {           /* compositor is busy; skip */
                    dispatch_semaphore_signal(s_inflight);""",
    """                if (!drawable) {           /* compositor is busy; skip */
#if TARGET_OS_IPHONE
                    static int missed;
                    if (PS3_LOG_FIRST(missed, 8))
                        fprintf(stderr, "[scanout] CAMetalLayer returned no drawable\\n");
#endif
                    dispatch_semaphore_signal(s_inflight);""",
)
replace(
    backend,
    """        if (windowed_present) {
            dispatch_semaphore_t sem = s_inflight;
            [cb addCompletedHandler:^(id<MTLCommandBuffer> _unused) {
                (void)_unused;""",
    """        if (windowed_present) {
            dispatch_semaphore_t sem = s_inflight;
#if TARGET_OS_IPHONE
            static unsigned visible_frames;
            const unsigned frame = ++visible_frames;
            __atomic_fetch_add(&s_ios_present_frames, 1u, __ATOMIC_RELAXED);
            id<MTLBuffer> sample = nil;
            const MTLPixelFormat format = [present_dst pixelFormat];
            if (((frame <= 151 && frame % 30 == 1) || frame % 900 == 1) &&
                (format == MTLPixelFormatBGRA8Unorm || format == MTLPixelFormatRGBA8Unorm)) {
                sample = [s_dev newBufferWithLength:768 options:MTLResourceStorageModeShared];
                id<MTLBlitCommandEncoder> blit = sample ? [cb blitCommandEncoder] : nil;
                if (blit) {
                    const NSUInteger w = [present_dst width], h = [present_dst height];
                    for (NSUInteger i = 0; i < 3; ++i)
                        [blit copyFromTexture:present_dst sourceSlice:0 sourceLevel:0
                           sourceOrigin:MTLOriginMake(w * (i + 1) / 4, h * (i + 1) / 4, 0)
                           sourceSize:MTLSizeMake(1, 1, 1) toBuffer:sample destinationOffset:i * 256
                           destinationBytesPerRow:256 destinationBytesPerImage:256];
                    [blit endEncoding];
                } else {
                    sample = nil;
                }
            }
#endif
            [cb addCompletedHandler:^(id<MTLCommandBuffer> _unused) {
#if TARGET_OS_IPHONE
                if ([_unused status] == MTLCommandBufferStatusError) {
                    static int errors;
                    if (PS3_LOG_FIRST(errors, 8))
                        fprintf(stderr, "[scanout] Metal error frame=%u: %s\\n",
                                frame, _unused.error.description.UTF8String ?: "unknown");
                } else if ([_unused status] == MTLCommandBufferStatusCompleted) {
                    const double now_t = CACurrentMediaTime();
                    pthread_mutex_lock(&s_ios_perf_mu);
                    if (s_ios_last_present_t > 0.0) {
                        const double dt = (now_t - s_ios_last_present_t) * 1000.0;
                        if (dt > 0.5 && dt < 5000.0) {
                            s_ios_perf_ms[s_ios_perf_n % 120u] = dt;
                            s_ios_perf_n++;
                        }
                    }
                    s_ios_last_present_t = now_t;
                    pthread_mutex_unlock(&s_ios_perf_mu);
                    if (sample) {
                        const u32* pixels = [sample contents];
                        fprintf(stderr, "[scanout] GPU frame=%u format=%lu samples=%08x,%08x,%08x\\n",
                                frame, (unsigned long)format, pixels[0], pixels[64], pixels[128]);
                    }
                }
#endif
                (void)_unused;""",
)
loader = root / "runtime/ppu/ppu_loader.cpp"
replace(
    loader,
    "#include <unistd.h>\n#endif",
    """#include <unistd.h>
#ifdef __APPLE__
#include <TargetConditionals.h>
#endif
#endif""",
)

# This Windows-only diagnostic has an API-shaped name but no guest NID.
replace(
    root / "tools/gen_hle_nids.py",
    "        name = m.group(1)\n        out.append((compute_nid(name), name))",
    """        name = m.group(1)
        if name == "cell_audio_trace_event":
            continue
        out.append((compute_nid(name), name))""",
)
replace(
    loader,
    "    uintptr_t brk_now = (uintptr_t)sbrk(0);",
    """#if defined(__APPLE__) && TARGET_OS_IPHONE
    uintptr_t brk_now = 0;
#else
    uintptr_t brk_now = (uintptr_t)sbrk(0);
#endif""",
)
