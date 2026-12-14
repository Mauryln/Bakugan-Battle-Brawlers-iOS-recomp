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
#endif
#include <math.h>""",
)
replace(
    backend,
    """    MTLCullMode cull;
    MTLWinding  winding;
} EngPipeline;""",
    """    MTLCullMode cull;
    MTLWinding  winding;
    float       depth_bias, depth_bias_slope, depth_bias_clamp;
} EngPipeline;""",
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
extern int bakugan_ios_gc_poll(uint32_t port_no, uint16_t* buttons,
                               uint8_t* lx, uint8_t* ly, uint8_t* rx, uint8_t* ry,
                               uint8_t* l2, uint8_t* r2);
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
    """static void pad_poll_sdl2(void)
{
    SDL_GameControllerUpdate();

    for (int i = 0; i < PAD_MAX_HOST_PORTS; i++) {
        if (!s_sdl_controllers[i]) {
            /* Try to open newly connected controllers */
            if (SDL_IsGameController(i)) {
                s_sdl_controllers[i] = SDL_GameControllerOpen(i);
            }
        }

        SDL_GameController* gc = s_sdl_controllers[i];
        if (!gc || !SDL_GameControllerGetAttached(gc)) {
            s_host_state[i].connected = 0;
            if (gc) {
                SDL_GameControllerClose(gc);
                s_sdl_controllers[i] = NULL;
            }
            memset(&s_rumble[i], 0, sizeof s_rumble[i]);
            continue;
        }""",
    """static void pad_poll_sdl2(void)
{
#if TARGET_OS_IPHONE
    static int s_gc_prev_conn[PAD_MAX_HOST_PORTS];
    for (int i = 0; i < PAD_MAX_HOST_PORTS; i++) {
        u16 btns = 0;
        u8 lx = 128, ly = 128, rx = 128, ry = 128, l2 = 0, r2 = 0;
        if (!bakugan_ios_gc_poll((uint32_t)i, &btns, &lx, &ly, &rx, &ry, &l2, &r2)) {
            if (s_gc_prev_conn[i]) {
                s_gc_prev_conn[i] = 0;
                fprintf(stderr, "[cellPad] physical controller disconnected from port %d\\n", i);
            }
            memset(&s_host_state[i], 0, sizeof s_host_state[i]);
            s_host_state[i].analog_lx = 128;
            s_host_state[i].analog_ly = 128;
            s_host_state[i].analog_rx = 128;
            s_host_state[i].analog_ry = 128;
            continue;
        }
        if (!s_gc_prev_conn[i]) {
            s_gc_prev_conn[i] = 1;
            fprintf(stderr, "[cellPad] physical controller active on port %d (J%d)\\n", i, i + 1);
        }
        s_host_state[i].connected      = 1;
        s_host_state[i].buttons        = btns;
        s_host_state[i].analog_lx      = lx;
        s_host_state[i].analog_ly      = ly;
        s_host_state[i].analog_rx      = rx;
        s_host_state[i].analog_ry      = ry;
        s_host_state[i].trigger_l2     = l2;
        s_host_state[i].trigger_r2     = r2;
        s_host_state[i].press_up       = (btns & CELL_PAD_CTRL_UP)       ? 255 : 0;
        s_host_state[i].press_down     = (btns & CELL_PAD_CTRL_DOWN)     ? 255 : 0;
        s_host_state[i].press_left     = (btns & CELL_PAD_CTRL_LEFT)     ? 255 : 0;
        s_host_state[i].press_right    = (btns & CELL_PAD_CTRL_RIGHT)    ? 255 : 0;
        s_host_state[i].press_triangle = (btns & CELL_PAD_CTRL_TRIANGLE) ? 255 : 0;
        s_host_state[i].press_circle   = (btns & CELL_PAD_CTRL_CIRCLE)   ? 255 : 0;
        s_host_state[i].press_cross    = (btns & CELL_PAD_CTRL_CROSS)    ? 255 : 0;
        s_host_state[i].press_square   = (btns & CELL_PAD_CTRL_SQUARE)   ? 255 : 0;
        s_host_state[i].press_l1       = (btns & CELL_PAD_CTRL_L1)       ? 255 : 0;
        s_host_state[i].press_r1       = (btns & CELL_PAD_CTRL_R1)       ? 255 : 0;
    }
    return;
#endif
    SDL_GameControllerUpdate();

    for (int i = 0; i < PAD_MAX_HOST_PORTS; i++) {
        if (!s_sdl_controllers[i]) {
            /* Try to open newly connected controllers */
            if (SDL_IsGameController(i)) {
                s_sdl_controllers[i] = SDL_GameControllerOpen(i);
            }
        }

        SDL_GameController* gc = s_sdl_controllers[i];
        if (!gc || !SDL_GameControllerGetAttached(gc)) {
            s_host_state[i].connected = 0;
            if (gc) {
                SDL_GameControllerClose(gc);
                s_sdl_controllers[i] = NULL;
            }
            memset(&s_rumble[i], 0, sizeof s_rumble[i]);
            continue;
        }""",
)
replace(
    pad,
    """    /* Open any controllers already connected */
    int num = SDL_NumJoysticks();
    for (int i = 0; i < num && i < PAD_MAX_HOST_PORTS; i++) {""",
    """#if TARGET_OS_IPHONE
    return;
#endif
    /* Open any controllers already connected */
    int num = SDL_NumJoysticks();
    for (int i = 0; i < num && i < PAD_MAX_HOST_PORTS; i++) {""",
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
    """        PadMotionPulse* ios_mp = port_no < 4 ? &s_motion_pulse[port_no] : &dummy_pulse;
        if (up || down || left || right)
            pad_direction_motion(&data->button[CELL_PAD_BTN_OFFSET_SENSOR_X],
                up, down, left, right);
        else if (!ios_mp->active)
            pad_direction_motion(&data->button[CELL_PAD_BTN_OFFSET_SENSOR_X],
                0, 0, 0, 0);
#if TARGET_OS_IPHONE
        if (port_no == 0 && !s_motion_pulse[0].active &&
            !(data->button[CELL_PAD_BTN_OFFSET_DIGITAL1] & CELL_PAD_CTRL_R3)) {
            const int smode = atomic_load_explicit(&s_ios_sixaxis_mode, memory_order_relaxed);
            const int rx = (int)data->button[CELL_PAD_BTN_OFFSET_ANALOG_RIGHT_X] - 128;
            const int ry = (int)data->button[CELL_PAD_BTN_OFFSET_ANALOG_RIGHT_Y] - 128;
            const int rs_deflected = (rx < -16 || rx > 16 || ry < -16 || ry > 16);
            static float s_rs_throw_y = 0.0f;
            static u64 s_rs_last_ms = 0;
            const u64 now_ms = pad_now_ms();
            float dt = s_rs_last_ms ? (float)(now_ms - s_rs_last_ms) * 0.001f : 0.016f;
            s_rs_last_ms = now_ms;
            if (dt < 0.0f) dt = 0.0f;
            if (dt > 0.05f) dt = 0.05f;

            const float fx = rs_deflected ? ((float)rx / 127.0f) : 0.0f;
            const float fy = rs_deflected ? ((float)ry / 127.0f) : 0.0f;
            const float target_y = ((smode == 2) || (smode == 0 && rs_deflected)) ? fy : 0.0f;
            if (target_y < s_rs_throw_y) {
                s_rs_throw_y = target_y;
            } else {
                const float max_rise = 5.5f * dt;
                const float diff = target_y - s_rs_throw_y;
                s_rs_throw_y += (diff < max_rise) ? diff : max_rise;
            }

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
            if ((smode == 2) || (smode == 0 && (rs_deflected || s_rs_throw_y < -0.002f || s_rs_throw_y > 0.002f))) {
                sx += (int)(fx * 113.0f);
                sy += (int)(s_rs_throw_y * 340.0f);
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
replace(
    pad,
    """    if (elapsed < 100) sensors[2] = 1023;
    else if (elapsed < 200) sensors[2] = 0;
    else pulse->active = 0;""",
    """    if (elapsed < 100) { sensors[1] = 59; sensors[2] = 1023; }
    else if (elapsed < 150) { sensors[1] = 229; sensors[2] = 0; }
    else if (elapsed < 200) { sensors[1] = 314; sensors[2] = 0; }
    else pulse->active = 0;""",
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
    """    u32 s_func, s_func_mask, s_write_mask, s_fail, s_zfail, s_zpass;
    u32 bs_func, bs_fail, bs_zfail, bs_zpass;
} rsx_be_render_state;""",
    """    u32 s_func, s_func_mask, s_write_mask, s_fail, s_zfail, s_zpass;
    u32 bs_func, bs_fail, bs_zfail, bs_zpass;
    u32 poly_offset_enable, poly_offset_scale, poly_offset_bias;
} rsx_be_render_state;""",
)
replace(
    engine_h,
    """typedef struct rsx_be_sampler_desc {
    u8  min_linear, mag_linear, mip_linear, mip_present;
    u8  wrap_s, wrap_t, wrap_r;
    float min_lod, max_lod;
} rsx_be_sampler_desc;""",
    """typedef struct rsx_be_sampler_desc {
    u8  min_linear, mag_linear, mip_linear, mip_present;
    u8  wrap_s, wrap_t, wrap_r, border_color;
    float min_lod, max_lod;
} rsx_be_sampler_desc;""",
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
void rsx_draw_engine_bump_prompt_gen(void);
u32  rsx_draw_engine_vp_cb_serial(void);""",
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
    u32 snap_w, snap_h;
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
    """    u32 want_w = rt_w > g.width ? rt_w : g.width;
    u32 want_h = rt_h > g.height ? rt_h : g.height;""",
    """    u32 want_w = rt_w ? rt_w : g.width;
    u32 want_h = rt_h ? rt_h : g.height;""",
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
    if (z->snapshot) g.be->texture_release(g.be->user, z->snapshot);
    z->location = location; z->offset = offset;
    z->w = want_w; z->h = want_h; z->host_w = host_w; z->host_h = host_h;
    z->snap_w = 0; z->snap_h = 0;""",
)
replace(
    engine,
    """static u32 eng_zdepth_snapshot(u32 slot)
{
    eng_zdepth* z = &g.zdepths[slot];
    if (!z->handle || !z->had_write) return 0;
    if (z->snapshot_valid && z->snapshot) return z->snapshot;
    if (!g.be->depth_snapshot) return 0;
    const u32 tex = g.be->depth_snapshot(g.be->user, z->handle, z->w, z->h);
    if (!tex) return 0;
    z->snapshot = tex;
    z->snapshot_valid = 1;
    return tex;
}""",
    """static u32 eng_zdepth_snapshot(u32 slot, u32 req_w, u32 req_h)
{
    eng_zdepth* z = &g.zdepths[slot];
    if (!z->handle || !z->had_write) return 0;
    const u32 sw = (req_w && req_w < z->w) ? req_w : z->w;
    const u32 sh = (req_h && req_h < z->h) ? req_h : z->h;
    u32 host_sw = (z->host_w && z->w) ? (u32)((u64)sw * z->host_w / z->w) : sw;
    u32 host_sh = (z->host_h && z->h) ? (u32)((u64)sh * z->host_h / z->h) : sh;
    if (!host_sw) host_sw = 1u;
    if (!host_sh) host_sh = 1u;
    if (z->host_w && host_sw > z->host_w) host_sw = z->host_w;
    if (z->host_h && host_sh > z->host_h) host_sh = z->host_h;
    if (z->snapshot_valid && z->snapshot &&
        z->snap_w == host_sw && z->snap_h == host_sh)
        return z->snapshot;
    if (!g.be->depth_snapshot) return 0;
    const u32 tex = g.be->depth_snapshot(g.be->user, z->handle, host_sw, host_sh);
    if (!tex) return 0;
    if (z->snapshot) g.be->texture_release(g.be->user, z->snapshot);
    z->snapshot = tex;
    z->snap_w = host_sw;
    z->snap_h = host_sh;
    z->snapshot_valid = 1;
    return tex;
}""",
)
replace(
    engine,
    """    for (u32 i = 0; i < g.n_zdepths; i++)
        if (g.zdepths[i].handle) g.be->depth_target_release(g.be->user, g.zdepths[i].handle);""",
    """    for (u32 i = 0; i < g.n_zdepths; i++) {
        if (g.zdepths[i].snapshot) g.be->texture_release(g.be->user, g.zdepths[i].snapshot);
        if (g.zdepths[i].handle) g.be->depth_target_release(g.be->user, g.zdepths[i].handle);
    }""",
)
replace(
    engine,
    """    rs->bs_zpass     = rsx_dsp_reg(rsx, M_BACK_STENCIL_OP_ZPASS);
    rs->depth_bounds_test = rsx_dsp_reg(rsx, M_DEPTH_BOUNDS_ENABLE) & 1;
}""",
    """    rs->bs_zpass     = rsx_dsp_reg(rsx, M_BACK_STENCIL_OP_ZPASS);
    rs->depth_bounds_test = rsx_dsp_reg(rsx, M_DEPTH_BOUNDS_ENABLE) & 1;
    rs->poly_offset_enable = rsx_dsp_reg(rsx, 0x1838u) & 1u;
    rs->poly_offset_scale  = rs->poly_offset_enable ? rsx_dsp_reg(rsx, 0x0A60u) : 0u;
    rs->poly_offset_bias   = rs->poly_offset_enable ? rsx_dsp_reg(rsx, 0x0A64u) : 0u;
}""",
)
replace(
    engine,
    """static u32 sink_bind_textures(""",
    """u32 rsx_draw_engine_vp_cb_serial(void)
{
    return g.vp_cb_serial;
}

static u8 eng_border_color_code(u32 bc)
{
    if (((bc >> 16) & 255u) >= 128u || ((bc >> 8) & 255u) >= 128u || (bc & 255u) >= 128u)
        return 2u;
    if ((bc >> 24) >= 128u)
        return 1u;
    return 0u;
}

static void eng_log_shadow_border(u32 unit, const rsx_dsp_texture* t, u8 bc)
{
    static int logs;
    if (PS3_LOG_FIRST(logs, 4))
        fprintf(stderr, "[RSX shadow] unit=%u wrap=(%u,%u) border=0x%08X -> bc=%u\\n",
                unit, t->wrap & 0xFu, (t->wrap >> 8) & 0xFu, t->border_color, (u32)bc);
}

static u32 sink_bind_textures(""",
)
replace(
    engine,
    "        eng_decode_sampler(t.filter, t.wrap, t.control0, &samplers[u]);",
    """        eng_decode_sampler(t.filter, t.wrap, t.control0, &samplers[u]);
        samplers[u].border_color = eng_border_color_code(t.border_color);""",
)
replace(
    engine,
    "        eng_decode_sampler(vt.filter, vt.wrap, vt.control0, &samplers[u]);",
    """        eng_decode_sampler(vt.filter, vt.wrap, vt.control0, &samplers[u]);
        samplers[u].border_color = eng_border_color_code(vt.border_color);""",
)
replace(
    engine,
    """    ENG_HASH_FIELD(bs_zpass);
    ENG_HASH_FIELD(depth_bounds_test);
#undef ENG_HASH_FIELD""",
    """    ENG_HASH_FIELD(bs_zpass);
    ENG_HASH_FIELD(depth_bounds_test);
    ENG_HASH_FIELD(poly_offset_enable);
    ENG_HASH_FIELD(poly_offset_scale);
    ENG_HASH_FIELD(poly_offset_bias);
#undef ENG_HASH_FIELD""",
)
replace(
    engine,
    """            if (base_fmt == RSX_TEX_FMT_DEPTH24_D8 && current_zslot != (u32)zsrc) {
                const u32 snap = eng_zdepth_snapshot((u32)zsrc);
                if (snap) { textures[u] = snap; continue; }
            }""",
    """            if (base_fmt == RSX_TEX_FMT_DEPTH24_D8 && current_zslot != (u32)zsrc) {
                const u32 snap = eng_zdepth_snapshot((u32)zsrc, t.width, t.height);
                if (snap) {
                    samplers[u].min_linear = 0;
                    samplers[u].mag_linear = 0;
                    samplers[u].mip_linear = 0;
                    samplers[u].mip_present = 0;
                    eng_log_shadow_border(u, &t, samplers[u].border_color);
                    textures[u] = snap;
                    continue;
                }
            }""",
)
replace(
    engine,
    """        if (base_fmt == RSX_TEX_FMT_DEPTH24_D8) {
            for (u32 i = 0; i < g.n_zdepths; i++)
                if (g.zdepths[i].location == t.location &&
                    g.zdepths[i].offset == t.offset && current_zslot != i) {
                    const u32 snap = eng_zdepth_snapshot(i);
                    if (snap) textures[u] = snap;
                    break;
                }
            if (textures[u]) continue;
        }""",
    """        if (base_fmt == RSX_TEX_FMT_DEPTH24_D8) {
            for (u32 i = 0; i < g.n_zdepths; i++)
                if (g.zdepths[i].location == t.location &&
                    g.zdepths[i].offset == t.offset && current_zslot != i) {
                    const u32 snap = eng_zdepth_snapshot(i, t.width, t.height);
                    if (snap) {
                        samplers[u].min_linear = 0;
                        samplers[u].mag_linear = 0;
                        samplers[u].mip_linear = 0;
                        samplers[u].mip_present = 0;
                        eng_log_shadow_border(u, &t, samplers[u].border_color);
                        textures[u] = snap;
                    }
                    break;
                }
            if (textures[u]) continue;
        }""",
)
replace(
    engine,
    """    memcpy(g.vp_cb, g.rsx.constants, RSX_DSP_NUM_CONSTANTS * 16u);
    memcpy(g.vp_cb + RSX_DSP_NUM_CONSTANTS * 16u, xf, sizeof xf);""",
    """    { int cb_dirty = 0;
      if (!g.vp_cb_valid || g.vp_cb_gen != g.rsx.constants_gen) {
          memcpy(g.vp_cb, g.rsx.constants, RSX_DSP_NUM_CONSTANTS * 16u);
          g.vp_cb_gen = g.rsx.constants_gen;
          g.vp_cb_valid = 1;
          cb_dirty = 1;
      }
      if (!g.vp_cb_xf_valid || memcmp(g.vp_cb_xf, xf, sizeof xf) != 0) {
          memcpy(g.vp_cb_xf, xf, sizeof xf);
          memcpy(g.vp_cb + RSX_DSP_NUM_CONSTANTS * 16u, xf, sizeof xf);
          g.vp_cb_xf_valid = 1;
          cb_dirty = 1;
      }
      if (cb_dirty || !g.vp_cb_serial) g.vp_cb_serial++; }""",
)
replace(
    engine,
    """#define ENG_TEXHASH_FULL_EVERY  8u          /* a power of two */
#define ENG_TEXHASH_SMALL       16384u      /* at or below: full every frame */""",
    """#define ENG_TEXHASH_FULL_EVERY  256u        /* a power of two */
#define ENG_TEXHASH_SMALL       4096u       /* at or below: full every frame */""",
)
replace(
    engine,
    """    rsx_dsp_get_surface(&g.rsx, &sf);
    rsx_dsp_get_viewport(&g.rsx, &vp);
    const u32 zslot = eng_zdepth_get(sf.zeta_location, sf.zeta_offset,
                                     sf.clip_w, sf.clip_h);""",
    """    rsx_dsp_get_surface(&g.rsx, &sf);
    rsx_dsp_get_viewport(&g.rsx, &vp);
    const u32 zw = sf.clip_w > g.surfaces[target].w ? sf.clip_w : g.surfaces[target].w;
    const u32 zh = sf.clip_h > g.surfaces[target].h ? sf.clip_h : g.surfaces[target].h;
    const u32 zslot = eng_zdepth_get(sf.zeta_location, sf.zeta_offset, zw, zh);""",
)
replace(
    engine,
    """static int dc_push_ref(u32 vertex_id, u32 base_index)
{
    if (dc.n_refs >= dc.cap_refs) {
        const u32 next = dc.cap_refs ? dc.cap_refs * 2u : 4096u;
        rsx_vertex_ref* r = (rsx_vertex_ref*)realloc(dc.refs,
                                                     (size_t)next * sizeof(*r));
        if (!r) return 0;
        dc.refs = r;
        dc.cap_refs = next;
    }
    dc.refs[dc.n_refs].vertex_id = vertex_id;
    dc.refs[dc.n_refs].base_index = base_index;
    dc.n_refs++;
    return 1;
}""",
    """static int dc_reserve_refs(u32 need)
{
    if (need <= dc.cap_refs) return 1;
    u32 next = dc.cap_refs ? dc.cap_refs * 2u : 4096u;
    while (next < need) {
        if (next > UINT32_MAX / 2u) { next = need; break; }
        next *= 2u;
    }
    rsx_vertex_ref* r = (rsx_vertex_ref*)realloc(dc.refs, (size_t)next * sizeof(*r));
    if (!r) return 0;
    dc.refs = r;
    dc.cap_refs = next;
    return 1;
}

static int dc_push_ref(u32 vertex_id, u32 base_index)
{
    if (!dc_reserve_refs(dc.n_refs + 1u)) return 0;
    dc.refs[dc.n_refs].vertex_id = vertex_id;
    dc.refs[dc.n_refs].base_index = base_index;
    dc.n_refs++;
    return 1;
}""",
)
replace(
    engine,
    """            for (u32 i = 0; i < count && dc.fetch_ok; i++) {
                const u8* p = run ? run + (size_t)i * esz
                    : eng_guest_ptr(NULL, ia_loc, ia.offset + (first + i) * esz, esz);
                if (!p) { dc.fetch_ok = 0; break; }
                const u32 index = ia.is_u32
                    ? (((u32)p[0] << 24) | ((u32)p[1] << 16) | ((u32)p[2] << 8) | p[3])
                    : (u32)((p[0] << 8) | p[1]);
                if (restart_en && index == restart_val) {
                    if (!rsx_restart_cut_push(&dc.cuts, &dc.n_cuts, &dc.cap_cuts,
                                              dc.n_refs))
                        dc.fetch_ok = 0;
                    continue;
                }
                if (!dc_push_ref(index, base_index)) dc.fetch_ok = 0;
            }""",
    """            if (run && !restart_en) {
                if (!dc_reserve_refs(dc.n_refs + count)) {
                    dc.fetch_ok = 0;
                } else {
                    rsx_vertex_ref* dst_refs = dc.refs + dc.n_refs;
                    if (ia.is_u32) {
                        for (u32 i = 0; i < count; i++) {
                            u32 raw;
                            memcpy(&raw, run + (size_t)i * 4u, 4u);
                            dst_refs[i].vertex_id = __builtin_bswap32(raw);
                            dst_refs[i].base_index = base_index;
                        }
                    } else {
                        for (u32 i = 0; i < count; i++) {
                            u16 raw;
                            memcpy(&raw, run + (size_t)i * 2u, 2u);
                            dst_refs[i].vertex_id = __builtin_bswap16(raw);
                            dst_refs[i].base_index = base_index;
                        }
                    }
                    dc.n_refs += count;
                }
            } else {
                for (u32 i = 0; i < count && dc.fetch_ok; i++) {
                    const u8* p = run ? run + (size_t)i * esz
                        : eng_guest_ptr(NULL, ia_loc, ia.offset + (first + i) * esz, esz);
                    if (!p) { dc.fetch_ok = 0; break; }
                    const u32 index = ia.is_u32
                        ? (((u32)p[0] << 24) | ((u32)p[1] << 16) | ((u32)p[2] << 8) | p[3])
                        : (u32)((p[0] << 8) | p[1]);
                    if (restart_en && index == restart_val) {
                        if (!rsx_restart_cut_push(&dc.cuts, &dc.n_cuts, &dc.cap_cuts,
                                                  dc.n_refs))
                            dc.fetch_ok = 0;
                        continue;
                    }
                    if (!dc_push_ref(index, base_index)) dc.fetch_ok = 0;
                }
            }""",
)
replace(
    engine,
    """    for (u32 i = 0; i < dc.n_refs; i++) {
        u8* dst = layout->stride ? dc.verts + (u64)i * layout->stride : NULL;
        if (!rsx_vertex_fetch_one(&dc.fetch_plan, &dc.refs[i], dst)) {
            dc.fetch_ok = 0;
            return;
        }
    }""",
    """    if (dc.n_refs && !rsx_vertex_fetch_batch(&dc.fetch_plan, dc.refs, dc.n_refs, dc.verts)) {
        dc.fetch_ok = 0;
        return;
    }""",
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
static id<MTLBuffer>              s_eng_readback_buf;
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
    """static id<MTLBuffer> eng_readback_staging(size_t bytes)
{
    if (!s_dev || !bytes) return nil;
    if (!s_eng_readback_buf || [s_eng_readback_buf length] < bytes)
        s_eng_readback_buf = [s_dev newBufferWithLength:bytes
                                                options:MTLResourceStorageModeShared];
    return s_eng_readback_buf;
}

#if TARGET_OS_IPHONE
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
        size_t bpp = 0u;
        if (fmt == MTLPixelFormatRGBA8Unorm || fmt == MTLPixelFormatBGRA8Unorm) bpp = 4u;
        else if (fmt == MTLPixelFormatRGBA16Float) bpp = 8u;
        else if (fmt == MTLPixelFormatRGBA32Float) bpp = 16u;
        else if (fmt == MTLPixelFormatRG8Unorm) bpp = 2u;
        else if (fmt == MTLPixelFormatR8Unorm) bpp = 1u;
        if (!bpp) return;
        const size_t row_bytes = (size_t)w * bpp;
        if (row_bytes > out_pitch) return;
        const size_t copy_pitch = (row_bytes + 255u) & ~(size_t)255u;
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
        id<MTLBuffer> staging = eng_readback_staging(copy_pitch * h);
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
            const unsigned stage_bytes = s_eng_stage_used;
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
                    static double gpu_ms, stage_mb;
                    static unsigned samples;
                    gpu_ms += 1000.0 * (_unused.GPUEndTime - _unused.GPUStartTime);
                    stage_mb += stage_bytes / 1048576.0;
                    if (++samples == 150) {
                        fprintf(stderr, "[POWER] present_gpu_ms=%.2f stage_mib=%.2f\\n",
                                gpu_ms / samples, stage_mb / samples);
                        samples = 0;
                        gpu_ms = stage_mb = 0;
                    }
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
replace(
    engine,
    """    eng_pipeline pipelines[ENG_MAX_PIPELINES];
    u32 n_pipelines;
    eng_display_buffer display_buffers[8];""",
    """    eng_pipeline pipelines[ENG_MAX_PIPELINES];
    u32 n_pipelines;
    u16 pipe_ht[16384];
    u16 tex_ht[4096];
    eng_display_buffer display_buffers[8];
    u32 vp_cb_gen;
    float vp_cb_xf[8];
    u8 vp_cb_xf_valid;
    u8 vp_cb_valid;
    u32 vp_cb_serial;""",
)
replace(
    engine,
    """static u32 eng_texture_slot(u32 location, u32 offset, u32 fmt, u32 w, u32 h,
                            u32 levels, u32 pitch, int cube, u32 remap, u32 depth)
{
    if (!w || !h || w > ENG_MAX_TEX_DIM || h > ENG_MAX_TEX_DIM) return 0;
    if (!depth) depth = 1;
    const u32 span = depth > 1 ? eng_texture_span_3d(fmt, w, h, depth, levels, pitch)
                               : eng_texture_span(fmt, w, h, levels, pitch, cube);
    if (!span) return 0;

    for (u32 i = 0; i < g.n_textures; i++) {
        eng_texture* e = &g.textures[i];
        if (e->location != location || e->offset != offset ||
            e->format != fmt || e->width != w || e->height != h ||
            e->pitch != pitch || e->remap != remap ||
            e->cubemap != (u32)(cube != 0) || e->depth != depth)
            continue;""",
    """static u32 eng_tex_hash_pos(u32 location, u32 offset)
{
    u64 x = ((u64)location * 0x9E3779B97F4A7C15ULL) ^ (u64)offset;
    x ^= x >> 33;
    x *= 0xff51afd7ed558ccdULL;
    return (u32)(x >> 52);
}

static void eng_tex_ht_rebuild(void)
{
    memset(g.tex_ht, 0, sizeof g.tex_ht);
    for (u32 i = 0; i < g.n_textures; i++) {
        u32 pos = eng_tex_hash_pos(g.textures[i].location, g.textures[i].offset);
        while (g.tex_ht[pos]) pos = (pos + 1u) & 4095u;
        g.tex_ht[pos] = (u16)(i + 1u);
    }
}

static u32 eng_texture_slot(u32 location, u32 offset, u32 fmt, u32 w, u32 h,
                            u32 levels, u32 pitch, int cube, u32 remap, u32 depth)
{
    if (!w || !h || w > ENG_MAX_TEX_DIM || h > ENG_MAX_TEX_DIM) return 0;
    if (!depth) depth = 1;
    const u32 span = depth > 1 ? eng_texture_span_3d(fmt, w, h, depth, levels, pitch)
                               : eng_texture_span(fmt, w, h, levels, pitch, cube);
    if (!span) return 0;

    u32 ht_slot = eng_tex_hash_pos(location, offset);
    for (;;) {
        const u16 idx1 = g.tex_ht[ht_slot];
        if (!idx1) break;
        eng_texture* e = &g.textures[idx1 - 1u];
        if (e->location != location || e->offset != offset ||
            e->format != fmt || e->width != w || e->height != h ||
            e->pitch != pitch || e->remap != remap ||
            e->cubemap != (u32)(cube != 0) || e->depth != depth) {
            ht_slot = (ht_slot + 1u) & 4095u;
            continue;
        }""",
)
replace(
    engine,
    """    if (e.handle && evicted) g.be->texture_release(g.be->user, evicted);
    if (e.handle || !evicted) g.textures[index] = e;
    return e.handle;""",
    """    if (e.handle && evicted) g.be->texture_release(g.be->user, evicted);
    if (e.handle || !evicted) {
        g.textures[index] = e;
        if (evicted) eng_tex_ht_rebuild();
        else g.tex_ht[ht_slot] = (u16)(index + 1u);
    }
    return e.handle;""",
)
replace(
    engine,
    """/* Units addressed in texels (RSX_TEX_FMT_UNNORM), with each one's size in
 * dim. No host sampling mode is unnormalised for these, so the fragment
 * program divides the coordinates instead, and the divisor makes the sizes
 * pipeline identity (rsx_live_draw.c keys them the same way). */
static u32 eng_unnorm_units(u32 dim[RSX_DSP_NUM_TEXTURES][2])
{
    u32 mask = 0;
    for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; u++) {
        rsx_dsp_texture t;
        rsx_dsp_get_texture(&g.rsx, u, &t);
        dim[u][0] = dim[u][1] = 0;
        if (!t.enabled || !(t.format & RSX_TEX_FMT_UNNORM) || !t.width || !t.height)
            continue;
        mask |= 1u << u;
        dim[u][0] = t.width;
        dim[u][1] = t.height;
    }
    return mask;
}

/* Units bound to a 3D texture (SET_TEXTURE_FORMAT dimension 3 with a
 * depth), declared Texture3D and sampled with three coordinates. Only when
 * the backend can create one: otherwise the first slice stays a 2D texture
 * and the program samples it in 2D, as before. */
static u32 eng_volume_mask(void)
{
    if (!g.be->texture_create_3d || !g.be->texture_upload_3d) return 0;
    u32 mask = 0;
    for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; u++) {
        rsx_dsp_texture t;
        rsx_dsp_get_texture(&g.rsx, u, &t);
        if (t.enabled && !t.cubemap && t.dimension == 3 && t.depth > 1 && t.width && t.height)
            mask |= 1u << u;
    }
    return mask;
}

static u32 eng_cube_mask(void)
{
    u32 mask = 0;
    for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; u++) {
        rsx_dsp_texture t;
        rsx_dsp_get_texture(&g.rsx, u, &t);
        /* A cube face is square by construction, so a non-square image
         * cannot be one; the fragment program is compiled against this mask
         * and a texturecube slot filled with a 2D texture is a validation
         * failure, not a wrong pixel. */
        if (t.enabled && t.cubemap && t.width && t.width == t.height)
            mask |= 1u << u;
    }
    return mask;
}""",
    """typedef struct {
    u64 hash;
    u32 bytes;
    u32 first;
    u32 last;
    u32 input_mask;
    u8  raw[8192];
} EngVpCacheSlot;
static EngVpCacheSlot s_vp_cache[32];
static u32 s_vp_cache_next;
static u32 s_vp_cache_last;

static void eng_vp_cache_lookup(const u8* vp_uc, u32 vp_instrs,
                                u64* out_hash, u32* out_input_mask)
{
    const u32 vp_bytes = vp_instrs * 16u;
    if (vp_bytes > 0 && vp_bytes <= sizeof s_vp_cache[0].raw) {
        u32 first = 0, last = 0;
        memcpy(&first, vp_uc, sizeof first);
        memcpy(&last, vp_uc + vp_bytes - sizeof last, sizeof last);
        const u32 mru = s_vp_cache_last & 31u;
        if (s_vp_cache[mru].bytes == vp_bytes &&
            s_vp_cache[mru].first == first &&
            s_vp_cache[mru].last == last &&
            memcmp(s_vp_cache[mru].raw, vp_uc, vp_bytes) == 0) {
            if (out_hash) *out_hash = s_vp_cache[mru].hash;
            if (out_input_mask) *out_input_mask = s_vp_cache[mru].input_mask;
            return;
        }
        for (u32 vi = 0; vi < 32u; vi++) {
            if (vi == mru) continue;
            if (s_vp_cache[vi].bytes == vp_bytes &&
                s_vp_cache[vi].first == first &&
                s_vp_cache[vi].last == last &&
                memcmp(s_vp_cache[vi].raw, vp_uc, vp_bytes) == 0) {
                s_vp_cache_last = vi;
                if (out_hash) *out_hash = s_vp_cache[vi].hash;
                if (out_input_mask) *out_input_mask = s_vp_cache[vi].input_mask;
                return;
            }
        }
        const u64 h = eng_fnv1a(vp_uc, vp_bytes, 1469598103934665603ull);
        rsx_vp_input_analysis analysis = { 0xFFFFu, 0 };
        u32 mask = 0xFFFFu;
        if (rsx_vp_analyze_inputs(vp_uc, vp_bytes, &analysis) == (int)vp_instrs &&
            analysis.exact && analysis.input_mask)
            mask = analysis.input_mask;
        const u32 idx = s_vp_cache_next & 31u;
        s_vp_cache_next++;
        EngVpCacheSlot* slot = &s_vp_cache[idx];
        memcpy(slot->raw, vp_uc, vp_bytes);
        slot->bytes = vp_bytes;
        slot->first = first;
        slot->last = last;
        slot->hash = h;
        slot->input_mask = mask;
        s_vp_cache_last = idx;
        if (out_hash) *out_hash = h;
        if (out_input_mask) *out_input_mask = mask;
        return;
    }
    if (out_hash) *out_hash = eng_fnv1a(vp_uc, vp_bytes, 1469598103934665603ull);
    if (out_input_mask) {
        rsx_vp_input_analysis analysis = { 0xFFFFu, 0 };
        u32 mask = 0xFFFFu;
        if (rsx_vp_analyze_inputs(vp_uc, vp_bytes, &analysis) == (int)vp_instrs &&
            analysis.exact && analysis.input_mask)
            mask = analysis.input_mask;
        *out_input_mask = mask;
    }
}""",
)
replace(
    engine,
    """static void eng_vertex_layout(rsx_vertex_layout_plan* layout)
{
    u32 mask = 0xFFFFu;
    const u8* uc = NULL;
    u32 instrs = 0;
    if (eng_guest_programs(&uc, &instrs, NULL, NULL)) {
        rsx_vp_input_analysis analysis = { 0xFFFFu, 0 };
        if (rsx_vp_analyze_inputs(uc, instrs * 16u, &analysis) == (int)instrs &&
            analysis.exact && analysis.input_mask)
            mask = analysis.input_mask;
    }
    rsx_vertex_layout_plan_init(layout, mask);
}""",
    """static void eng_vertex_layout(rsx_vertex_layout_plan* layout)
{
    u32 mask = 0xFFFFu;
    const u8* uc = NULL;
    u32 instrs = 0;
    if (eng_guest_programs(&uc, &instrs, NULL, NULL))
        eng_vp_cache_lookup(uc, instrs, NULL, &mask);
    rsx_vertex_layout_plan_init(layout, mask);
}""",
)
replace(
    engine,
    """static u32 eng_pipeline_get(const rsx_vertex_layout_plan* layout,
                            const rsx_be_render_state* rs,
                            rsx_be_format rt_fmt, u32 rt_count, int* out_fixed,
                            u32* out_tex_used, u64* out_fp_hash)
{
    *out_fixed = 1;
    *out_tex_used = 0;
    *out_fp_hash = 0;
    const u8* vp_uc = NULL;
    const u8* fp_uc = NULL;
    u32 vp_instrs = 0, fp_size = 0;
    /* No resident program pair means the built-in one; see kEngFixedVS. */
    const int fixed = !eng_guest_programs(&vp_uc, &vp_instrs, &fp_uc, &fp_size);

    const u32 fp_ctrl  = rsx_dsp_shader_control(&g.rsx);
    const u32 srgb_output = !fixed && rsx_fp_srgb_output_enabled(
        rsx_dsp_reg(&g.rsx, 0x1FECu), fp_ctrl,
        rsx_dsp_reg(&g.rsx, 0x0208u) & 0x1Fu);
    const u32 cube_mask = eng_cube_mask();
    const u32 vol_mask = eng_volume_mask();
    const u32 vtex_mask = eng_vtex_mask();
    rsx_fp_shadow_desc shadow[RSX_DSP_NUM_TEXTURES] = {{0}};
    u32 shadow_mask = 0;
    const u32 sampled_units = fixed ? 0 : rsx_fp_texture_units(fp_uc, fp_size);
    for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; u++) {
        if (!(sampled_units & (1u << u))) continue;
        rsx_dsp_texture t;
        rsx_dsp_get_texture(&g.rsx, u, &t);
        rsx_fp_shadow_desc_from_texture(&shadow[u], t.format, t.dimension,
            t.cubemap, t.mipmaps, t.filter, t.wrap, t.control0);
        if (shadow[u].enabled) shadow_mask |= 1u << u;
    }
    u8 gamma_masks[RSX_DSP_NUM_TEXTURES] = {0};
    if (!fixed) for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; ++u) {
        rsx_dsp_texture t; rsx_dsp_get_texture(&g.rsx, u, &t);
        if (t.enabled) gamma_masks[u] = rsx_texture_gamma_mask(t.format, t.remap, t.filter, t.wrap);
    }
    const u32 gamma_units = fixed ? 0 : rsx_fp_texture_gamma_units(fp_uc, fp_size, gamma_masks);
    for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; ++u)
        if (!(gamma_units & (1u << u))) gamma_masks[u] = 0;
    /* Texture sign expansion: SET_TEXTURE_ADDRESS's UNSIGNED_REMAP_BIASED
     * asks that every fetch come back re-centred to -1..1. Same rule as
     * gamma: only units the program samples count. */
    u8 expand_masks[RSX_DSP_NUM_TEXTURES] = {0};
    if (!fixed) for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; ++u) {
        rsx_dsp_texture t; rsx_dsp_get_texture(&g.rsx, u, &t);
        if (t.enabled) expand_masks[u] = rsx_texture_expand_mask(t.format, t.remap, t.filter, t.wrap);
    }
    const u32 expand_units = fixed ? 0 : rsx_fp_texture_expand_units(fp_uc, fp_size, expand_masks);
    for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; ++u)
        if (!(expand_units & (1u << u))) expand_masks[u] = 0;

    u32 unnorm_dim[RSX_DSP_NUM_TEXTURES][2];
    /* Shadow helpers normalize against the bound resource themselves. Only
     * sampled ordinary UN units need baked dimensions or cache identity. */
    const u32 unnorm_mask = eng_unnorm_units(unnorm_dim) &
        (fixed ? 0xFFFFu : sampled_units) & ~shadow_mask;
    for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; u++)
        if (!(unnorm_mask & (1u << u)))
            unnorm_dim[u][0] = unnorm_dim[u][1] = 0;

    memset(&g.fp_constants, 0, sizeof g.fp_constants);
    if (!fixed && rsx_fp_collect_constants(fp_uc, fp_size, &g.fp_constants) < 0)
        return 0;

    /* Identity: the vertex program's own bytes, the fragment program's
     * STRUCTURE (its inline constants are hoisted into the buffered block, so
     * a constant change must not be a new pipeline), the export-width bit of
     * SHADER_CONTROL, the cube and vertex-texture masks, the input layout,
     * and the structural render state. */
    u64 key = 1469598103934665603ull;
    if (fixed) {
        static const u32 fixed_tag = 0x4E464958u;   /* "XIFN" */
        key = eng_fnv1a(&fixed_tag, sizeof fixed_tag, key);
    } else {
        key = eng_fnv1a(vp_uc, vp_instrs * 16u, key);
        key = rsx_fp_structural_hash(fp_uc, fp_size, key);
        if (!key) return 0;
        const u32 fp_ctrl_key = fp_ctrl & 0x4Eu; /* colour width and fragment depth export */
        key = eng_fnv1a(&fp_ctrl_key, sizeof fp_ctrl_key, key);
        if (srgb_output) key = eng_fnv1a(&srgb_output, sizeof srgb_output, key);
        if (gamma_units) key = eng_fnv1a(gamma_masks, sizeof gamma_masks, key);
        if (expand_units) key = eng_fnv1a(expand_masks, sizeof expand_masks, key);
        key = eng_fnv1a(&cube_mask, sizeof cube_mask, key);
        if (vol_mask) key = eng_fnv1a(&vol_mask, sizeof vol_mask, key);
        if (shadow_mask) {
            key = eng_fnv1a(&shadow_mask, sizeof shadow_mask, key);
            key = eng_fnv1a(shadow, sizeof shadow, key);
        }
        key = eng_fnv1a(&vtex_mask, sizeof vtex_mask, key);
        key = eng_fnv1a(&unnorm_mask, sizeof unnorm_mask, key);
        if (unnorm_mask) key = eng_fnv1a(unnorm_dim, sizeof unnorm_dim, key);
    }
    key = eng_fnv1a(&layout->mask, sizeof layout->mask, key);
    key = eng_fnv1a(&layout->stride, sizeof layout->stride, key);
    key = eng_fnv1a(&rt_fmt, sizeof rt_fmt, key);
    /* How many colour attachments the pass will have is pipeline identity:
     * a host API matches the two against each other. */
    key = eng_fnv1a(&rt_count, sizeof rt_count, key);
    key = rsx_draw_engine_hash_render_state(rs, key);

    for (u32 i = 0; i < g.n_pipelines; i++)
        if (g.pipelines[i].key == key) {
            *out_fixed = g.pipelines[i].fixed;
            *out_tex_used = g.pipelines[i].tex_used;
            *out_fp_hash = g.pipelines[i].fp_hash;
            return g.pipelines[i].handle;
        }
    if (g.n_pipelines >= ENG_MAX_PIPELINES) return 0;""",
    """typedef struct {
    const u8* fp_ptr;
    u32 fp_size;
    u32 sampled_units;
    u32 gamma_capable;
    u32 expand_capable;
    u64 struct_hash;
    int collect_rc;
    rsx_fp_constant_block constants;
    u8 raw[4096];
} EngFpMetaSlot;

static EngFpMetaSlot s_fp_meta_cache[256];

static u32 eng_pipeline_get(const rsx_vertex_layout_plan* layout,
                            const rsx_be_render_state* rs,
                            rsx_be_format rt_fmt, u32 rt_count, int* out_fixed,
                            u32* out_tex_used, u64* out_fp_hash)
{
    *out_fixed = 1;
    *out_tex_used = 0;
    *out_fp_hash = 0;
    /* No resident program pair means the built-in one; see kEngFixedVS. */
    (void)vp_uc; (void)vp_instrs; (void)fp_uc; (void)fp_size;

    const u32 fp_ctrl  = rsx_dsp_shader_control(&g.rsx);
    const u32 srgb_output = !fixed && rsx_fp_srgb_output_enabled(
        rsx_dsp_reg(&g.rsx, 0x1FECu), fp_ctrl,
        rsx_dsp_reg(&g.rsx, 0x0208u) & 0x1Fu);
    const u32 vtex_mask = eng_vtex_mask();
    u32 sampled_units = 0, gamma_capable = 0, expand_capable = 0;
    u64 fp_struct_hash = 0;
    memset(&g.fp_constants, 0, sizeof g.fp_constants);
    if (!fixed) {
        static const u8 kAllUnits[RSX_DSP_NUM_TEXTURES] = {
            1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1
        };
        if (fp_size <= sizeof(s_fp_meta_cache[0].raw)) {
            const u32 mslot = ((u32)((uintptr_t)fp_uc >> 4) ^ fp_size) & 255u;
            EngFpMetaSlot* mc = &s_fp_meta_cache[mslot];
            if (mc->fp_ptr == fp_uc && mc->fp_size == fp_size &&
                memcmp(mc->raw, fp_uc, fp_size) == 0) {
                if (mc->collect_rc < 0 || !mc->struct_hash) return 0;
                sampled_units = mc->sampled_units;
                gamma_capable = mc->gamma_capable;
                expand_capable = mc->expand_capable;
                fp_struct_hash = mc->struct_hash;
                g.fp_constants = mc->constants;
            } else {
                sampled_units = rsx_fp_texture_units(fp_uc, fp_size);
                gamma_capable = rsx_fp_texture_gamma_units(fp_uc, fp_size, kAllUnits);
                expand_capable = rsx_fp_texture_expand_units(fp_uc, fp_size, kAllUnits);
                fp_struct_hash = rsx_fp_structural_hash(fp_uc, fp_size, 1469598103934665603ull);
                const int rc = rsx_fp_collect_constants(fp_uc, fp_size, &g.fp_constants);
                mc->fp_ptr = fp_uc;
                mc->fp_size = fp_size;
                mc->sampled_units = sampled_units;
                mc->gamma_capable = gamma_capable;
                mc->expand_capable = expand_capable;
                mc->struct_hash = fp_struct_hash;
                mc->collect_rc = rc;
                mc->constants = g.fp_constants;
                memcpy(mc->raw, fp_uc, fp_size);
                if (rc < 0 || !fp_struct_hash) return 0;
            }
        } else {
            sampled_units = rsx_fp_texture_units(fp_uc, fp_size);
            gamma_capable = rsx_fp_texture_gamma_units(fp_uc, fp_size, kAllUnits);
            expand_capable = rsx_fp_texture_expand_units(fp_uc, fp_size, kAllUnits);
            fp_struct_hash = rsx_fp_structural_hash(fp_uc, fp_size, 1469598103934665603ull);
            if (!fp_struct_hash || rsx_fp_collect_constants(fp_uc, fp_size, &g.fp_constants) < 0)
                return 0;
        }
    }

    u32 cube_mask = 0;
    u32 vol_mask = 0;
    const int has_3d = (g.be->texture_create_3d && g.be->texture_upload_3d);
    rsx_fp_shadow_desc shadow[RSX_DSP_NUM_TEXTURES] = {{0}};
    u32 shadow_mask = 0;
    u8 gamma_masks[RSX_DSP_NUM_TEXTURES] = {0};
    u8 expand_masks[RSX_DSP_NUM_TEXTURES] = {0};
    u32 gamma_req = 0, expand_req = 0;
    u32 unnorm_dim[RSX_DSP_NUM_TEXTURES][2] = {{0}};
    u32 unnorm_mask = 0;
    for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; u++) {
        rsx_dsp_texture t;
        rsx_dsp_get_texture(&g.rsx, u, &t);
        const u32 bit = 1u << u;
        const int is_sampled = (sampled_units & bit) != 0u;
        if (!t.enabled) {
            if (is_sampled) {
                rsx_fp_shadow_desc_from_texture(&shadow[u], t.format, t.dimension,
                    t.cubemap, t.mipmaps, t.filter, t.wrap, t.control0);
                if (shadow[u].enabled) shadow_mask |= bit;
            }
            continue;
        }
        if (t.cubemap && t.width && t.width == t.height)
            cube_mask |= bit;
        if (has_3d && !t.cubemap && t.dimension == 3 && t.depth > 1 && t.width && t.height)
            vol_mask |= bit;
        if (is_sampled) {
            rsx_fp_shadow_desc_from_texture(&shadow[u], t.format, t.dimension,
                t.cubemap, t.mipmaps, t.filter, t.wrap, t.control0);
            if (shadow[u].enabled) shadow_mask |= bit;
            gamma_masks[u] = rsx_texture_gamma_mask(t.format, t.remap, t.filter, t.wrap);
            if (gamma_masks[u]) gamma_req |= bit;
            expand_masks[u] = rsx_texture_expand_mask(t.format, t.remap, t.filter, t.wrap);
            if (expand_masks[u]) expand_req |= bit;
        }
        if ((fixed || is_sampled) && !shadow[u].enabled &&
            (t.format & RSX_TEX_FMT_UNNORM) && t.width && t.height) {
            unnorm_mask |= bit;
            unnorm_dim[u][0] = t.width;
            unnorm_dim[u][1] = t.height;
        }
    }
    const u32 gamma_units = !fixed ? (gamma_capable & gamma_req) : 0;
    if (gamma_req) {
        for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; ++u)
            if (!(gamma_units & (1u << u))) gamma_masks[u] = 0;
    }
    const u32 expand_units = !fixed ? (expand_capable & expand_req) : 0;
    if (expand_req) {
        for (u32 u = 0; u < RSX_DSP_NUM_TEXTURES; ++u)
            if (!(expand_units & (1u << u))) expand_masks[u] = 0;
    }

    u64 key = 1469598103934665603ull;
    if (fixed) {
        static const u32 fixed_tag = 0x4E464958u;   /* "XIFN" */
        key = eng_fnv1a(&fixed_tag, sizeof fixed_tag, key);
    } else {
        u64 vp_hash = 0;
        eng_vp_cache_lookup(vp_uc, vp_instrs, &vp_hash, NULL);
        key = eng_fnv1a(&vp_hash, sizeof vp_hash, key);
        key = eng_fnv1a(&fp_struct_hash, sizeof fp_struct_hash, key);
        const u32 fp_ctrl_key = fp_ctrl & 0x4Eu;
        key = eng_fnv1a(&fp_ctrl_key, sizeof fp_ctrl_key, key);
        if (srgb_output) key = eng_fnv1a(&srgb_output, sizeof srgb_output, key);
        if (gamma_units) key = eng_fnv1a(gamma_masks, sizeof gamma_masks, key);
        if (expand_units) key = eng_fnv1a(expand_masks, sizeof expand_masks, key);
        key = eng_fnv1a(&cube_mask, sizeof cube_mask, key);
        if (vol_mask) key = eng_fnv1a(&vol_mask, sizeof vol_mask, key);
        if (shadow_mask) {
            key = eng_fnv1a(&shadow_mask, sizeof shadow_mask, key);
            key = eng_fnv1a(shadow, sizeof shadow, key);
        }
        key = eng_fnv1a(&vtex_mask, sizeof vtex_mask, key);
        key = eng_fnv1a(&unnorm_mask, sizeof unnorm_mask, key);
        if (unnorm_mask) key = eng_fnv1a(unnorm_dim, sizeof unnorm_dim, key);
    }
    key = eng_fnv1a(&layout->mask, sizeof layout->mask, key);
    key = eng_fnv1a(&layout->stride, sizeof layout->stride, key);
    key = eng_fnv1a(&rt_fmt, sizeof rt_fmt, key);
    key = eng_fnv1a(&rt_count, sizeof rt_count, key);
    key = rsx_draw_engine_hash_render_state(rs, key);

    u32 pipe_slot = (u32)((key ^ (key >> 32)) & 16383u);
    for (;;) {
        const u16 idx1 = g.pipe_ht[pipe_slot];
        if (!idx1) break;
        const u32 i = (u32)(idx1 - 1u);
        if (g.pipelines[i].key == key) {
            *out_fixed = g.pipelines[i].fixed;
            *out_tex_used = g.pipelines[i].tex_used;
            *out_fp_hash = g.pipelines[i].fp_hash;
            return g.pipelines[i].handle;
        }
        pipe_slot = (pipe_slot + 1u) & 16383u;
    }
    if (g.n_pipelines >= ENG_MAX_PIPELINES) return 0;""",
)
replace(
    engine,
    """    *out_tex_used = g.pipelines[g.n_pipelines].tex_used;
    *out_fp_hash = fp_hash;
    g.n_pipelines++;
    *out_fixed = fixed;
    return handle;""",
    """    *out_tex_used = g.pipelines[g.n_pipelines].tex_used;
    *out_fp_hash = fp_hash;
    g.pipe_ht[pipe_slot] = (u16)(g.n_pipelines + 1u);
    g.n_pipelines++;
    *out_fixed = fixed;
    return handle;""",
)
replace(
    backend,
    """#define ENG_MAX_OBJECTS  4096
#define ENG_MAX_PIPES    4096
#define ENG_MAX_RECORDS  8192""",
    """#define ENG_MAX_OBJECTS  8192
#define ENG_MAX_PIPES    4096
#define ENG_MAX_RECORDS  16384""",
)
replace(
    backend,
    "static u8* s_eng_stage;\nstatic u32 s_eng_stage_used, s_eng_stage_cap;",
    """static u8* s_eng_stage;
static u32 s_eng_stage_used, s_eng_stage_cap;
// One writable arena beyond the maximum number of submitted frames.
#define ENG_STAGE_SLOTS (MTL_MAX_INFLIGHT + 1)
static id<MTLBuffer> s_eng_stage_buf[ENG_STAGE_SLOTS];
static id<MTLCommandBuffer> s_eng_stage_owner[ENG_STAGE_SLOTS];
static u32 s_eng_stage_ring_idx;
static u32 s_eng_last_vs_cb_off, s_eng_last_vs_cb_bytes, s_eng_last_vs_cb_serial;
static u32 s_eng_last_ps_cb_off, s_eng_last_ps_cb_bytes;
static u64 s_eng_samp_mru_key;
static int s_eng_samp_mru_slot = -1;
extern u32 rsx_draw_engine_vp_cb_serial(void);""",
)
replace(
    backend,
    """static u32 eng_texture_create(void* user, rsx_be_format fmt, u32 w, u32 h,
                              u32 mips, u32 faces, u32 remap, u32 rsx_fmt)
{
    (void)user;
    if (!s_dev || !w || !h) return 0;
    MTLTextureDescriptor* td = [MTLTextureDescriptor new];""",
    """static u32 eng_texture_create(void* user, rsx_be_format fmt, u32 w, u32 h,
                              u32 mips, u32 faces, u32 remap, u32 rsx_fmt)
{
    (void)user;
    if (!s_dev || !w || !h) return 0;
    @autoreleasepool {
    MTLTextureDescriptor* td = [MTLTextureDescriptor new];""",
)
replace(
    backend,
    """    return eng_obj_add([s_dev newTextureWithDescriptor:td]);
}

static void eng_texture_upload(""",
    """    return eng_obj_add([s_dev newTextureWithDescriptor:td]);
    }
}

static void eng_texture_upload(""",
)
replace(
    backend,
    """static u32 eng_texture_create_3d(void* user, rsx_be_format fmt, u32 w, u32 h,
                                 u32 depth, u32 mips, u32 remap, u32 rsx_fmt)
{
    (void)user;
    if (!s_dev || !w || !h || !depth) return 0;
    MTLTextureDescriptor* td = [MTLTextureDescriptor new];""",
    """static u32 eng_texture_create_3d(void* user, rsx_be_format fmt, u32 w, u32 h,
                                 u32 depth, u32 mips, u32 remap, u32 rsx_fmt)
{
    (void)user;
    if (!s_dev || !w || !h || !depth) return 0;
    @autoreleasepool {
    MTLTextureDescriptor* td = [MTLTextureDescriptor new];""",
)
replace(
    backend,
    """    return eng_obj_add([s_dev newTextureWithDescriptor:td]);
}

static void eng_texture_upload_3d(""",
    """    return eng_obj_add([s_dev newTextureWithDescriptor:td]);
    }
}

static void eng_texture_upload_3d(""",
)
replace(
    backend,
    """static u32 eng_color_target_create(void* user, rsx_be_format fmt, u32 w, u32 h,
                                   const void* seed, u32 seed_row_bytes)
{
    (void)user;
    if (!s_dev || !w || !h) return 0;
    MTLTextureDescriptor* td =""",
    """static u32 eng_color_target_create(void* user, rsx_be_format fmt, u32 w, u32 h,
                                   const void* seed, u32 seed_row_bytes)
{
    (void)user;
    if (!s_dev || !w || !h) return 0;
    @autoreleasepool {
    MTLTextureDescriptor* td =""",
)
replace(
    backend,
    """    return eng_obj_add(t);
}

static u32 eng_surface_view""",
    """    return eng_obj_add(t);
    }
}

static u32 eng_surface_view""",
)
replace(
    backend,
    """static u32 eng_surface_view(void* user, u32 surface, u32 remap, u32 rsx_format)
{
    (void)user;
    id<MTLTexture> t = eng_obj(surface);
    if (!t) return 0;
    for (u32 i = 0; i < s_eng_view_count; i++)""",
    """static u32 eng_surface_view(void* user, u32 surface, u32 remap, u32 rsx_format)
{
    (void)user;
    id<MTLTexture> t = eng_obj(surface);
    if (!t) return 0;
    @autoreleasepool {
    for (u32 i = 0; i < s_eng_view_count; i++)""",
)
replace(
    backend,
    """    s_eng_view_count++;
    return handle;
}

/* Allocate now, copy in command order.""",
    """    s_eng_view_count++;
    return handle;
    }
}

/* Allocate now, copy in command order.""",
)
replace(
    backend,
    """static u32 eng_color_snapshot(void* user, u32 surface)
{
    (void)user;
    id<MTLTexture> src = eng_obj(surface);
    if (!src || [src textureType] != MTLTextureType2D || [src sampleCount] != 1 ||
        s_eng_rec_count >= ENG_MAX_RECORDS) { s_eng_dropped++; return 0; }
    MTLTextureDescriptor* td =""",
    """static u32 eng_color_snapshot(void* user, u32 surface)
{
    (void)user;
    id<MTLTexture> src = eng_obj(surface);
    if (!src || [src textureType] != MTLTextureType2D || [src sampleCount] != 1 ||
        s_eng_rec_count >= ENG_MAX_RECORDS) { s_eng_dropped++; return 0; }
    @autoreleasepool {
    MTLTextureDescriptor* td =""",
)
replace(
    backend,
    """    r->resolve_dst = copy;
    return copy;
}

static u32 eng_depth_target_create""",
    """    r->resolve_dst = copy;
    return copy;
    }
}

static u32 eng_depth_target_create""",
)
replace(
    backend,
    """static u32 eng_depth_target_create(void* user, u32 w, u32 h)
{
    (void)user;
    if (!s_dev || !w || !h) return 0;
    MTLTextureDescriptor* td =""",
    """static u32 eng_depth_target_create(void* user, u32 w, u32 h)
{
    (void)user;
    if (!s_dev || !w || !h) return 0;
    @autoreleasepool {
    MTLTextureDescriptor* td =""",
)
replace(
    backend,
    """    td.storageMode = MTLStorageModePrivate;
    return eng_obj_add([s_dev newTextureWithDescriptor:td]);
}""",
    """    td.storageMode = MTLStorageModePrivate;
    return eng_obj_add([s_dev newTextureWithDescriptor:td]);
    }
}""",
)
replace(
    backend,
    """static u32 eng_depth_snapshot(void* user, u32 depth, u32 w, u32 h)
{
    (void)user;
    if (!eng_obj(depth) || !s_eng_helper_lib) return 0;
    if (s_eng_rec_count >= ENG_MAX_RECORDS) { s_eng_dropped++; return 0; }
    if (!s_eng_depth_pso) {""",
    """static u32 eng_depth_snapshot(void* user, u32 depth, u32 w, u32 h)
{
    (void)user;
    if (!eng_obj(depth) || !s_eng_helper_lib) return 0;
    if (s_eng_rec_count >= ENG_MAX_RECORDS) { s_eng_dropped++; return 0; }
    @autoreleasepool {
    if (!s_eng_depth_pso) {""",
)
replace(
    backend,
    """    r->resolve_dst = dst;
    return dst;
}

/* ---- pipelines ----------------------------------------------------------- */""",
    """    r->resolve_dst = dst;
    return dst;
    }
}

/* ---- pipelines ----------------------------------------------------------- */""",
)
replace(
    backend,
    """    if (s_eng_pipe_count >= ENG_MAX_PIPES) return 0;
    id<MTLFunction> vs = eng_function(vs_hlsl, RSX_SHADER_STAGE_VERTEX, "vp");""",
    """    if (s_eng_pipe_count >= ENG_MAX_PIPES) return 0;
    @autoreleasepool {
    id<MTLFunction> vs = eng_function(vs_hlsl, RSX_SHADER_STAGE_VERTEX, "vp");""",
)
replace(
    backend,
    """    s_eng_pipe[slot].winding = (rs->front_face == 0x0901u)
                                   ? MTLWindingCounterClockwise
                                   : MTLWindingClockwise;
    return slot + 1;
}""",
    """    s_eng_pipe[slot].winding = (rs->front_face == 0x0901u)
                                   ? MTLWindingCounterClockwise
                                   : MTLWindingClockwise;
    s_eng_pipe[slot].depth_bias = 0.0f;
    s_eng_pipe[slot].depth_bias_slope = 0.0f;
    s_eng_pipe[slot].depth_bias_clamp = 0.0f;
    if (rs->poly_offset_enable) {
        float slope = 0.0f, bias = 0.0f;
        memcpy(&slope, &rs->poly_offset_scale, sizeof slope);
        memcpy(&bias, &rs->poly_offset_bias, sizeof bias);
        if (!isfinite(slope)) slope = 0.0f;
        if (!isfinite(bias)) bias = 0.0f;
        s_eng_pipe[slot].depth_bias = bias;
        s_eng_pipe[slot].depth_bias_slope = slope;
        if (rs->color_mask == 0 && rs->depth_write) {
            float limit = fabsf(bias) / 16777215.0f + (fabsf(slope) * 3.0f) / 1024.0f;
            if (limit > 0.02f) limit = 0.02f;
            s_eng_pipe[slot].depth_bias_clamp =
                (slope > 0.0f || bias > 0.0f) ? limit
                                              : ((slope < 0.0f || bias < 0.0f) ? -limit : 0.0f);
        }
    }
    return slot + 1;
    }
}""",
)
replace(
    backend,
    """    if (s_eng_samp_count >= ENG_MAX_SAMPLERS) return -1;
    MTLSamplerDescriptor* sd = [MTLSamplerDescriptor new];""",
    """    if (s_eng_samp_count >= ENG_MAX_SAMPLERS) return -1;
    @autoreleasepool {
    MTLSamplerDescriptor* sd = [MTLSamplerDescriptor new];""",
)
replace(
    backend,
    """                  | ((u64)(u32)(d->min_lod * 256.0f) << 16)
                  | ((u64)(u32)(d->max_lod * 256.0f) << 32);""",
    """                  | ((u64)((u32)(d->min_lod * 256.0f) & 0xFFFFu) << 16)
                  | ((u64)((u32)(d->max_lod * 256.0f) & 0xFFFFu) << 32)
                  | ((u64)d->border_color << 48);""",
)
replace(
    backend,
    """    sd.rAddressMode = gcm_wrap_to_metal(d->wrap_r);
    sd.borderColor  = MTLSamplerBorderColorTransparentBlack;""",
    """    sd.rAddressMode = gcm_wrap_to_metal(d->wrap_r);
    sd.borderColor  = (d->border_color == 2u) ? MTLSamplerBorderColorOpaqueWhite
                   : (d->border_color == 1u) ? MTLSamplerBorderColorOpaqueBlack
                                             : MTLSamplerBorderColorTransparentBlack;""",
)
replace(
    backend,
    """    s_eng_samp[slot].samp = s;
    return slot;
}""",
    """    s_eng_samp[slot].samp = s;
    return slot;
    }
}""",
)
replace(
    backend,
    """"fragment float eng_depth_fs(BOut i [[stage_in]],\\n"
"                            depth2d<float> src [[texture(0)]],\\n"
"                            sampler s [[sampler(0)]]) {\\n"
"    return src.sample(s, i.uv);\\n"
"}\\n";""",
    """"fragment float eng_depth_fs(BOut i [[stage_in]],\\n"
"                            depth2d<float> src [[texture(0)]]) {\\n"
"    uint2 p = uint2(i.pos.xy);\\n"
"    p.x = min(p.x, src.get_width() - 1u);\\n"
"    p.y = min(p.y, src.get_height() - 1u);\\n"
"    return src.read(p);\\n"
"}\\n";""",
)
replace(
    backend,
    """            [e setRenderPipelineState:s_eng_depth_pso];
            [e setFragmentTexture:src atIndex:0];
            [e setFragmentSamplerState:s_eng_point_sampler atIndex:0];
            [e drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];""",
    """            [e setRenderPipelineState:s_eng_depth_pso];
            [e setFragmentTexture:src atIndex:0];
            [e drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];""",
)
replace(
    backend,
    """static void eng_bind_vs_constants(void* user, const void* data, u32 bytes)
{
    (void)user;
    if (!eng_stage_copy(data, bytes, &s_eng_pending.vs_cb_off)) bytes = 0;
    s_eng_pending.vs_cb_bytes = bytes;
}""",
    """static void eng_bind_vs_constants(void* user, const void* data, u32 bytes)
{
    (void)user;
    const u32 cur_serial = rsx_draw_engine_vp_cb_serial();
    if (bytes && bytes == s_eng_last_vs_cb_bytes && cur_serial &&
        s_eng_last_vs_cb_serial == cur_serial &&
        (u64)s_eng_last_vs_cb_off + bytes <= s_eng_stage_used) {
        s_eng_pending.vs_cb_off = s_eng_last_vs_cb_off;
        s_eng_pending.vs_cb_bytes = bytes;
        return;
    }
    if (bytes && bytes == s_eng_last_vs_cb_bytes &&
        (u64)s_eng_last_vs_cb_off + bytes <= s_eng_stage_used &&
        memcmp(data, s_eng_stage + s_eng_last_vs_cb_off, bytes) == 0) {
        s_eng_pending.vs_cb_off = s_eng_last_vs_cb_off;
        s_eng_pending.vs_cb_bytes = bytes;
        s_eng_last_vs_cb_serial = cur_serial;
        return;
    }
    if (!eng_stage_copy(data, bytes, &s_eng_pending.vs_cb_off)) bytes = 0;
    s_eng_pending.vs_cb_bytes = bytes;
    if (bytes) {
        s_eng_last_vs_cb_off = s_eng_pending.vs_cb_off;
        s_eng_last_vs_cb_bytes = bytes;
        s_eng_last_vs_cb_serial = cur_serial;
    }
}""",
)
replace(
    backend,
    """static void eng_encode_draw(id<MTLRenderCommandEncoder> enc, const EngRecord* r,
                            id<MTLBuffer> stage)
{
    if (!r->pipeline || r->pipeline > s_eng_pipe_count) { s_eng_encoding_failed = 1; return; }
    const EngPipeline* p = &s_eng_pipe[r->pipeline - 1];
    if (!p->pso) { s_eng_encoding_failed = 1; return; }
    [enc setRenderPipelineState:p->pso];
    [enc setDepthStencilState:p->ds];
    [enc setCullMode:p->cull];
    [enc setFrontFacingWinding:p->winding];
    [enc setStencilReferenceValue:r->stencil_ref];
    MTLViewport vp = { r->vp[0], r->vp[1], r->vp[2], r->vp[3], 0.0, 1.0 };
    [enc setViewport:vp];
    if (r->sc[2] && r->sc[3])
        [enc setScissorRect:(MTLScissorRect){ r->sc[0], r->sc[1], r->sc[2], r->sc[3] }];
    [enc setVertexBuffer:stage offset:r->vb_off atIndex:MTL_VB_INDEX];
    if (r->vs_cb_bytes) [enc setVertexBuffer:stage offset:r->vs_cb_off atIndex:0];
    if (r->ps_cb_bytes) [enc setFragmentBuffer:stage offset:r->ps_cb_off atIndex:1];
    for (u32 u = 0; u < RSX_BE_MAX_TEXTURES; u++) {
        id<MTLTexture> t = eng_obj(r->tex[u]);
        [enc setFragmentTexture:(t ? t : s_null_tex) atIndex:(NSUInteger)u];
        [enc setFragmentSamplerState:(r->samp[u] >= 0 ? s_eng_samp[r->samp[u]].samp
                                                      : s_default_sampler)
                             atIndex:(NSUInteger)u];
    }
    for (u32 u = 0; u < RSX_BE_MAX_VERTEX_TEXTURES; u++) {
        id<MTLTexture> t = eng_obj(r->vtex[u]);
        [enc setVertexTexture:(t ? t : s_null_tex) atIndex:MTL_VTEX_INDEX(u)];
        [enc setVertexSamplerState:(r->vsamp[u] >= 0 ? s_eng_samp[r->vsamp[u]].samp
                                                     : s_default_sampler)
                           atIndex:MTL_VSAMP_INDEX(u)];
    }""",
    """typedef struct {
    u32 pipeline;
    u32 stencil_ref;
    float vp[4];
    u32 sc[4];
    u8 vp_valid, sc_valid, vs_cb_bound, ps_cb_bound;
    u32 vs_cb_off, ps_cb_off;
    u32 tex[RSX_BE_MAX_TEXTURES];
    int samp[RSX_BE_MAX_TEXTURES];
    u32 vtex[RSX_BE_MAX_VERTEX_TEXTURES];
    int vsamp[RSX_BE_MAX_VERTEX_TEXTURES];
} EngEncState;

static void eng_enc_state_reset(EngEncState* es)
{
    es->pipeline = 0;
    es->stencil_ref = UINT32_MAX;
    es->vp_valid = 0;
    es->sc_valid = 0;
    es->vs_cb_bound = 0;
    es->ps_cb_bound = 0;
    es->vs_cb_off = UINT32_MAX;
    es->ps_cb_off = UINT32_MAX;
    for (u32 u = 0; u < RSX_BE_MAX_TEXTURES; u++) { es->tex[u] = UINT32_MAX; es->samp[u] = -2; }
    for (u32 u = 0; u < RSX_BE_MAX_VERTEX_TEXTURES; u++) { es->vtex[u] = UINT32_MAX; es->vsamp[u] = -2; }
}

static void eng_encode_draw(id<MTLRenderCommandEncoder> enc, const EngRecord* r,
                            id<MTLBuffer> stage, EngEncState* es)
{
    if (!r->pipeline || r->pipeline > s_eng_pipe_count) { s_eng_encoding_failed = 1; return; }
    const EngPipeline* p = &s_eng_pipe[r->pipeline - 1];
    if (!p->pso) { s_eng_encoding_failed = 1; return; }
    if (es->pipeline != r->pipeline) {
        [enc setRenderPipelineState:p->pso];
        [enc setDepthStencilState:p->ds];
        [enc setCullMode:p->cull];
        [enc setFrontFacingWinding:p->winding];
        [enc setDepthBias:p->depth_bias slopeScale:p->depth_bias_slope clamp:p->depth_bias_clamp];
        es->pipeline = r->pipeline;
    }
    if (es->stencil_ref != r->stencil_ref) {
        [enc setStencilReferenceValue:r->stencil_ref];
        es->stencil_ref = r->stencil_ref;
    }
    if (!es->vp_valid || memcmp(es->vp, r->vp, sizeof es->vp) != 0) {
        MTLViewport vp = { r->vp[0], r->vp[1], r->vp[2], r->vp[3], 0.0, 1.0 };
        [enc setViewport:vp];
        memcpy(es->vp, r->vp, sizeof es->vp);
        es->vp_valid = 1;
    }
    if (r->sc[2] && r->sc[3] && (!es->sc_valid || memcmp(es->sc, r->sc, sizeof es->sc) != 0)) {
        [enc setScissorRect:(MTLScissorRect){ r->sc[0], r->sc[1], r->sc[2], r->sc[3] }];
        memcpy(es->sc, r->sc, sizeof es->sc);
        es->sc_valid = 1;
    }
    [enc setVertexBuffer:stage offset:r->vb_off atIndex:MTL_VB_INDEX];
    if (r->vs_cb_bytes && (!es->vs_cb_bound || es->vs_cb_off != r->vs_cb_off)) {
        [enc setVertexBuffer:stage offset:r->vs_cb_off atIndex:0];
        es->vs_cb_off = r->vs_cb_off;
        es->vs_cb_bound = 1;
    }
    if (r->ps_cb_bytes && (!es->ps_cb_bound || es->ps_cb_off != r->ps_cb_off)) {
        [enc setFragmentBuffer:stage offset:r->ps_cb_off atIndex:1];
        es->ps_cb_off = r->ps_cb_off;
        es->ps_cb_bound = 1;
    }
    for (u32 u = 0; u < RSX_BE_MAX_TEXTURES; u++) {
        if (es->tex[u] != r->tex[u]) {
            id<MTLTexture> t = eng_obj(r->tex[u]);
            [enc setFragmentTexture:(t ? t : s_null_tex) atIndex:(NSUInteger)u];
            es->tex[u] = r->tex[u];
        }
        if (es->samp[u] != r->samp[u]) {
            [enc setFragmentSamplerState:(r->samp[u] >= 0 ? s_eng_samp[r->samp[u]].samp
                                                          : s_default_sampler)
                                 atIndex:(NSUInteger)u];
            es->samp[u] = r->samp[u];
        }
    }
    for (u32 u = 0; u < RSX_BE_MAX_VERTEX_TEXTURES; u++) {
        if (es->vtex[u] != r->vtex[u]) {
            id<MTLTexture> t = eng_obj(r->vtex[u]);
            [enc setVertexTexture:(t ? t : s_null_tex) atIndex:MTL_VTEX_INDEX(u)];
            es->vtex[u] = r->vtex[u];
        }
        if (es->vsamp[u] != r->vsamp[u]) {
            [enc setVertexSamplerState:(r->vsamp[u] >= 0 ? s_eng_samp[r->vsamp[u]].samp
                                                         : s_default_sampler)
                               atIndex:MTL_VSAMP_INDEX(u)];
            es->vsamp[u] = r->vsamp[u];
        }
    }""",
)
replace(
    backend,
    """        s_ft_passes++;
        while (i < s_eng_rec_count && s_eng_rec[i].kind == ENG_REC_DRAW &&
               eng_record_targets_are(&s_eng_rec[i], rt, nrt) &&
               (s_eng_rec[i].depth == depth ||
                (!s_eng_rec[i].depth && zbuf == s_depth))) {
            eng_encode_draw(enc, &s_eng_rec[i], stage);
            i++;
        }""",
    """        s_ft_passes++;
        EngEncState es;
        eng_enc_state_reset(&es);
        while (i < s_eng_rec_count && s_eng_rec[i].kind == ENG_REC_DRAW &&
               eng_record_targets_are(&s_eng_rec[i], rt, nrt) &&
               (s_eng_rec[i].depth == depth ||
                (!s_eng_rec[i].depth && zbuf == s_depth))) {
            eng_encode_draw(enc, &s_eng_rec[i], stage, &es);
            i++;
        }""",
)
# Build directly in shared Metal memory. Only growth copies existing records.
replace(
    backend,
    """        u32 cap = s_eng_stage_cap ? s_eng_stage_cap : (4u << 20);
        while (start + bytes > cap) cap *= 2u;
        u8* n = (u8*)realloc(s_eng_stage, cap);
        if (!n) return 0;
        s_eng_stage = n;
        s_eng_stage_cap = cap;""",
    """        const u32 slot = s_eng_stage_ring_idx;
        id<MTLCommandBuffer> owner = s_eng_stage_owner[slot];
        if (owner) {
            if (owner.status < MTLCommandBufferStatusCompleted)
                [owner waitUntilCompleted];
            s_eng_stage_owner[slot] = nil;
        }
        id<MTLBuffer> arena = s_eng_stage_buf[slot];
        if (!arena || arena.length < start + bytes) {
            const u32 granule = 4u << 20;
            const u32 cap = (start + bytes + granule - 1u) & ~(granule - 1u);
            arena = [s_dev newBufferWithLength:cap options:MTLResourceStorageModeShared];
            if (!arena) return 0;
            if (s_eng_stage_used)
                memcpy(arena.contents, s_eng_stage, s_eng_stage_used);
            s_eng_stage_buf[slot] = arena;
        }
        s_eng_stage = (u8*)arena.contents;
        s_eng_stage_cap = (u32)arena.length;""",
)
replace(
    backend,
    "    free(s_eng_stage); s_eng_stage = NULL;",
    """    s_eng_stage = NULL;
    s_eng_stage_ring_idx = 0;
    for (unsigned i = 0; i < ENG_STAGE_SLOTS; ++i) {
        s_eng_stage_owner[i] = nil;
        s_eng_stage_buf[i] = nil;
    }""",
)
replace(
    backend,
    """        id<MTLBuffer> stage = nil;
        if (s_eng_stage_used)
            stage = [s_dev newBufferWithBytes:s_eng_stage length:s_eng_stage_used
                                      options:MTLResourceStorageModeShared];""",
    """        id<MTLBuffer> stage = s_eng_stage_used ? s_eng_stage_buf[s_eng_stage_ring_idx] : nil;""",
)
replace(
    backend,
    """        s_eng_rec_count  = 0;
        s_eng_stage_used = 0;
        eng_collect_retired_objects();""",
    """        s_eng_rec_count  = 0;
        s_eng_stage_used = 0;
        if (stage && windowed_present) {
            // Synchronous flushes already waited and may reuse the same arena.
            s_eng_stage_owner[s_eng_stage_ring_idx] = cb;
            s_eng_stage_ring_idx = (s_eng_stage_ring_idx + 1u) % ENG_STAGE_SLOTS;
            s_eng_stage = NULL;
            s_eng_stage_cap = 0;
        }
        s_eng_last_vs_cb_bytes = 0;
        s_eng_last_vs_cb_serial = 0;
        s_eng_last_ps_cb_bytes = 0;
        eng_collect_retired_objects();""",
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

dispatch_h = root / "libs/video/rsx_dispatch.h"
dispatch_c = root / "libs/video/rsx_dispatch.c"
replace(
    dispatch_h,
    "    u32 constants[RSX_DSP_NUM_CONSTANTS][4]; /* vec4 f32 bit patterns       */",
    """    u32 constants[RSX_DSP_NUM_CONSTANTS][4]; /* vec4 f32 bit patterns       */
    u32 constants_gen;""",
)
replace(
    dispatch_c,
    "    memcpy(rsx->constants, words, count * sizeof(u32));\n}",
    """    memcpy(rsx->constants, words, count * sizeof(u32));
    rsx->constants_gen++;
}""",
)
replace(
    dispatch_c,
    """        if (slot < RSX_DSP_NUM_CONSTANTS)
            rsx->constants[slot][word & 3] = arg;""",
    """        if (slot < RSX_DSP_NUM_CONSTANTS) {
            rsx->constants[slot][word & 3] = arg;
            rsx->constants_gen++;
        }""",
)

vcompact_h = root / "libs/video/rsx_vertex_compact.h"
replace(
    vcompact_h,
    """int rsx_vertex_fetch_one(
    const rsx_vertex_fetch_plan* plan, const rsx_vertex_ref* ref, u8* out);""",
    """int rsx_vertex_fetch_one(
    const rsx_vertex_fetch_plan* plan, const rsx_vertex_ref* ref, u8* out);

int rsx_vertex_fetch_batch(
    const rsx_vertex_fetch_plan* plan, const rsx_vertex_ref* refs,
    u32 count, u8* out);""",
)

vcompact = root / "libs/video/rsx_vertex_compact.c"
replace(
    vcompact,
    "#include <string.h>\n",
    """#include <string.h>
#if defined(__aarch64__)
#include <arm_neon.h>
#endif
""",
)
replace(
    vcompact,
    """static float rsx_compact_be_f16(const u8* p)
{
    const u16 h = (u16)((p[0] << 8) | p[1]);
    const u32 sign = (u32)(h >> 15) << 31;
    const u32 exp = (h >> 10) & 0x1F;
    const u32 man = h & 0x3FF;
    u32 out;
    if (exp == 0)
        out = sign;
    else if (exp == 31)
        out = sign | 0x7F800000u | (man << 13);
    else
        out = sign | ((exp + 112) << 23) | (man << 13);
    float f;
    memcpy(&f, &out, sizeof(f));
    return f;
}

int rsx_vertex_decode_element(
    u32 type, u32 size, const u8* source, float out[4])
{
    if (!source || !out)
        return 0;
    out[0] = out[1] = out[2] = 0.0f;
    out[3] = 1.0f;
    for (u32 component = 0; component < size && component < 4;
         component++) {
        switch (type) {
        case RSX_VTX_TYPE_FLOAT:
            out[component] = rsx_compact_be_f32(source + component * 4);
            break;
        case RSX_VTX_TYPE_HALF:
            out[component] = rsx_compact_be_f16(source + component * 2);
            break;
        case RSX_VTX_TYPE_UNORM8:
            out[component] = source[component] / 255.0f;
            break;
        case RSX_VTX_TYPE_UINT8:
            out[component] = (float)source[component];
            break;
        case RSX_VTX_TYPE_SNORM16: {
            const s16 value = (s16)(
                (source[component * 2] << 8) | source[component * 2 + 1]);
            out[component] = value / 32767.0f;
            break;
        }
        case RSX_VTX_TYPE_SINT16: {
            const s16 value = (s16)(
                (source[component * 2] << 8) | source[component * 2 + 1]);
            out[component] = (float)value;
            break;
        }
        case RSX_VTX_TYPE_CMP32: {
            const u32 word =
                ((u32)source[0] << 24) | ((u32)source[1] << 16) |
                ((u32)source[2] << 8) | (u32)source[3];
            s32 x = (s32)(word & 0x7FF);
            s32 y = (s32)((word >> 11) & 0x7FF);
            s32 z = (s32)((word >> 22) & 0x3FF);
            if (x & 0x400) x -= 0x800;
            if (y & 0x400) y -= 0x800;
            if (z & 0x200) z -= 0x400;
            out[0] = (float)x / 1023.0f;
            out[1] = (float)y / 1023.0f;
            out[2] = (float)z / 511.0f;
            out[3] = 1.0f;
            return 1;
        }
        default:
            return 0;
        }
    }
    return 1;
}""",
    """#if !defined(__aarch64__)
static float rsx_compact_be_f16(const u8* p)
{
    const u16 h = (u16)((p[0] << 8) | p[1]);
    const u32 sign = (u32)(h >> 15) << 31;
    const u32 exp = (h >> 10) & 0x1F;
    const u32 man = h & 0x3FF;
    u32 out;
    if (exp == 0)
        out = sign;
    else if (exp == 31)
        out = sign | 0x7F800000u | (man << 13);
    else
        out = sign | ((exp + 112) << 23) | (man << 13);
    float f;
    memcpy(&f, &out, sizeof(f));
    return f;
}
#endif

int rsx_vertex_decode_element(
    u32 type, u32 size, const u8* source, float out[4])
{
    if (!source || !out)
        return 0;
    const u32 count = size < 4u ? size : 4u;
    out[0] = out[1] = out[2] = 0.0f;
    out[3] = 1.0f;
    if (!count)
        return 1;
    switch (type) {
    case RSX_VTX_TYPE_FLOAT:
#if defined(__aarch64__)
        if (count == 4u) {
            vst1q_f32(out, vreinterpretq_f32_u8(vrev32q_u8(vld1q_u8(source))));
            return 1;
        }
#endif
        for (u32 i = 0; i < count; i++)
            out[i] = rsx_compact_be_f32(source + i * 4u);
        return 1;
    case RSX_VTX_TYPE_HALF:
#if defined(__aarch64__)
        for (u32 i = 0; i < count; i++) {
            u16 h;
            memcpy(&h, source + i * 2u, 2u);
            h = __builtin_bswap16(h);
            __fp16 hf;
            memcpy(&hf, &h, 2u);
            out[i] = (float)hf;
        }
#else
        for (u32 i = 0; i < count; i++)
            out[i] = rsx_compact_be_f16(source + i * 2u);
#endif
        return 1;
    case RSX_VTX_TYPE_UNORM8: {
        const float k = 1.0f / 255.0f;
        for (u32 i = 0; i < count; i++)
            out[i] = (float)source[i] * k;
        return 1;
    }
    case RSX_VTX_TYPE_UINT8:
        for (u32 i = 0; i < count; i++)
            out[i] = (float)source[i];
        return 1;
    case RSX_VTX_TYPE_SNORM16: {
        const float k = 1.0f / 32767.0f;
        for (u32 i = 0; i < count; i++) {
            const s16 value = (s16)((source[i * 2u] << 8) | source[i * 2u + 1u]);
            out[i] = (float)value * k;
        }
        return 1;
    }
    case RSX_VTX_TYPE_SINT16:
        for (u32 i = 0; i < count; i++) {
            const s16 value = (s16)((source[i * 2u] << 8) | source[i * 2u + 1u]);
            out[i] = (float)value;
        }
        return 1;
    case RSX_VTX_TYPE_CMP32: {
        const u32 word =
            ((u32)source[0] << 24) | ((u32)source[1] << 16) |
            ((u32)source[2] << 8) | (u32)source[3];
        s32 x = (s32)(word & 0x7FF);
        s32 y = (s32)((word >> 11) & 0x7FF);
        s32 z = (s32)((word >> 22) & 0x3FF);
        if (x & 0x400) x -= 0x800;
        if (y & 0x400) y -= 0x800;
        if (z & 0x200) z -= 0x400;
        out[0] = (float)x * (1.0f / 1023.0f);
        out[1] = (float)y * (1.0f / 1023.0f);
        out[2] = (float)z * (1.0f / 511.0f);
        out[3] = 1.0f;
        return 1;
    }
    default:
        return 0;
    }
}""",
)
replace(
    vcompact,
    """        const u32 element = rsx_vertex_element_index(
            ref->vertex_id, ref->base_index, fetch->desc.frequency,
            (plan->divider_mask >> attr) & 1u);""",
    """        const u32 element = (fetch->desc.frequency <= 1u)
            ? (ref->vertex_id + ref->base_index)
            : rsx_vertex_element_index(
                ref->vertex_id, ref->base_index, fetch->desc.frequency,
                (plan->divider_mask >> attr) & 1u);""",
)
replace(
    vcompact,
    """static u64 rsx_vertex_remap_hash(u64 value)""",
    """int rsx_vertex_fetch_batch(
    const rsx_vertex_fetch_plan* plan, const rsx_vertex_ref* refs,
    u32 count, u8* out)
{
    if (!plan || (!refs && count))
        return 0;
    if (!count)
        return 1;
    if (!out && plan->layout.stride)
        return 0;
    const u32 stride = plan->layout.stride;
    for (u32 slot = 0; slot < plan->layout.count; slot++) {
        const u32 attr = plan->layout.attrs[slot];
        const rsx_vertex_fetch_attr* fetch = &plan->attr[attr];
        const u32 slot_off = slot * 16u;
        const u32 vtype = fetch->desc.type;
        const u32 vsize = fetch->desc.size;
        if (!vtype || !vsize) {
            u8* dst = out + slot_off;
            for (u32 i = 0; i < count; i++, dst += stride)
                memcpy(dst, fetch->default_value, 16u);
            continue;
        }
        const u32 fstride = fetch->stride;
        if (fetch->stable_base && fetch->desc.frequency <= 1u) {
            const u8* sbase = fetch->stable_base;
            const u32 sfirst = fetch->stable_first;
            const u32 slast = fetch->stable_last;
            const u32 vcount = vsize < 4u ? vsize : 4u;
            u8* dst = out + slot_off;
            int specialized = 1;
            switch (vtype) {
            case RSX_VTX_TYPE_FLOAT:
                if (vcount == 4u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        const u32 elem = refs[i].vertex_id + refs[i].base_index;
                        if (elem < sfirst || elem > slast) {
                            if (attr == 0) return 0;
                            memcpy(dst, fetch->default_value, 16u);
                            continue;
                        }
                        const u8* src = sbase + (u64)(elem - sfirst) * fstride;
#if defined(__aarch64__)
                        vst1q_f32((float*)dst, vreinterpretq_f32_u8(vrev32q_u8(vld1q_u8(src))));
#else
                        float* fout = (float*)dst;
                        for (u32 c = 0; c < 4u; c++)
                            fout[c] = rsx_compact_be_f32(src + c * 4u);
#endif
                    }
                } else {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        const u32 elem = refs[i].vertex_id + refs[i].base_index;
                        if (elem < sfirst || elem > slast) {
                            if (attr == 0) return 0;
                            memcpy(dst, fetch->default_value, 16u);
                            continue;
                        }
                        const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                        float* fout = (float*)dst;
                        fout[0] = fout[1] = fout[2] = 0.0f;
                        fout[3] = 1.0f;
                        for (u32 c = 0; c < vcount; c++)
                            fout[c] = rsx_compact_be_f32(src + c * 4u);
                    }
                }
                break;
            case RSX_VTX_TYPE_HALF:
                for (u32 i = 0; i < count; i++, dst += stride) {
                    const u32 elem = refs[i].vertex_id + refs[i].base_index;
                    if (elem < sfirst || elem > slast) {
                        if (attr == 0) return 0;
                        memcpy(dst, fetch->default_value, 16u);
                        continue;
                    }
                    const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
#if defined(__aarch64__)
                    for (u32 c = 0; c < vcount; c++) {
                        u16 h;
                        memcpy(&h, src + c * 2u, 2u);
                        h = __builtin_bswap16(h);
                        __fp16 hf;
                        memcpy(&hf, &h, 2u);
                        fout[c] = (float)hf;
                    }
#else
                    for (u32 c = 0; c < vcount; c++)
                        fout[c] = rsx_compact_be_f16(src + c * 2u);
#endif
                }
                break;
            case RSX_VTX_TYPE_UNORM8: {
                const float k = 1.0f / 255.0f;
                for (u32 i = 0; i < count; i++, dst += stride) {
                    const u32 elem = refs[i].vertex_id + refs[i].base_index;
                    if (elem < sfirst || elem > slast) {
                        if (attr == 0) return 0;
                        memcpy(dst, fetch->default_value, 16u);
                        continue;
                    }
                    const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
                    for (u32 c = 0; c < vcount; c++)
                        fout[c] = (float)src[c] * k;
                }
                break;
            }
            case RSX_VTX_TYPE_SNORM16: {
                const float k = 1.0f / 32767.0f;
                for (u32 i = 0; i < count; i++, dst += stride) {
                    const u32 elem = refs[i].vertex_id + refs[i].base_index;
                    if (elem < sfirst || elem > slast) {
                        if (attr == 0) return 0;
                        memcpy(dst, fetch->default_value, 16u);
                        continue;
                    }
                    const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
                    for (u32 c = 0; c < vcount; c++) {
                        const s16 value = (s16)((src[c * 2u] << 8) | src[c * 2u + 1u]);
                        fout[c] = (float)value * k;
                    }
                }
                break;
            }
            case RSX_VTX_TYPE_CMP32:
                for (u32 i = 0; i < count; i++, dst += stride) {
                    const u32 elem = refs[i].vertex_id + refs[i].base_index;
                    if (elem < sfirst || elem > slast) {
                        if (attr == 0) return 0;
                        memcpy(dst, fetch->default_value, 16u);
                        continue;
                    }
                    const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                    const u32 word = ((u32)src[0] << 24) | ((u32)src[1] << 16) |
                                     ((u32)src[2] << 8) | (u32)src[3];
                    s32 x = (s32)(word & 0x7FF);
                    s32 y = (s32)((word >> 11) & 0x7FF);
                    s32 z = (s32)((word >> 22) & 0x3FF);
                    if (x & 0x400) x -= 0x800;
                    if (y & 0x400) y -= 0x800;
                    if (z & 0x200) z -= 0x400;
                    float* fout = (float*)dst;
                    fout[0] = (float)x * (1.0f / 1023.0f);
                    fout[1] = (float)y * (1.0f / 1023.0f);
                    fout[2] = (float)z * (1.0f / 511.0f);
                    fout[3] = 1.0f;
                }
                break;
            default:
                specialized = 0;
                break;
            }
            if (specialized)
                continue;
        }
        u8* dst = out + slot_off;
        for (u32 i = 0; i < count; i++, dst += stride) {
            const u32 element = (fetch->desc.frequency <= 1u)
                ? (refs[i].vertex_id + refs[i].base_index)
                : rsx_vertex_element_index(
                    refs[i].vertex_id, refs[i].base_index, fetch->desc.frequency,
                    (plan->divider_mask >> attr) & 1u);
            const u8* source = NULL;
            if (fetch->stable_base &&
                element >= fetch->stable_first && element <= fetch->stable_last) {
                source = fetch->stable_base +
                    (u64)(element - fetch->stable_first) * fstride;
            } else if (!plan->inline_data && plan->guest_ptr) {
                const u32 offset = plan->base_offset + fetch->desc.offset + element * fstride;
                source = plan->guest_ptr(plan->guest_user, fetch->desc.location, offset, fetch->elem_size);
            }
            if (source && rsx_vertex_decode_element(vtype, vsize, source, (float*)dst))
                continue;
            if (attr == 0)
                return 0;
            memcpy(dst, fetch->default_value, 16u);
        }
    }
    return 1;
}

static u64 rsx_vertex_remap_hash(u64 value)""",
)

ppu_fs = root / "runtime/ppu/ppu_fs.cpp"
replace(
    ppu_fs,
    """#define FS_MAX 256
static FILE* g_files[FS_MAX];
static uint8_t g_fd_usm[FS_MAX];
static char    g_fd_path[FS_MAX][192];   /* guest path per fd (diagnostics) */   /* 1 if this fd is an open .usm movie (read tracker) */
static DIR*  g_dirs[FS_MAX];
static char  g_dir_path[FS_MAX][1024];   /* host path per open dir (for readdir stat) */

static int fd_alloc_file(FILE* f)
{
    for (int i = 3; i < FS_MAX; i++) if (!g_files[i] && !g_dirs[i]) { g_files[i] = f; return i; }
    return -1;
}
static int fd_alloc_dir(DIR* d)
{
    for (int i = 3; i < FS_MAX; i++) if (!g_files[i] && !g_dirs[i]) { g_dirs[i] = d; return i; }
    return -1;
}""",
    """#define FS_MAX 256
static FILE* g_files[FS_MAX];
static uint8_t g_fd_usm[FS_MAX];
static char    g_fd_path[FS_MAX][192];   /* guest path per fd (diagnostics) */   /* 1 if this fd is an open .usm movie (read tracker) */
static DIR*  g_dirs[FS_MAX];
static char  g_dir_path[FS_MAX][1024];   /* host path per open dir (for readdir stat) */

#if defined(__APPLE__)
extern "C" {
int bakugan_ios_romfs_is_mounted(void);
int bakugan_ios_romfs_lookup(const char* rel_path, uint32_t* out_idx, int* out_is_dir,
                             uint64_t* out_off, uint64_t* out_size);
ssize_t bakugan_ios_romfs_pread(uint64_t file_off, uint64_t file_size, uint64_t pos,
                                void* buf, size_t nbytes);
int bakugan_ios_romfs_dir_info(uint32_t dir_idx, uint32_t* out_first, uint32_t* out_count);
int bakugan_ios_romfs_entry_info(uint32_t idx, char* name_out, size_t cap,
                                 int* out_is_dir, uint64_t* out_size);
}
typedef struct { int active; uint64_t off, size, pos; } RomfsFileSlot;
typedef struct { int active; uint32_t first, count, cursor; } RomfsDirSlot;
static RomfsFileSlot g_romfs_files[FS_MAX];
static RomfsDirSlot  g_romfs_dirs[FS_MAX];

static int romfs_lookup_guest(const char* guest, uint32_t* out_idx, int* out_is_dir,
                              uint64_t* out_off, uint64_t* out_size)
{
    if (!bakugan_ios_romfs_is_mounted() || !guest)
        return -1;
    const char* rel = NULL;
    if (strncmp(guest, "/dev_bdvd/", 10) == 0) rel = guest + 10;
    else if (strcmp(guest, "/dev_bdvd") == 0) rel = "";
    else if (strncmp(guest, "/app_home/", 10) == 0) rel = guest + 10;
    else if (strcmp(guest, "/app_home") == 0) rel = "";
    else return -1;

    while (*rel == '/' || *rel == '\\\\') rel++;
    if (bakugan_ios_romfs_lookup(rel, out_idx, out_is_dir, out_off, out_size) == 0)
        return 0;
    if (*rel && strncmp(rel, "PS3_GAME/", 9) != 0 && strcmp(rel, "PS3_GAME") != 0) {
        char buf[1100];
        snprintf(buf, sizeof buf, "PS3_GAME/%s", rel);
        if (bakugan_ios_romfs_lookup(buf, out_idx, out_is_dir, out_off, out_size) == 0)
            return 0;
    } else if (strncmp(rel, "PS3_GAME/", 9) == 0) {
        if (bakugan_ios_romfs_lookup(rel + 9, out_idx, out_is_dir, out_off, out_size) == 0)
            return 0;
    }
    return -1;
}

static int fd_alloc_romfs_file(uint64_t off, uint64_t sz)
{
    for (int i = 3; i < FS_MAX; i++) {
        if (!g_files[i] && !g_dirs[i] && !g_romfs_files[i].active && !g_romfs_dirs[i].active) {
            g_romfs_files[i] = {1, off, sz, 0};
            return i;
        }
    }
    return -1;
}

static int fd_alloc_romfs_dir(uint32_t first, uint32_t count)
{
    for (int i = 3; i < FS_MAX; i++) {
        if (!g_files[i] && !g_dirs[i] && !g_romfs_files[i].active && !g_romfs_dirs[i].active) {
            g_romfs_dirs[i] = {1, first, count, 0};
            return i;
        }
    }
    return -1;
}
#endif

static int fd_alloc_file(FILE* f)
{
    for (int i = 3; i < FS_MAX; i++)
        if (!g_files[i] && !g_dirs[i]
#if defined(__APPLE__)
            && !g_romfs_files[i].active && !g_romfs_dirs[i].active
#endif
        ) { g_files[i] = f; return i; }
    return -1;
}
static int fd_alloc_dir(DIR* d)
{
    for (int i = 3; i < FS_MAX; i++)
        if (!g_files[i] && !g_dirs[i]
#if defined(__APPLE__)
            && !g_romfs_files[i].active && !g_romfs_dirs[i].active
#endif
        ) { g_dirs[i] = d; return i; }
    return -1;
}""",
)
replace(
    ppu_fs,
    """    int hfd = open(hpath, oflags | O_BINARY, 0666);
    if (hfd < 0) {
        fprintf(stderr, "[fs] open FAIL '%s' -> '%s' (flags=0x%X)\\n", gpath, hpath, flags);
        ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_ENOENT; return;
    }""",
    """    int hfd = open(hpath, oflags | O_BINARY, 0666);
    if (hfd < 0) {
#if defined(__APPLE__)
        if (acc == CELL_FS_O_RDONLY && !(flags & CELL_FS_O_CREAT)) {
            int rdir = 0; uint64_t roff = 0, rsz = 0;
            if (romfs_lookup_guest(gpath, NULL, &rdir, &roff, &rsz) == 0) {
                if (rdir) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EISDIR; return; }
                int rfd = fd_alloc_romfs_file(roff, rsz);
                if (rfd < 0) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
                if (fd_ptr) vm_write32(fd_ptr, (uint32_t)rfd);
                g_fd_usm[rfd] = (strstr(gpath, ".usm") != nullptr) ? 1 : 0;
                strncpy(g_fd_path[rfd], gpath, sizeof g_fd_path[rfd] - 1);
                g_fd_path[rfd][sizeof g_fd_path[rfd] - 1] = 0;
                ctx->gpr[3] = CELL_OK;
                return;
            }
        }
#endif
        fprintf(stderr, "[fs] open FAIL '%s' -> '%s' (flags=0x%X)\\n", gpath, hpath, flags);
        ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_ENOENT; return;
    }""",
)
replace(
    ppu_fs,
    """    if (fd >= 0 && fd < FS_MAX && g_files[fd]) {
        if (g_fd_usm[fd] && getenv("PS3_FSLOG_READS")) fprintf(stderr, "[USMRD] CLOSE usm fd=%d\\n", fd);
        fclose(g_files[fd]); g_files[fd] = nullptr; g_fd_usm[fd] = 0;
    }""",
    """    if (fd >= 0 && fd < FS_MAX && g_files[fd]) {
        if (g_fd_usm[fd] && getenv("PS3_FSLOG_READS")) fprintf(stderr, "[USMRD] CLOSE usm fd=%d\\n", fd);
        fclose(g_files[fd]); g_files[fd] = nullptr; g_fd_usm[fd] = 0;
    }
#if defined(__APPLE__)
    else if (fd >= 0 && fd < FS_MAX && g_romfs_files[fd].active) {
        g_romfs_files[fd] = {};
        g_fd_usm[fd] = 0;
    }
#endif""",
)
replace(
    ppu_fs,
    """    if (fd < 0 || fd >= FS_MAX || !g_files[fd]) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
    uint64_t raw_nbytes = ctx->gpr[5];""",
    """#if defined(__APPLE__)
    if (fd >= 0 && fd < FS_MAX && g_romfs_files[fd].active) {
        RomfsFileSlot& rf = g_romfs_files[fd];
        const ssize_t got = romfs_read_guest(rf, rf.pos, buf, nbytes);
        if (got < 0) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
        rf.pos += (uint64_t)got;
        if (got > 0) ps3_guest_stamp(buf, (uint32_t)got);
        if (nread_ptr) vm_write64(nread_ptr, (uint64_t)got);
        ctx->gpr[3] = CELL_OK;
        return;
    }
#endif
    if (fd < 0 || fd >= FS_MAX || !g_files[fd]) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
    uint64_t raw_nbytes = ctx->gpr[5];""",
)
replace(
    ppu_fs,
    """    if (fd < 0 || fd >= FS_MAX || !g_files[fd]) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
    if (getenv("FS_CALLER")) { char w[64]="?"; ppu_guest_caller(w,sizeof w);
        fprintf(stderr, "[fs] lseek fd=%d off=%lld whence=%u  (by %s)\\n", fd, (long long)off, wh, w); }""",
    """#if defined(__APPLE__)
    if (fd >= 0 && fd < FS_MAX && g_romfs_files[fd].active) {
        RomfsFileSlot& rf = g_romfs_files[fd];
        int64_t base = (wh == CELL_FS_SEEK_END) ? (int64_t)rf.size
                     : (wh == CELL_FS_SEEK_CUR) ? (int64_t)rf.pos : 0;
        int64_t next = base + off;
        if (next < 0) next = 0;
        rf.pos = (uint64_t)next;
        if (pos_ptr) vm_write64(pos_ptr, rf.pos);
        ctx->gpr[3] = CELL_OK;
        return;
    }
#endif
    if (fd < 0 || fd >= FS_MAX || !g_files[fd]) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
    if (getenv("FS_CALLER")) { char w[64]="?"; ppu_guest_caller(w,sizeof w);
        fprintf(stderr, "[fs] lseek fd=%d off=%lld whence=%u  (by %s)\\n", fd, (long long)off, wh, w); }""",
)
replace(
    ppu_fs,
    """    if (FS_STAT64(hpath, &st) != 0) {
        if (getenv("PS3_FSLOG")) fprintf(stderr, "[fs] stat '%s' -> ENOENT\\n", gpath);
        ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_ENOENT; return;
    }""",
    """    if (FS_STAT64(hpath, &st) != 0) {
#if defined(__APPLE__)
        int rdir = 0; uint64_t rsz = 0;
        if (romfs_lookup_guest(gpath, NULL, &rdir, NULL, &rsz) == 0) {
            const uint32_t rmode = rdir ? (CELL_FS_S_IFDIR | 0555) : (CELL_FS_S_IFREG | 0444);
            if (sb) write_stat(sb, rmode, rsz);
            ctx->gpr[3] = CELL_OK;
            return;
        }
#endif
        if (getenv("PS3_FSLOG")) fprintf(stderr, "[fs] stat '%s' -> ENOENT\\n", gpath);
        ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_ENOENT; return;
    }""",
)
replace(
    ppu_fs,
    """    if (fd < 0 || fd >= FS_MAX || !g_files[fd]) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
    if (getenv("FS_CALLER")) { char w[64]="?"; ppu_guest_caller(w,sizeof w);
        fprintf(stderr, "[fs] fstat fd=%d  (by %s)\\n", fd, w); }""",
    """#if defined(__APPLE__)
    if (fd >= 0 && fd < FS_MAX && g_romfs_files[fd].active) {
        if (sb) write_stat(sb, CELL_FS_S_IFREG | 0444, g_romfs_files[fd].size);
        ctx->gpr[3] = CELL_OK;
        return;
    }
#endif
    if (fd < 0 || fd >= FS_MAX || !g_files[fd]) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
    if (getenv("FS_CALLER")) { char w[64]="?"; ppu_guest_caller(w,sizeof w);
        fprintf(stderr, "[fs] fstat fd=%d  (by %s)\\n", fd, w); }""",
)
replace(
    ppu_fs,
    """    DIR* d = opendir(hpath);
    if (getenv("PS3_FSLOG")) fprintf(stderr, "[fs] opendir '%s' -> %s\\n", gpath, d ? "OK" : "ENOENT");
    if (!d) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_ENOENT; return; }""",
    """    DIR* d = opendir(hpath);
#if defined(__APPLE__)
    if (!d) {
        uint32_t didx = 0; int rdir = 0;
        if (romfs_lookup_guest(gpath, &didx, &rdir, NULL, NULL) == 0 && rdir) {
            uint32_t first = 0, cnt = 0;
            if (bakugan_ios_romfs_dir_info(didx, &first, &cnt) == 0) {
                int rfd = fd_alloc_romfs_dir(first, cnt);
                if (rfd < 0) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
                if (fd_ptr) vm_write32(fd_ptr, (uint32_t)rfd);
                ctx->gpr[3] = CELL_OK;
                return;
            }
        }
    }
#endif
    if (getenv("PS3_FSLOG")) fprintf(stderr, "[fs] opendir '%s' -> %s\\n", gpath, d ? "OK" : "ENOENT");
    if (!d) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_ENOENT; return; }""",
)
replace(
    ppu_fs,
    """    if (fd < 0 || fd >= FS_MAX || !g_dirs[fd]) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
    struct dirent* e = readdir(g_dirs[fd]);""",
    """#if defined(__APPLE__)
    if (fd >= 0 && fd < FS_MAX && g_romfs_dirs[fd].active) {
        RomfsDirSlot& rd = g_romfs_dirs[fd];
        if (rd.cursor >= rd.count) {
            if (nread_ptr) vm_write64(nread_ptr, 0);
            ctx->gpr[3] = CELL_OK;
            return;
        }
        char nm[256]; int is_dir = 0;
        if (bakugan_ios_romfs_entry_info(rd.first + rd.cursor, nm, sizeof nm, &is_dir, NULL) != 0) {
            ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO;
            return;
        }
        rd.cursor++;
        size_t nl = strlen(nm);
        vm_base[dirent + 0] = is_dir ? CELL_FS_TYPE_DIR : CELL_FS_TYPE_REG;
        vm_base[dirent + 1] = (uint8_t)nl;
        for (size_t i = 0; i < nl; i++) vm_base[dirent + 2 + i] = (uint8_t)nm[i];
        vm_base[dirent + 2 + nl] = 0;
        if (nread_ptr) vm_write64(nread_ptr, 0x102);
        ctx->gpr[3] = CELL_OK;
        return;
    }
#endif
    if (fd < 0 || fd >= FS_MAX || !g_dirs[fd]) { ctx->gpr[3] = (uint64_t)(int64_t)CELL_FS_EIO; return; }
    struct dirent* e = readdir(g_dirs[fd]);""",
)
replace(
    ppu_fs,
    """    if (fd < 3 || fd >= FS_MAX || !g_dirs[fd]) {
        ctx->gpr[3] = 0x8001002Au; // CELL_EBADF
        return;
    }""",
    """#if defined(__APPLE__)
    if (fd >= 3 && fd < FS_MAX && g_romfs_dirs[fd].active) {
        RomfsDirSlot& rd = g_romfs_dirs[fd];
        uint32_t count = 0;
        for (; count < bytes / 312u && rd.cursor < rd.count; ++count, ++rd.cursor) {
            char nm[256]; int is_dir = 0; uint64_t sz = 0;
            if (bakugan_ios_romfs_entry_info(rd.first + rd.cursor, nm, sizeof nm, &is_dir, &sz) != 0)
                break;
            uint32_t out = entries + count * 312u;
            memset(vm_base + out, 0, 312u);
            write_stat(out, is_dir ? (CELL_FS_S_IFDIR | 0555u) : (CELL_FS_S_IFREG | 0444u), sz);
            size_t len = strlen(nm);
            vm_base[out + 52] = is_dir ? CELL_FS_TYPE_DIR : CELL_FS_TYPE_REG;
            vm_base[out + 53] = (uint8_t)len;
            memcpy(vm_base + out + 54, nm, len);
        }
        vm_write32(count_ptr, count);
        ctx->gpr[3] = CELL_OK;
        return;
    }
#endif
    if (fd < 3 || fd >= FS_MAX || !g_dirs[fd]) {
        ctx->gpr[3] = 0x8001002Au; // CELL_EBADF
        return;
    }""",
)
replace(
    ppu_fs,
    "    if (fd >= 0 && fd < FS_MAX && g_dirs[fd]) { closedir(g_dirs[fd]); g_dirs[fd] = nullptr; }",
    """    if (fd >= 0 && fd < FS_MAX && g_dirs[fd]) { closedir(g_dirs[fd]); g_dirs[fd] = nullptr; }
#if defined(__APPLE__)
    else if (fd >= 0 && fd < FS_MAX && g_romfs_dirs[fd].active) { g_romfs_dirs[fd] = {}; }
#endif""",
)
replace(
    ppu_fs,
    """    int32_t err = CELL_FS_ENOENT;
    if (fd >= 0 && fd < FS_MAX && g_files[fd]) {""",
    """    int32_t err = CELL_FS_ENOENT;
#if defined(__APPLE__)
    if (fd >= 0 && fd < FS_MAX && g_romfs_files[fd].active) {
        const RomfsFileSlot rf = g_romfs_files[fd];
        const ssize_t got = romfs_read_guest(rf, offset, buf, size);
        if (got >= 0) {
            n = (size_t)got;
            if (n) ps3_guest_stamp(buf, (uint32_t)n);
            err = CELL_OK;
        }
    } else
#endif
    if (fd >= 0 && fd < FS_MAX && g_files[fd]) {""",
)

timer = root / "runtime/syscalls/sys_timer.c"
replace(
    timer,
    """#include <string.h>
#include <stdlib.h>
#include "ps3emu/guest_perf.h\"""",
    """#include <string.h>
#include <stdlib.h>
#ifdef __APPLE__
#include <mach/mach_time.h>
#endif
#include "ps3emu/guest_perf.h\"""",
)
replace(
    timer,
    """#else
    if (usec > 0) {
        struct timespec ts;
        ts.tv_sec  = (time_t)(usec / 1000000);
        ts.tv_nsec = (long)((usec % 1000000) * 1000);
        nanosleep(&ts, NULL);
    }
#endif""",
    """#else
    if (usec > 0) {
#ifdef __APPLE__
        mach_timebase_info_data_t tb;
        mach_timebase_info(&tb);
        const uint64_t ticks =
            (uint64_t)(((__uint128_t)usec * 1000ULL * tb.denom) / tb.numer);
        const uint64_t start = mach_absolute_time();
        const uint64_t deadline = start + ticks;
        if (usec >= 1000 && usec <= 40000) {
            // Guest pacing re-anchors on every wake. Absorb timer coalescing
            // inside the requested interval, reserving at most 200 us for spinning.
            const uint64_t tail = 100000ULL * tb.denom / tb.numer;
            uint64_t now = start;
            while (now < deadline && deadline - now > tail * 2) {
                const uint64_t early = (deadline - now) / 6;
                mach_wait_until(deadline - (early > tail ? early : tail));
                now = mach_absolute_time();
            }
            while (mach_absolute_time() < deadline)
                __asm__ volatile("yield");
            if (usec >= 10000) {
                static _Thread_local unsigned count;
                static _Thread_local double late_us;
                late_us += (mach_absolute_time() - deadline) * (double)tb.numer / tb.denom / 1000;
                if (++count == 120) {
                    fprintf(stderr, "[AV] sleep_us=%llu mean_late_us=%.1f lr=%08llx\\n",
                            (unsigned long long)usec, late_us / count, (unsigned long long)ctx->lr);
                    late_us = 0;
                    count = 0;
                }
            }
        } else {
            mach_wait_until(deadline);
        }
#else
        struct timespec ts;
        ts.tv_sec  = (time_t)(usec / 1000000);
        ts.tv_nsec = (long)((usec % 1000000) * 1000);
        nanosleep(&ts, NULL);
#endif
    }
#endif""",
)

replace(
    audio,
    """  typedef HANDLE thread_t;""",
    """  typedef HANDLE audio_thread_t;""",
)
replace(
    audio,
    """  typedef pthread_t thread_t;""",
    """  typedef pthread_t audio_thread_t;""",
)
replace(
    audio,
    """static thread_t      s_mix_thread;""",
    """static audio_thread_t s_mix_thread;""",
)
replace(
    audio,
    """  #include <pthread.h>
  #include <unistd.h>
  #include <time.h>""",
    """  #include <pthread.h>
  #include <unistd.h>
  #include <time.h>
#ifdef __APPLE__
  #include <mach/mach_time.h>
#endif""",
)
replace(
    audio,
    """#else
void cellAudioHostStallBegin(void) {}""",
    """#elif defined(__APPLE__)
#include <stdatomic.h>

// Only the serial Metal pipeline builder publishes this interval.
static _Atomic(u64) s_host_stall_start;

void cellAudioHostStallBegin(void)
{
    atomic_store(&s_host_stall_start, mach_absolute_time());
}

void cellAudioHostStallEnd(void)
{
    atomic_store(&s_host_stall_start, 0);
}

static int audio_host_stall_holding(u64 now, u64 frequency)
{
    const u64 start = atomic_load(&s_host_stall_start);
    return start && now >= start && now - start >= frequency / 30 &&
           now - start < frequency * 10;
}
#else
void cellAudioHostStallBegin(void) {}""",
)
replace(
    audio,
    """#else
static void* audio_mix_thread_func(void* arg)
{
    (void)arg;
    printf("[cellAudio] Mixing thread started\\n");

    while (s_mix_thread_running) {
        audio_mix_one_block();
        audio_backend_submit(s_mix_buffer, CELL_AUDIO_BLOCK_SAMPLES);
        audio_notify_event_queues();

        u32 queued = audio_backend_queued_samples();
        if (queued > CELL_AUDIO_BLOCK_SAMPLES * 4) {
            usleep(5000);
        } else {
            usleep(2000);
        }
    }

    printf("[cellAudio] Mixing thread stopped\\n");
    return NULL;
}
#endif""",
    """#else
static void* audio_mix_thread_func(void* arg)
{
    (void)arg;
    printf("[cellAudio] Mixing thread started\\n");

#ifdef __APPLE__
    mach_timebase_info_data_t tb;
    mach_timebase_info(&tb);
    const u64 step_ticks =
        (u64)(((__uint128_t)16000000ULL * tb.denom) / (3ULL * tb.numer));
    const u64 frequency = 1000000000ULL * tb.denom / tb.numer;
    u64 next_ticks = mach_absolute_time();
    u64 report = next_ticks;
    u32 low = UINT32_MAX, high = 0, held = 0, throttled = 0;

    while (s_mix_thread_running) {
        const u64 tick = mach_absolute_time();
        const int holding = audio_host_stall_holding(tick, frequency);
        if (holding) {
            // Keep SDL fed without advancing guest ports or waking the producer.
            memset(s_mix_buffer, 0, sizeof(s_mix_buffer));
            for (u32 i = 0; i < 64; ++i) {
                const float gain = (63u - i) / 64.0f;
                s_mix_buffer[2*i] = s_prev_mix_lr[0] * gain;
                s_mix_buffer[2*i+1] = s_prev_mix_lr[1] * gain;
            }
            s_prev_mix_lr[0] = s_prev_mix_lr[1] = 0;
            s_prev_mix_muted = 1;
            ++held;
        } else {
            audio_mix_one_block();
        }
        audio_backend_submit(s_mix_buffer, CELL_AUDIO_BLOCK_SAMPLES);
        if (!holding) audio_notify_event_queues();

        const u32 queued = audio_backend_queued_samples();
        if (queued < low) low = queued;
        if (queued > high) high = queued;
        if (queued > CELL_AUDIO_BLOCK_SAMPLES * 10u) ++throttled;
        if (tick - report >= frequency * 2) {
            fprintf(stderr, "[AV] queue_ms=%.1f..%.1f held_ms=%.1f throttle_blocks=%u\\n",
                    low / 48.0, high / 48.0, held * 256.0 / 48.0, throttled);
            low = UINT32_MAX;
            high = held = throttled = 0;
            report = tick;
        }
        next_ticks += step_ticks;
        if (queued > CELL_AUDIO_BLOCK_SAMPLES * 10u)
            next_ticks += step_ticks;
        const u64 now = mach_absolute_time();
        if (now > next_ticks + step_ticks * 4u)
            next_ticks = now;
        if (next_ticks > now)
            mach_wait_until(next_ticks);
    }
#else
    while (s_mix_thread_running) {
        audio_mix_one_block();
        audio_backend_submit(s_mix_buffer, CELL_AUDIO_BLOCK_SAMPLES);
        audio_notify_event_queues();

        u32 queued = audio_backend_queued_samples();
        if (queued > CELL_AUDIO_BLOCK_SAMPLES * 4) {
            usleep(5000);
        } else {
            usleep(2000);
        }
    }
#endif

    printf("[cellAudio] Mixing thread stopped\\n");
    return NULL;
}
#endif""",
)

replace(
    vcompact,
    """    plan->guest_user = guest_user;
    for (u32 attr = 0; attr < RSX_DSP_NUM_VERTEX_ATTR; attr++) {
        rsx_vertex_fetch_attr* fetch = &plan->attr[attr];""",
    """    plan->guest_user = guest_user;
    for (u32 slot = 0; slot < plan->layout.count; slot++) {
        const u32 attr = plan->layout.attrs[slot];
        rsx_vertex_fetch_attr* fetch = &plan->attr[attr];""",
)

replace(
    engine,
    """        if (e->handle && e->last_hash_frame != g.frames) {""",
    """        if (e->handle && e->last_hash_frame != g.frames &&
            (location != RSX_LOCATION_LOCAL || span <= 16384u ||
             (u32)(g.frames - e->last_hash_frame) >= 4u)) {""",
)
replace(
    engine,
    """            e->last_hash_frame = g.frames - 1u;
            e->last_full_frame = g.frames - ENG_TEXHASH_FULL_EVERY;   /* hash it all */""",
    """            e->last_hash_frame = g.frames - 4u;
            e->last_full_frame = g.frames - ENG_TEXHASH_FULL_EVERY;   /* hash it all */""",
)
replace(
    engine,
    """    if (allow_remap && dc.n_refs > 1) {
        u32 unique = dc.n_refs;""",
    """    if (allow_remap && dc.n_refs > 1 && (dc.n_idx || dc.n_arr > 1)) {
        u32 unique = dc.n_refs;""",
)

replace(
    backend,
    """    for (u32 i = 0; i < s_eng_samp_count; i++)
        if (s_eng_samp[i].key == key) return (int)i;""",
    """    if (s_eng_samp_mru_slot >= 0 && s_eng_samp_mru_key == key)
        return s_eng_samp_mru_slot;
    for (u32 i = 0; i < s_eng_samp_count; i++)
        if (s_eng_samp[i].key == key) {
            s_eng_samp_mru_key = key;
            s_eng_samp_mru_slot = (int)i;
            return (int)i;
        }""",
)
replace(
    backend,
    """    s_eng_pipe_count = s_eng_func_count = s_eng_samp_count = s_eng_view_count = 0;""",
    """    s_eng_pipe_count = s_eng_func_count = s_eng_samp_count = s_eng_view_count = 0;
    s_eng_samp_mru_slot = -1;
    s_eng_last_vs_cb_bytes = 0;
    s_eng_last_vs_cb_serial = 0;
    s_eng_last_ps_cb_bytes = 0;""",
)
replace(
    backend,
    """static void eng_bind_ps_constants(void* user, const void* data, u32 bytes)
{
    (void)user;
    if (!eng_stage_copy(data, bytes, &s_eng_pending.ps_cb_off)) bytes = 0;
    s_eng_pending.ps_cb_bytes = bytes;
}""",
    """static void eng_bind_ps_constants(void* user, const void* data, u32 bytes)
{
    (void)user;
    if (bytes && bytes == s_eng_last_ps_cb_bytes &&
        (u64)s_eng_last_ps_cb_off + bytes <= s_eng_stage_used &&
        memcmp(data, s_eng_stage + s_eng_last_ps_cb_off, bytes) == 0) {
        s_eng_pending.ps_cb_off = s_eng_last_ps_cb_off;
        s_eng_pending.ps_cb_bytes = bytes;
        return;
    }
    if (!eng_stage_copy(data, bytes, &s_eng_pending.ps_cb_off)) bytes = 0;
    s_eng_pending.ps_cb_bytes = bytes;
    if (bytes) {
        s_eng_last_ps_cb_off = s_eng_pending.ps_cb_off;
        s_eng_last_ps_cb_bytes = bytes;
    }
}""",
)


# Cache translated source only. Keep Metal's device-specific compilation intact.
replace(
    backend,
    "static id<MTLFunction> eng_function(const char* hlsl, int stage,",
    r"""#include <mach/mach_time.h>
extern void cellAudioHostStallBegin(void);
extern void cellAudioHostStallEnd(void);
extern int bakugan_ios_realtime_cutscene(void);

static void eng_compile_time(const char* kind, u64 start, int cached)
{
    static unsigned reports;
    mach_timebase_info_data_t tb;
    mach_timebase_info(&tb);
    double ms = (mach_absolute_time() - start) * (double)tb.numer / tb.denom / 1e6;
    if (ms >= 15 && reports < 100) {
        ++reports;
        fprintf(stderr, "[AV] compile=%s ms=%.2f cached=%d scene=%d\n",
                kind, ms, cached, bakugan_ios_realtime_cutscene());
    }
}

static NSURL* eng_cache_url(const char* stage, u64 hash)
{
    // Bump msl-v1 when translation options or the translator change.
    static NSURL* dir;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSFileManager* fm = NSFileManager.defaultManager;
        NSURL* base = [fm URLsForDirectory:NSCachesDirectory inDomains:NSUserDomainMask].firstObject;
        NSURL* path = [base URLByAppendingPathComponent:@"shadercache/msl-v1" isDirectory:YES];
        if (path && [fm createDirectoryAtURL:path withIntermediateDirectories:YES
                                  attributes:nil error:NULL]) dir = path;
    });
    return [dir URLByAppendingPathComponent:
            [NSString stringWithFormat:@"%s_%016llx.msl", stage, (unsigned long long)hash]];
}

static id<MTLFunction> eng_function(const char* hlsl, int stage,""",
)
replace(
    backend,
    """    dump_shader(name, hlsl);
    if (rsx_hlsl_to_msl(hlsl, stage, s_msl, sizeof s_msl, s_log, sizeof s_log) != 0) {""",
    """    const u64 started = mach_absolute_time();
    dump_shader(name, hlsl);
    NSURL* url = eng_cache_url(what, hash);
    NSData* src = url ? [NSData dataWithContentsOfURL:url] : nil;
    if (src.length && src.length < sizeof s_msl && !memchr(src.bytes, 0, src.length)) {
        memcpy(s_msl, src.bytes, src.length);
        s_msl[src.length] = 0;
        if ([NSString stringWithUTF8String:s_msl])
            fn = compile_guest_function(s_msl, name);
    }
    const int cached = fn != nil;
    if (!fn && rsx_hlsl_to_msl(hlsl, stage, s_msl, sizeof s_msl, s_log, sizeof s_log) != 0) {""",
)
replace(
    backend,
    """        fn = compile_guest_function(s_msl, name);
    }
    s_eng_func[s_eng_func_count].hash = hash;""",
    """        if (!fn) {
            fn = compile_guest_function(s_msl, name);
            if (fn && url)
                [[NSData dataWithBytes:s_msl length:strlen(s_msl)] writeToURL:url atomically:YES];
        }
    }
    eng_compile_time(what, started, cached);
    s_eng_func[s_eng_func_count].hash = hash;""",
)

# A single interval covers VS + FS + PSO, including all failure returns.
signature = """static u32 eng_pipeline_create(void* user, const char* vs_hlsl, const char* ps_hlsl,
                               const rsx_be_render_state* rs,
                               const rsx_vertex_layout_plan* layout,
                               u32 vertex_stride, rsx_be_format rt_fmt,
                               u32 rt_count)"""
build_signature = signature.replace("eng_pipeline_create", "eng_pipeline_build")
replace(
    backend,
    signature,
    build_signature + ";\n\n" + signature + """
{
    const int scene = bakugan_ios_realtime_cutscene();
    if (scene) cellAudioHostStallBegin();
    const u64 started = mach_absolute_time();
    const u32 result = eng_pipeline_build(user, vs_hlsl, ps_hlsl, rs, layout,
                                          vertex_stride, rt_fmt, rt_count);
    if (scene) cellAudioHostStallEnd();
    eng_compile_time("pipeline_total", started, -1);
    return result;
}

""" + build_signature,
)


# Only these two PAL MultiStream loops retry RCHCNT until a command arrives.
# Other RCHCNT callers use a zero result to do work and must never park.
channels = root / "runtime/spu/spu_channels.c"
replace(
    channels,
    "        return (uint32_t)ctx->rcv_evt_n + ctx->ch_in_mbox.count;           /* readable */",
    """        if (ctx->spu_group_id && ctx->image_id == 1 &&
            (ctx->pc == 0x1764 || ctx->pc == 0x112E0) && !spu_ch_ready(ctx, channel)) {
            AcquireSRWLockExclusive(&ctx->ch_wait_lock);
            if (!spu_ch_ready(ctx, channel))
                SleepConditionVariableSRW(&ctx->ch_wait_cv, &ctx->ch_wait_lock, 2, 0);
            ReleaseSRWLockExclusive(&ctx->ch_wait_lock);
        }
        return (uint32_t)ctx->rcv_evt_n + ctx->ch_in_mbox.count;           /* readable */""",
)
replace(
    root / "runtime/syscalls/lv2_register.c",
    """        spu_ch_wake(c);
        ctx->gpr[3] = 0;""",
    """        // Serialize notification with the inbox predicate check. Never
        // hold this lock while waiting for space in the hardware FIFO.
        const int audio_worker = c->image_id == 1;
        if (audio_worker) AcquireSRWLockExclusive(&c->ch_wait_lock);
        spu_ch_wake(c);
        if (audio_worker) ReleaseSRWLockExclusive(&c->ch_wait_lock);
        ctx->gpr[3] = 0;""",
)

# A dry reference queue alone does not mean the FIFO has work.
replace(
    gcm,
    """    if (dry) {
        HANDLE event = (HANDLE)cellGcm_fifo_kick_event();""",
    """    if (dry && cellGcm_fifo_has_commands()) {
        HANDLE event = (HANDLE)cellGcm_fifo_kick_event();""",
)


# Aquos uses WPOS to index the reflection surface. Metal already supplies
# reciprocal clip W. Do not touch the independent perspective-correct UV path.
replace(
    fp,
    "        if (persp && input_src >= 0x4 && input_src <= 0xD)",
    """        if (buffered && input_src == 0)
            snprintf(base, sizeof(base), "_rsx_wpos(input.position)");
        else if (persp && input_src >= 0x4 && input_src <= 0xD)""",
)
replace(
    fp,
    """    if (buffered) {
        char constants_decl[192];
        snprintf(
            constants_decl, sizeof(constants_decl),
            "cbuffer PSConstants : register(b1) {\\n"
            "    float4 fp_constants[%u];\\n"
            "    float4 fp_alpha;\\n"
            "};\\n",
            buffered_constant_count ? buffered_constant_count : 1u);
        out_puts(&p, constants_decl);
    }""",
    r"""    if (buffered) {
        char constants_decl[192];
        const int uses_wpos = strstr(o.p, "_rsx_wpos(") != NULL;
        snprintf(
            constants_decl, sizeof(constants_decl),
            "cbuffer PSConstants : register(b1) {\n"
            "    float4 fp_constants[%u];\n"
            "    float4 fp_alpha;\n%s"
            "};\n",
            buffered_constant_count ? buffered_constant_count : 1u,
            uses_wpos ? "    float4 fp_window;\n" : "");
        out_puts(&p, constants_decl);
        if (uses_wpos)
            out_puts(&p,
                "float4 _rsx_wpos(float4 pos) {\n"
                "    return float4(pos.x * fp_window.x + fp_window.w,\n"
                "                  pos.y * fp_window.y + fp_window.z, pos.zw);\n"
                "}\n");
    }""",
)
replace(
    engine_h,
    "typedef struct rsx_draw_backend {",
    """/* SET_SHADER_WINDOW changes between draws sharing a pipeline. The trailing
 * slot after fp_alpha carries X/Y raster scales, Y offset and pixel center. */
static inline void rsx_ios_window(u32 window, float gx_per_host, float gy_per_host, float* win)
{
    const int bottom = ((window >> 12) & 15u) == 1u;
    const float center = ((window >> 16) & 15u) == 1u ? -0.5f : 0.0f;
    win[0] = gx_per_host;
    win[1] = bottom ? -gy_per_host : gy_per_host;
    win[2] = (bottom ? (float)(window & 0xfffu) : 0.0f) + center;
    win[3] = center;
}

typedef struct rsx_draw_backend {""",
)
replace(
    engine,
    """    u8 fixed;
    u16 tex_used;           /* units the pixel program samples */""",
    """    u8 fixed;
    u8 uses_wpos;
    u16 tex_used;           /* units the pixel program samples */""",
)
replace(
    engine,
    """static u32 eng_pipeline_get(const rsx_vertex_layout_plan* layout,
                            const rsx_be_render_state* rs,
                            rsx_be_format rt_fmt, u32 rt_count, int* out_fixed,
                            u32* out_tex_used, u64* out_fp_hash)
{
    *out_fixed = 1;
    *out_tex_used = 0;
    *out_fp_hash = 0;""",
    """static u32 eng_pipeline_get(int fixed, const u8* vp_uc, u32 vp_instrs,
                            const u8* fp_uc, u32 fp_size,
                            const rsx_vertex_layout_plan* layout,
                            const rsx_be_render_state* rs,
                            rsx_be_format rt_fmt, u32 rt_count, int* out_fixed,
                            u32* out_tex_used, u64* out_fp_hash, int* out_uses_wpos)
{
    *out_fixed = 1;
    *out_tex_used = 0;
    *out_fp_hash = 0;
    *out_uses_wpos = 0;""",
)
replace(
    engine,
    """            *out_fp_hash = g.pipelines[i].fp_hash;
            return g.pipelines[i].handle;""",
    """            *out_fp_hash = g.pipelines[i].fp_hash;
            *out_uses_wpos = g.pipelines[i].uses_wpos;
            return g.pipelines[i].handle;""",
)
replace(
    engine,
    """    g.pipelines[g.n_pipelines].fixed = (u8)fixed;
    g.pipelines[g.n_pipelines].tex_used =""",
    """    g.pipelines[g.n_pipelines].fixed = (u8)fixed;
    g.pipelines[g.n_pipelines].uses_wpos =
        (u8)(!fixed && handle && strstr(s_ps_hlsl, "_rsx_wpos(") != NULL);
    *out_uses_wpos = g.pipelines[g.n_pipelines].uses_wpos;
    g.pipelines[g.n_pipelines].tex_used =""",
)
replace(
    engine,
    """    int pipeline_is_fixed = 1;
    u32 tex_used = 0;
    u64 fp_hash = 0;
    const u32 pipeline = eng_pipeline_get(&layout, &rs,
                                          eng_surface_format(sf.color_format),
                                          n_targets, &pipeline_is_fixed, &tex_used,
                                          &fp_hash);""",
    """    int pipeline_is_fixed = 1, uses_wpos = 0;
    u32 tex_used = 0;
    u64 fp_hash = 0;
    const u32 pipeline = eng_pipeline_get(prog_fixed, vp_uc, vp_instrs, fp_uc, fp_size,
                                          &layout, &rs,
                                          eng_surface_format(sf.color_format),
                                          n_targets, &pipeline_is_fixed, &tex_used,
                                          &fp_hash, &uses_wpos);""",
)
replace(
    engine,
    "    const u32 fp_bytes = (nslots + 1u) * 16u;",
    "    const u32 fp_bytes = (nslots + 2u) * 16u;",
)
replace(
    engine,
    "      alpha[1] = alpha[2] = alpha[3] = 0.0f; }",
    r"""      alpha[1] = alpha[2] = alpha[3] = 0.0f;
      const eng_surface* surface = &g.surfaces[target];
      const float sx = (surface->host_w && surface->w) ? (float)surface->w / (float)surface->host_w : 1.0f;
      const float sy = (surface->host_h && surface->h) ? (float)surface->h / (float)surface->host_h : 1.0f;
      rsx_ios_window(rsx_dsp_reg(&g.rsx, 0x1D88u),
                     sx / (float)sf.aa_sx, sy / (float)sf.aa_sy, alpha + 4);
      if (uses_wpos) {
          static int wpos_logs;
          if (PS3_LOG_FIRST(wpos_logs, 8)) {
              rsx_dsp_texture d0, d2, d3;
              rsx_dsp_get_texture(&g.rsx, 0, &d0);
              rsx_dsp_get_texture(&g.rsx, 2, &d2);
              rsx_dsp_get_texture(&g.rsx, 3, &d3);
              fprintf(stderr,
                      "[RSX wpos] fp=%016llx tgt=%08x %ux%u(host %ux%u) aa=%ux%u "
                      "win=%08x w=(%.4f,%.4f,%.2f,%.2f) tmask=%04x "
                      "t0=%08x/%ux%u t2=%08x/%ux%u t3=%08x/%ux%u\n",
                      (unsigned long long)fp_hash, surface->offset, surface->w, surface->h,
                      surface->host_w, surface->host_h, sf.aa_sx, sf.aa_sy,
                      rsx_dsp_reg(&g.rsx, 0x1D88u), alpha[4], alpha[5], alpha[6], alpha[7],
                      tex_mask,
                      (tex_mask & 1u) ? d0.offset : 0u, (tex_mask & 1u) ? d0.width : 0u, (tex_mask & 1u) ? d0.height : 0u,
                      (tex_mask & 4u) ? d2.offset : 0u, (tex_mask & 4u) ? d2.width : 0u, (tex_mask & 4u) ? d2.height : 0u,
                      (tex_mask & 8u) ? d3.offset : 0u, (tex_mask & 8u) ? d3.width : 0u, (tex_mask & 8u) ? d3.height : 0u);
          }
      } }""",
)
replace(
    backend,
    "    const u32 fp_len = (nslots + 1u) * 16u;",
    "    const u32 fp_len = (nslots + 2u) * 16u;",
)
replace(
    backend,
    "    alpha[1] = alpha[2] = alpha[3] = 0.0f;",
    """    alpha[1] = alpha[2] = alpha[3] = 0.0f;
    rsx_ios_window(st->shader_window, 1.0f, 1.0f, alpha + 4);""",
)

# Ordered feedback for the full linear RGBA8 pyramid seen in Aquos.
# Retain all layout checks. A backend without mip generation must still reject it.
replace(
    engine_h,
    "} rsx_draw_backend;",
    """    u32 (*color_mip_snapshot)(void* user, u32 surface, u32 levels);
} rsx_draw_backend;""",
)
replace(
    engine,
    "        t->cubemap || t->mipmaps > 1 || t->depth > 1 ||",
    """        t->cubemap || t->depth > 1 ||
        (t->mipmaps > 1 && (!g.be->color_mip_snapshot || base != 0x85u ||
            t->width != 512 || t->height != 512 || t->mipmaps != 10)) ||""",
)
replace(
    engine,
    "    u32 feedback[RSX_BE_MAX_COLOR_TARGETS] = {0};",
    "    u32 snapshots[2][RSX_BE_MAX_COLOR_TARGETS] = {{0}};",
)
replace(
    engine,
    """            if (!feedback[k]) {
                const u32 copy = g.be->color_snapshot(g.be->user, s->handle);""",
    r"""            const int mipped = t.mipmaps > 1 && samplers[u].mip_present && samplers[u].max_lod > 0;
            u32* feedback = snapshots[mipped];
            if (!feedback[k]) {
                const u32 copy = mipped
                    ? g.be->color_mip_snapshot(g.be->user, s->handle, t.mipmaps)
                    : g.be->color_snapshot(g.be->user, s->handle);
                if (copy && t.mipmaps > 1) {
                    static int reports;
                    if (PS3_LOG_FIRST(reports, 4))
                        fprintf(stderr, "[RSX feedback] unit=%u offset=%08x levels=%u max_lod=%.2f window=%08x\n",
                                u, t.offset, mipped ? t.mipmaps : 1u, samplers[u].max_lod,
                                rsx_dsp_reg(&g.rsx, 0x1D88u));
                }""",
)
replace(
    backend,
    "static u32 eng_color_snapshot(void* user, u32 surface)",
    "static u32 eng_color_mip_snapshot(void* user, u32 surface, u32 levels)",
)
replace(
    backend,
    """    td.usage = MTLTextureUsageShaderRead | MTLTextureUsagePixelFormatView;
    const u32 copy = eng_obj_add([s_dev newTextureWithDescriptor:td]);""",
    """    td.usage = MTLTextureUsageShaderRead | MTLTextureUsagePixelFormatView;
    td.mipmapLevelCount = levels;
    const u32 copy = eng_obj_add([s_dev newTextureWithDescriptor:td]);""",
)
replace(
    backend,
    "static u32 eng_depth_target_create(void* user, u32 w, u32 h)",
    """static u32 eng_color_snapshot(void* user, u32 surface)
{
    return eng_color_mip_snapshot(user, surface, 1);
}

static u32 eng_depth_target_create(void* user, u32 w, u32 h)""",
)
replace(
    backend,
    "\n                                  levels:NSMakeRange(0, 1)",
    "\n                                  levels:NSMakeRange(0, t.mipmapLevelCount)",
)
replace(
    backend,
    """              destinationOrigin:MTLOriginMake(0, 0, 0)];
            [copy endEncoding];""",
    """              destinationOrigin:MTLOriginMake(0, 0, 0)];
            if (dst.mipmapLevelCount > 1) [copy generateMipmapsForTexture:dst];
            [copy endEncoding];""",
)
replace(
    backend,
    "    .color_snapshot       = eng_color_snapshot,",
    """    .color_snapshot       = eng_color_snapshot,
    .color_mip_snapshot   = eng_color_mip_snapshot,""",
)

replace(backend, '#include "rsx_draw_engine.h"\n', "")
replace(
    backend,
    '#include "rsx_fp_decompiler.h"',
    '#include "rsx_fp_decompiler.h"\n#include "rsx_draw_engine.h"',
)

# Match Windows patch 0086 for MultiStream and the two DSP overlays only.
helpers = root / "runtime/spu/spu_helpers.h"
replace(
    helpers,
    """#if defined(__ARM_NEON) && !defined(SPU_SCALAR_HELPERS)
/* The same fast path four lanes at a time, as two f64x2 halves:""",
    """#if defined(SPU_FAST_FLOAT) && defined(__ARM_NEON) && !defined(SPU_SCALAR_HELPERS)
#include <arm_neon.h>
static inline float32x4_t spu_audio_load(u128 v)
{
    return vreinterpretq_f32_u32(vld1q_u32(v._u32));
}
static inline u128 spu_audio_store(float32x4_t v)
{
    u128 r;
    vst1q_u32(r._u32, vreinterpretq_u32_f32(v));
    return r;
}
static inline u128 spu_fa(u128 a, u128 b)
{
    return spu_audio_store(vaddq_f32(spu_audio_load(a), spu_audio_load(b)));
}
static inline u128 spu_fs(u128 a, u128 b)
{
    return spu_audio_store(vsubq_f32(spu_audio_load(a), spu_audio_load(b)));
}
static inline u128 spu_fm(u128 a, u128 b)
{
    return spu_audio_store(vmulq_f32(spu_audio_load(a), spu_audio_load(b)));
}
static inline u128 spu_fma(u128 a, u128 b, u128 c)  { return spu_fa(spu_fm(a, b), c); }
static inline u128 spu_fms(u128 a, u128 b, u128 c)  { return spu_fs(spu_fm(a, b), c); }
static inline u128 spu_fnms(u128 a, u128 b, u128 c) { return spu_fs(c, spu_fm(a, b)); }
#elif defined(__ARM_NEON) && !defined(SPU_SCALAR_HELPERS)
/* The same fast path four lanes at a time, as two f64x2 halves:""",
)
replace(
    helpers,
    """#if defined(SPU_FAST_FLOAT) && (defined(__SSE2__) || defined(_M_X64)) && !defined(SPU_SCALAR_HELPERS)
    if ((i8 & 0xFF) == 155) {""",
    """#if defined(SPU_FAST_FLOAT) && defined(__ARM_NEON) && !defined(SPU_SCALAR_HELPERS)
    if ((i8 & 0xFF) == 155)
        return spu_audio_store(vcvtq_f32_s32(vld1q_s32(a._s32)));
#elif defined(SPU_FAST_FLOAT) && (defined(__SSE2__) || defined(_M_X64)) && !defined(SPU_SCALAR_HELPERS)
    if ((i8 & 0xFF) == 155) {""",
)

# Local store is big-endian per 32-bit lane. A single REV32 preserves lane order.
context = root / "runtime/spu/spu_context.h"
replace(context, "#include <tmmintrin.h>", """#include <tmmintrin.h>
#elif defined(__ARM_NEON)
#include <arm_neon.h>""")
replace(context, """#elif SPU_LS_FASTT
    uint32_t w0, w1, w2, w3;""", """#elif defined(__ARM_NEON)
    vst1q_u8(v._u8, vrev32q_u8(vld1q_u8(p)));
#elif SPU_LS_FAST
    uint32_t w0, w1, w2, w3;""")
replace(context, """#elif SPU_LS_FASTT
    uint32_t w0 = SPU_BSWAP32""", """#elif defined(__ARM_NEON)
    vst1q_u8(p, vrev32q_u8(vld1q_u8(val._u8)));
#elif SPU_LS_FAST
    uint32_t w0 = SPU_BSWAP32""")


# Avoid touching every destination page twice for normal ROMFS reads. The
# anonymous main RAM window is already writable in POSIX vm_init.
replace(
    ppu_fs,
    "static void cellFsRead(ppu_context* ctx)",
    """#if defined(__APPLE__)
static ssize_t romfs_read_guest(const RomfsFileSlot& file, uint64_t pos,
                                uint32_t buf, uint64_t requested)
{
    if (!requested || pos >= file.size) return 0;
    const uint64_t limit = ppu_vm_size ? ppu_vm_size : (1ull << 32);
    if (!vm_base || buf >= limit) return -1;
    uint64_t bytes = file.size - pos;
    if (bytes > requested) bytes = requested;
    if (bytes > limit - buf) bytes = limit - buf;

    // runtime/memory/vm.h maps [0x10000, 0x10010000) read/write at boot.
    // Other segments still need the user-mode fault handler before kernel I/O.
    if (buf < 0x10000u || buf + bytes > 0x10010000ull)
        fs_prefault(buf, bytes);
    return bakugan_ios_romfs_pread(file.off, file.size, pos, vm_base + buf, (size_t)bytes);
}
#endif

static void cellFsRead(ppu_context* ctx)""",
)

# replaceRegion consumes the bytes before returning. Never give an in-flight
# GPU command a pointer into mutable guest RAM. Preserve every face and mip.
replace(
    engine,
    """            const rsx_tex_layout* tl = &lv[m].tl;
            if (!eng_staging_reserve(tl->dst_row_bytes * tl->rows)) {""",
    """            const rsx_tex_layout* tl = &lv[m].tl;
            const int native_rows = tl->compressed || (!tl->swizzled &&
                (tl->fmt == RSX_TEXFMT_R8 || tl->fmt == RSX_TEXFMT_R8G8));
            if (native_rows && tl->row_bytes == tl->dst_row_bytes) {
                g.be->texture_upload(g.be->user, handle, f, m, lv[m].w, lv[m].h,
                                     face + lv[m].offset, tl->row_bytes, tl->rows);
                continue;
            }
            if (!eng_staging_reserve(tl->dst_row_bytes * tl->rows)) {""",
)

# ---------------------------------------------------------------------------
# Performance pass (1.0.10):
# 1. GPU-only NV3089 colour surface & Z24S8 pack24 blits (avoids drain CPU copies
#    and synchronous GPU readbacks in frame_clock).
# 2. Direct zero-copy vertex/index staging into shared Metal buffers + ARM64
#    NEON vertex decode in rsx_vertex_compact.c.
# 3. MTLStorageModePrivate render targets (hardware framebuffer compression) and
#    an owner-fenced snapshot pool for colour/depth snapshots.
# ---------------------------------------------------------------------------

replace(
    engine_h,
    """    u32 (*color_mip_snapshot)(void* user, u32 surface, u32 levels);
} rsx_draw_backend;""",
    """    u32 (*color_mip_snapshot)(void* user, u32 surface, u32 levels);
    int  (*surface_blit)(void* user, u32 src_surface,
                         float u0, float v0, float u1, float v1,
                         u32 dst_surface, u32 dx, u32 dy, u32 dw, u32 dh,
                         int linear, int overwrite);
    int  (*depth_pack24_blit)(void* user, u32 src_depth,
                              float u0, float v0, float u1, float v1,
                              u32 dst_surface, u32 dx, u32 dy, u32 dw, u32 dh,
                              int overwrite);
    void* (*stage_alloc)(void* user, u32 bytes, u32* out_off);
    void  (*draw_staged)(void* user, rsx_topology topology,
                         u32 vb_off, u32 vertex_count, u32 stride,
                         u32 ib_off, u32 index_count);
} rsx_draw_backend;""",
)

replace(
    engine_h,
    """void rsx_draw_engine_guest_read(u32 location, u32 offset, u32 pitch, u32 w, u32 h);
void rsx_draw_engine_guest_wrote(u32 location, u32 offset, u32 pitch, u32 w, u32 h);""",
    """void rsx_draw_engine_guest_read(u32 location, u32 offset, u32 pitch, u32 w, u32 h);
void rsx_draw_engine_guest_wrote(u32 location, u32 offset, u32 pitch, u32 w, u32 h);
int  rsx_draw_engine_blit(u32 src_loc, u32 src_off, u32 in_pitch,
                          u32 u0_124, u32 v0_124, u32 ds_dx, u32 dt_dy,
                          u32 dst_loc, u32 dst_off, u32 dst_pitch,
                          u32 out_x, u32 out_y, u32 out_w, u32 out_h,
                          u32 cx0, u32 cy0, u32 cx1, u32 cy1);""",
)

replace(
    engine,
    """    u32 snap_w, snap_h;
    u32 handle;
    u32 snapshot;          /* sampleable copy, or 0                        */
    int cleared;""",
    """    u32 snap_w, snap_h;
    u32 handle;
    u32 snapshot;          /* sampleable copy, or 0                        */
    u32 pack24_snap;       /* GPU Z24S8 -> A8R8G8B8 packed depth target    */
    u32 pack24_w, pack24_h;
    int pack24_valid;
    int cleared;""",
)

replace(
    engine,
    """    if (z->handle) g.be->depth_target_release(g.be->user, z->handle);
    if (z->snapshot) g.be->texture_release(g.be->user, z->snapshot);
    z->location = location; z->offset = offset;
    z->w = want_w; z->h = want_h; z->host_w = host_w; z->host_h = host_h;
    z->snap_w = 0; z->snap_h = 0;
    z->handle = handle;
    z->snapshot = 0;""",
    """    if (z->handle) g.be->depth_target_release(g.be->user, z->handle);
    if (z->snapshot) g.be->texture_release(g.be->user, z->snapshot);
    if (z->pack24_snap) g.be->texture_release(g.be->user, z->pack24_snap);
    z->location = location; z->offset = offset;
    z->w = want_w; z->h = want_h; z->host_w = host_w; z->host_h = host_h;
    z->snap_w = 0; z->snap_h = 0;
    z->handle = handle;
    z->snapshot = 0;
    z->pack24_snap = 0;
    z->pack24_w = 0;
    z->pack24_h = 0;
    z->pack24_valid = 0;""",
)

replace(
    engine,
    """    eng_zdepth* z = &g.zdepths[slot];
    z->depth_serial = ++g.write_serial;
    z->guest_dirty = 1;""",
    """    eng_zdepth* z = &g.zdepths[slot];
    z->depth_serial = ++g.write_serial;
    z->guest_dirty = 1;
    z->pack24_valid = 0;""",
)

replace(
    engine,
    """    for (u32 i = 0; i < g.n_zdepths; i++) {
        if (g.zdepths[i].snapshot) g.be->texture_release(g.be->user, g.zdepths[i].snapshot);
        if (g.zdepths[i].handle) g.be->depth_target_release(g.be->user, g.zdepths[i].handle);
    }""",
    """    for (u32 i = 0; i < g.n_zdepths; i++) {
        if (g.zdepths[i].snapshot) g.be->texture_release(g.be->user, g.zdepths[i].snapshot);
        if (g.zdepths[i].pack24_snap) g.be->texture_release(g.be->user, g.zdepths[i].pack24_snap);
        if (g.zdepths[i].handle) g.be->depth_target_release(g.be->user, g.zdepths[i].handle);
    }""",
)

replace(
    engine,
    """        if (zsrc >= 0) {
            /* DEPTH24_D8 keeps the backend's own snapshot when it has one;
             * anything else goes through guest memory. */
            if (base_fmt == RSX_TEX_FMT_DEPTH24_D8 && current_zslot != (u32)zsrc) {
                const u32 snap = eng_zdepth_snapshot((u32)zsrc, t.width, t.height);
                if (snap) {
                    samplers[u].min_linear = 0;
                    samplers[u].mag_linear = 0;
                    samplers[u].mip_linear = 0;
                    samplers[u].mip_present = 0;
                    eng_log_shadow_border(u, &t, samplers[u].border_color);
                    textures[u] = snap;
                    continue;
                }
            }
            if (eng_zdepth_to_guest((u32)zsrc)) {""",
    """        if (zsrc >= 0) {
            /* DEPTH24_D8 keeps the backend's own snapshot when it has one;
             * anything else goes through guest memory. */
            if (base_fmt == RSX_TEX_FMT_DEPTH24_D8 && current_zslot != (u32)zsrc) {
                const u32 snap = eng_zdepth_snapshot((u32)zsrc, t.width, t.height);
                if (snap) {
                    samplers[u].min_linear = 0;
                    samplers[u].mag_linear = 0;
                    samplers[u].mip_linear = 0;
                    samplers[u].mip_present = 0;
                    eng_log_shadow_border(u, &t, samplers[u].border_color);
                    textures[u] = snap;
                    continue;
                }
            }
            if (current_zslot != (u32)zsrc && base_fmt == RSX_TEX_FMT_A8R8G8B8 &&
                (t.format & 0x20u) && !t.cubemap && t.depth <= 1 &&
                !rsx_texture_argb_is_rgba() && g.be->depth_pack24_blit &&
                g.be->color_target_create) {
                eng_zdepth* z = &g.zdepths[zsrc];
                if (z->handle && z->had_write && z->zfmt != 1u) {
                    const u32 sw = (t.width && t.width < z->w) ? t.width : z->w;
                    const u32 sh = (t.height && t.height < z->h) ? t.height : z->h;
                    u32 host_sw = (z->host_w && z->w) ? (u32)((u64)sw * z->host_w / z->w) : sw;
                    u32 host_sh = (z->host_h && z->h) ? (u32)((u64)sh * z->host_h / z->h) : sh;
                    if (!host_sw) host_sw = 1u;
                    if (!host_sh) host_sh = 1u;
                    if (z->host_w && host_sw > z->host_w) host_sw = z->host_w;
                    if (z->host_h && host_sh > z->host_h) host_sh = z->host_h;
                    if (!z->pack24_snap || z->pack24_w != host_sw || z->pack24_h != host_sh) {
                        const u32 target_tex = g.be->color_target_create(
                            g.be->user, RSX_BE_FMT_R8G8B8A8, host_sw, host_sh, NULL, 0);
                        if (target_tex) {
                            if (z->pack24_snap)
                                g.be->texture_release(g.be->user, z->pack24_snap);
                            z->pack24_snap = target_tex;
                            z->pack24_w = host_sw;
                            z->pack24_h = host_sh;
                            z->pack24_valid = 0;
                        }
                    }
                    if (z->pack24_snap && z->pack24_w == host_sw && z->pack24_h == host_sh) {
                        if (!z->pack24_valid &&
                            g.be->depth_pack24_blit(
                                g.be->user, z->handle,
                                0.0f, 0.0f, (float)sw / (float)z->w, (float)sh / (float)z->h,
                                z->pack24_snap, 0u, 0u, host_sw, host_sh, 1)) {
                            z->pack24_valid = 1;
                        }
                        if (z->pack24_valid) {
                            const u32 view = g.be->surface_view
                                ? g.be->surface_view(g.be->user, z->pack24_snap,
                                                     t.remap & 0xFFFFu, t.format)
                                : 0;
                            samplers[u].min_linear = 0;
                            samplers[u].mag_linear = 0;
                            samplers[u].mip_linear = 0;
                            samplers[u].mip_present = 0;
                            textures[u] = view ? view : z->pack24_snap;
                            continue;
                        }
                    }
                }
            }
            if (eng_zdepth_to_guest((u32)zsrc)) {""",
)

replace(
    engine,
    """void rsx_draw_engine_guest_read(u32 location, u32 offset, u32 pitch, u32 w, u32 h)""",
    """int rsx_draw_engine_blit(u32 src_loc, u32 src_off, u32 in_pitch,
                         u32 u0_124, u32 v0_124, u32 ds_dx, u32 dt_dy,
                         u32 dst_loc, u32 dst_off, u32 dst_pitch,
                         u32 out_x, u32 out_y, u32 out_w, u32 out_h,
                         u32 cx0, u32 cy0, u32 cx1, u32 cy1)
{
    if (!g.ready || !g.be->surface_blit || dst_loc != RSX_LOCATION_LOCAL ||
        !in_pitch || !dst_pitch || !out_w || !out_h || !ds_dx || !dt_dy)
        return 0;

    const u32 x0 = out_x > cx0 ? out_x : cx0;
    const u32 y0 = out_y > cy0 ? out_y : cy0;
    const u32 x1 = ((u64)out_x + out_w < cx1) ? (out_x + out_w) : cx1;
    const u32 y1 = ((u64)out_y + out_h < cy1) ? (out_y + out_h) : cy1;
    if (x1 <= x0 || y1 <= y0) return 0;
    const u32 cw = x1 - x0;
    const u32 ch = y1 - y0;

    u32 base_xb = 0, base_y = 0;
    int is_depth_src = 0;
    u32 src_slot = eng_surface_at(src_loc, src_off, in_pitch, &base_xb, &base_y);
    u32 src_w = 0, src_h = 0, src_handle = 0;
    if (src_slot != ENG_INVALID) {
        const eng_surface* ss = &g.surfaces[src_slot];
        if (ss->fmt != RSX_BE_FMT_R8G8B8A8 || !ss->color_serial || (base_xb % 4u) != 0)
            src_slot = ENG_INVALID;
        else {
            src_w = ss->w;
            src_h = ss->h;
            src_handle = ss->handle;
        }
    }
    if (src_slot == ENG_INVALID && g.be->depth_pack24_blit && !rsx_texture_argb_is_rgba()) {
        for (u32 i = 0; i < g.n_zdepths; i++) {
            const eng_zdepth* z = &g.zdepths[i];
            if (!z->handle || !z->had_write || z->zfmt == 1u ||
                z->location != src_loc || z->pitch != in_pitch || src_off < z->offset)
                continue;
            const u32 d = src_off - z->offset;
            const u32 zy = d / in_pitch;
            const u32 zxb = d % in_pitch;
            if (zy >= z->h || zxb >= z->w * 4u || (zxb % 4u) != 0) continue;
            src_slot = i;
            is_depth_src = 1;
            base_xb = zxb;
            base_y = zy;
            src_w = z->w;
            src_h = z->h;
            src_handle = z->handle;
            break;
        }
    }
    if (!src_handle || !src_w || !src_h) return 0;

    const double step_x = (double)ds_dx / 1048576.0;
    const double step_y = (double)dt_dy / 1048576.0;
    const double su0 = (double)u0_124 / 16.0 + (double)(x0 - out_x) * step_x;
    const double sv0 = (double)v0_124 / 16.0 + (double)(y0 - out_y) * step_y;
    double edge_u0 = (double)(base_xb / 4u) + (u0_124 ? (su0 - 0.5 * step_x) : su0);
    double edge_v0 = (double)base_y + (v0_124 ? (sv0 - 0.5 * step_y) : sv0);
    double edge_u1 = edge_u0 + (double)cw * step_x;
    double edge_v1 = edge_v0 + (double)ch * step_y;
    if (edge_u0 < -0.5 || edge_v0 < -0.5 ||
        edge_u1 > (double)src_w + 0.5 || edge_v1 > (double)src_h + 0.5)
        return 0;
    if (edge_u0 < 0.0) edge_u0 = 0.0;
    if (edge_v0 < 0.0) edge_v0 = 0.0;
    if (edge_u1 > (double)src_w) edge_u1 = (double)src_w;
    if (edge_v1 > (double)src_h) edge_v1 = (double)src_h;
    if (edge_u1 <= edge_u0 || edge_v1 <= edge_v0) return 0;

    const float u0 = (float)(edge_u0 / (double)src_w);
    const float v0 = (float)(edge_v0 / (double)src_h);
    const float u1 = (float)(edge_u1 / (double)src_w);
    const float v1 = (float)(edge_v1 / (double)src_h);

    u32 d_xb = 0, d_y = 0;
    u32 dst_slot = eng_surface_at(dst_loc, dst_off + y0 * dst_pitch + x0 * 4u,
                                  dst_pitch, &d_xb, &d_y);
    if (dst_slot == ENG_INVALID) {
        if (x0 == 0 && y0 == 0 && dst_pitch >= cw * 4u && (dst_pitch % 4u) == 0 &&
            cw >= 64u && ch >= 64u) {
            const u32 pitch_w = dst_pitch / 4u;
            u32 create_w = 0;
            if (dst_pitch <= cw * 4u + 256u)
                create_w = cw;
            else if (pitch_w >= cw && pitch_w <= 4096u &&
                     edge_v0 <= 0.5 && edge_v1 >= (double)src_h - 0.5)
                create_w = pitch_w;
            if (create_w) {
                dst_slot = eng_surface_get(dst_loc, dst_off, create_w, ch,
                                           RSX_BE_FMT_R8G8B8A8, dst_pitch);
                if (dst_slot != ENG_INVALID) {
                    g.surfaces[dst_slot].pitch = dst_pitch;
                    d_xb = 0;
                    d_y = 0;
                }
            }
        }
        if (dst_slot == ENG_INVALID) return 0;
    }

    eng_surface* dst_s = &g.surfaces[dst_slot];
    if (dst_s->fmt != RSX_BE_FMT_R8G8B8A8 || (d_xb % 4u) != 0) return 0;
    const u32 gx = d_xb / 4u;
    const u32 gy = d_y;
    if (gx >= dst_s->w || gy >= dst_s->h) return 0;
    const u32 gw = (gx + cw <= dst_s->w) ? cw : (dst_s->w - gx);
    const u32 gh = (gy + ch <= dst_s->h) ? ch : (dst_s->h - gy);
    if (!gw || !gh) return 0;

    const u32 host_w = dst_s->host_w ? dst_s->host_w : dst_s->w;
    const u32 host_h = dst_s->host_h ? dst_s->host_h : dst_s->h;
    const u32 dx = (u32)((u64)gx * host_w / dst_s->w);
    const u32 dy = (u32)((u64)gy * host_h / dst_s->h);
    const u32 dx1 = (u32)(((u64)(gx + gw) * host_w + dst_s->w - 1u) / dst_s->w);
    const u32 dy1 = (u32)(((u64)(gy + gh) * host_h + dst_s->h - 1u) / dst_s->h);
    if (dx1 <= dx || dy1 <= dy) return 0;
    const u32 dw = dx1 - dx;
    const u32 dh = dy1 - dy;
    const int overwrite = (dx == 0 && dy == 0 && dw >= host_w && dh >= host_h);
    const int linear = (ds_dx != 0x100000u || dt_dy != 0x100000u);

    int ok = 0;
    if (is_depth_src) {
        ok = g.be->depth_pack24_blit(g.be->user, src_handle,
                                     u0, v0, u1, v1,
                                     dst_s->handle, dx, dy, dw, dh, overwrite);
    } else {
        u32 snap = 0;
        u32 eff_src = src_handle;
        if (src_slot == dst_slot) {
            if (!g.be->color_snapshot) return 0;
            snap = g.be->color_snapshot(g.be->user, src_handle);
            if (!snap) return 0;
            eff_src = snap;
        }
        ok = g.be->surface_blit(g.be->user, eff_src,
                                u0, v0, u1, v1,
                                dst_s->handle, dx, dy, dw, dh,
                                linear, overwrite);
        if (snap) g.be->texture_release(g.be->user, snap);
    }
    if (!ok) return 0;

    dst_s->color_serial = ++g.write_serial;
    dst_s->guest_dirty = 1;
    dst_s->guest_gen = g_guest_gen;
    {
        static int blit_logs;
        if (PS3_LOG_FIRST(blit_logs, 8))
            fprintf(stderr, "[RSX blit] %s %08x -> %08x %ux%u (host %ux%u) @ %u,%u\\n",
                    is_depth_src ? "z24->rgba" : "rgba", src_off, dst_off, gw, gh, dw, dh, gx, gy);
    }
    return 1;
}

void rsx_draw_engine_guest_read(u32 location, u32 offset, u32 pitch, u32 w, u32 h)""",
)

replace(
    engine,
    """    u8* rows = eng_coherence_buffer(n * bpp * h);
    if (!rows) return;
    g.be->submit_and_wait(g.be->user, RSX_BE_FLUSH_GUEST_REFERENCE);""",
    """    u8* rows = eng_coherence_buffer(n * bpp * h);
    if (!rows) return;
    {
        static int sync_gr;
        if (PS3_LOG_FIRST(sync_gr, 12))
            fprintf(stderr, "[RSX sync] guest_read %u:%08x(p%u) %ux%u <- surf %08x %ux%u fmt=%u\\n",
                    location, offset, pitch, w, h, s->offset, s->w, s->h, (u32)s->fmt);
    }
    g.be->submit_and_wait(g.be->user, RSX_BE_FLUSH_GUEST_REFERENCE);""",
)

replace(
    engine,
    """    g.be->submit_and_wait(g.be->user, RSX_BE_FLUSH_GUEST_REFERENCE);
    if (g.be->depth_readback(g.be->user, z->handle, 0, 0, w, h, s_depth_rows,""",
    """    {
        static int sync_zd;
        if (PS3_LOG_FIRST(sync_zd, 8))
            fprintf(stderr, "[RSX sync] zdepth %u:%08x(p%u) %ux%u zfmt=%u\\n",
                    z->location, z->offset, z->pitch, w, h, z->zfmt);
    }
    g.be->submit_and_wait(g.be->user, RSX_BE_FLUSH_GUEST_REFERENCE);
    if (g.be->depth_readback(g.be->user, z->handle, 0, 0, w, h, s_depth_rows,""",
)

replace(
    gcm,
    "        nv3089_engine_read(in_pitch, out_w, out_h);",
    """        {
            static int sync_309e;
            if (PS3_LOG_FIRST(sync_309e, 4))
                fprintf(stderr, "[RSX sync] nv309e src=%08x(p%u) -> dst=%08x %ux%u\\n",
                        src2, in_pitch, dst2, out_w, out_h);
        }
        nv3089_engine_read(in_pitch, out_w, out_h);""",
)

replace(
    gcm,
    "    if (bpp == 4) nv3089_engine_read(in_pitch, out_w, out_h);",
    """    if (bpp == 4 && rsx_draw_engine_enabled() &&
        rsx_draw_engine_blit(src_local ? RSX_LOCATION_LOCAL : RSX_LOCATION_MAIN,
                             s_nv3089.in_off, in_pitch, u0, v0, s_nv3089.ds_dx, s_nv3089.dt_dy,
                             dst_local ? RSX_LOCATION_LOCAL : RSX_LOCATION_MAIN,
                             s_gcm2d.dst_offset, dst_pitch, out_x, out_y, out_w, out_h,
                             cx0, cy0, cx1, cy1))
        return;
    if (bpp == 4) {
        static int sync_3089;
        if (PS3_LOG_FIRST(sync_3089, 8))
            fprintf(stderr, "[RSX sync] nv3089_fb src=%s:%08x(p%u) -> dst=%s:%08x(p%u) %ux%u step=%06x,%06x\\n",
                    src_local ? "L" : "M", s_nv3089.in_off, in_pitch,
                    dst_local ? "L" : "M", s_gcm2d.dst_offset, dst_pitch,
                    out_w, out_h, s_nv3089.ds_dx, s_nv3089.dt_dy);
        nv3089_engine_read(in_pitch, out_w, out_h);
    }""",
)

replace(
    backend,
    """    s_eng_fxaa_pso = nil;
    s_eng_fxaa_tex = nil;""",
    """    s_eng_fxaa_pso = nil;
    s_eng_fxaa_tex = nil;
    s_eng_scale_pso = nil;
    s_eng_scale_pso_fmt = MTLPixelFormatInvalid;
    s_eng_scale_rt = nil;
    s_eng_readback_buf = nil;
#if TARGET_OS_IPHONE
    s_eng_mfx = nil;
    s_eng_mfx_out = nil;
    s_eng_mfx_fmt = MTLPixelFormatInvalid;
#endif""",
)

replace(
    engine,
    """static void dc_fetch(const rsx_vertex_layout_plan* layout, int allow_remap)
{
    if (dc.n_immediate) {
        dc.n_source_refs = dc.n_immediate;
        if (!dc_reserve_verts((u64)dc.n_immediate * layout->stride)) {
            dc.fetch_ok = 0;
            return;
        }
        for (u32 v = 0; v < dc.n_immediate; v++)
            for (u32 slot = 0; slot < layout->count; slot++)
                memcpy(dc.verts + (u64)v * layout->stride + slot * 16u,
                       dc.immediate[v][layout->attrs[slot]], 16u);
        dc.n_verts = dc.n_immediate;
        return;
    }""",
    """static void dc_prepare_refs(const rsx_vertex_layout_plan* layout, int allow_remap)
{
    if (dc.n_immediate) {
        dc.n_source_refs = dc.n_immediate;
        dc.n_verts = dc.n_immediate;
        return;
    }""",
)

replace(
    engine,
    """    for (u32 b = 0; b < dc.n_arr && dc.fetch_ok; b++)
        for (u32 i = 0; i < dc.arr[b].count && dc.fetch_ok; i++)
            if (!dc_push_ref(dc.arr[b].first + i, 0)) dc.fetch_ok = 0;""",
    """    for (u32 b = 0; b < dc.n_arr && dc.fetch_ok; b++) {
        const u32 first = dc.arr[b].first, count = dc.arr[b].count;
        if (!dc_reserve_refs(dc.n_refs + count)) {
            dc.fetch_ok = 0;
            break;
        }
        rsx_vertex_ref* dst_refs = dc.refs + dc.n_refs;
        for (u32 i = 0; i < count; i++) {
            dst_refs[i].vertex_id = first + i;
            dst_refs[i].base_index = 0;
        }
        dc.n_refs += count;
    }""",
)

replace(
    engine,
    """    rsx_vertex_fetch_plan_prepare(&dc.fetch_plan, dc.refs, dc.n_refs);
    if (!dc_reserve_verts((u64)dc.n_refs * layout->stride)) {
        dc.fetch_ok = 0;
        return;
    }
    if (dc.n_refs && !rsx_vertex_fetch_batch(&dc.fetch_plan, dc.refs, dc.n_refs, dc.verts)) {
        dc.fetch_ok = 0;
        return;
    }
    dc.n_verts = dc.n_refs;
}""",
    """    rsx_vertex_fetch_plan_prepare(&dc.fetch_plan, dc.refs, dc.n_refs);
    dc.n_verts = dc.n_refs;
}

static int dc_decode_verts(const rsx_vertex_layout_plan* layout, u8* dst)
{
    if (dc.n_immediate) {
        for (u32 v = 0; v < dc.n_immediate; v++)
            for (u32 slot = 0; slot < layout->count; slot++)
                memcpy(dst + (u64)v * layout->stride + slot * 16u,
                       dc.immediate[v][layout->attrs[slot]], 16u);
        return 1;
    }
    if (!dc.n_refs)
        return 1;
    return rsx_vertex_fetch_batch(&dc.fetch_plan, dc.refs, dc.n_refs, dst);
}""",
)

replace(
    engine,
    """    rsx_vertex_layout_plan layout;
    eng_vertex_layout(&layout);
    dc_fetch(&layout, rebuild);
    if (!dc.n_verts || !dc.fetch_ok) return;""",
    """    rsx_vertex_layout_plan layout;
    eng_vertex_layout(&layout);
    dc_prepare_refs(&layout, rebuild);
    if (!dc.n_verts || !dc.fetch_ok) return;""",
)

replace(
    engine,
    """    const u32 vtex_mask = sink_bind_vertex_textures(eng_vtex_mask(), vtextures,
                                                    vsamplers);

    if (indexed) {
        if (!dc_reserve_indices(n_draw)) return;
        rsx_draw_engine_write_topology_indices(
            prim, dc.n_source_refs, dc.cuts, dc.n_cuts,
            dc.refs_remapped ? dc.ref_remap.occurrence_to_unique : NULL,
            g.indices);
    }""",
    """    const u32 vtex_mask = sink_bind_vertex_textures(eng_vtex_mask(), vtextures,
                                                    vsamplers);""",
)

replace(
    engine,
    """    const u32 uploaded = indexed ? dc.n_verts : n_draw;
    g.be->draw(g.be->user, topology, dc.verts, uploaded, layout.stride,
               indexed ? g.indices : NULL, indexed ? n_draw : 0);""",
    """    const u32 uploaded = indexed ? dc.n_verts : n_draw;
    const u64 vb_bytes64 = (u64)dc.n_verts * layout.stride;
    const u64 vb_aligned64 = (vb_bytes64 + 255ull) & ~255ull;
    const u64 ib_bytes64 = indexed ? ((u64)n_draw * (u64)sizeof(u32)) : 0ull;
    u8* staged = NULL;
    u32 vb_off = 0;
    if (g.be->stage_alloc && g.be->draw_staged && vb_aligned64 + ib_bytes64 <= 0xFFFFFFFFull)
        staged = (u8*)g.be->stage_alloc(g.be->user, (u32)(vb_aligned64 + ib_bytes64), &vb_off);
    if (staged) {
        if (!dc_decode_verts(&layout, staged)) return;
        if (indexed) {
            rsx_draw_engine_write_topology_indices(
                prim, dc.n_source_refs, dc.cuts, dc.n_cuts,
                dc.refs_remapped ? dc.ref_remap.occurrence_to_unique : NULL,
                (u32*)(staged + vb_aligned64));
        }
        g.be->draw_staged(g.be->user, topology, vb_off, uploaded, layout.stride,
                          indexed ? (vb_off + (u32)vb_aligned64) : 0u, indexed ? n_draw : 0u);
    } else {
        if (!dc_reserve_verts(vb_bytes64) || !dc_decode_verts(&layout, dc.verts))
            return;
        if (indexed) {
            if (!dc_reserve_indices(n_draw)) return;
            rsx_draw_engine_write_topology_indices(
                prim, dc.n_source_refs, dc.cuts, dc.n_cuts,
                dc.refs_remapped ? dc.ref_remap.occurrence_to_unique : NULL,
                g.indices);
        }
        g.be->draw(g.be->user, topology, dc.verts, uploaded, layout.stride,
                   indexed ? g.indices : NULL, indexed ? n_draw : 0);
    }""",
)

# Metal backend: private RTs, owner-fenced snapshot pool, GPU blits, direct staging
replace(
    backend,
    """typedef enum {
    ENG_REC_DRAW, ENG_REC_CLEAR_COLOR, ENG_REC_CLEAR_DS, ENG_REC_DEPTH_RESOLVE,
    ENG_REC_COLOR_SNAPSHOT
} EngRecKind;""",
    """typedef enum {
    ENG_REC_DRAW, ENG_REC_CLEAR_COLOR, ENG_REC_CLEAR_DS, ENG_REC_DEPTH_RESOLVE,
    ENG_REC_COLOR_SNAPSHOT, ENG_REC_SURFACE_BLIT, ENG_REC_DEPTH_PACK24
} EngRecKind;""",
)

replace(
    backend,
    """    float clear_depth;
    u8    clear_stencil;
    u32   resolve_dst;          /* snapshot/resolve destination texture */
} EngRecord;""",
    """    float clear_depth;
    u8    clear_stencil;
    u32   resolve_dst;          /* snapshot/resolve destination texture */
    float blit_uv[4];
    u32   blit_dst_rect[4];
    u8    blit_linear;
    u8    blit_overwrite;
} EngRecord;""",
)

replace(
    backend,
    """static id<MTLRenderPipelineState> s_eng_blit_pso;
static MTLPixelFormat             s_eng_blit_pso_fmt;
static id<MTLRenderPipelineState> s_eng_depth_pso;""",
    """static id<MTLRenderPipelineState> s_eng_blit_pso;
static MTLPixelFormat             s_eng_blit_pso_fmt;
static id<MTLRenderPipelineState> s_eng_depth_pso;
static id<MTLRenderPipelineState> s_eng_rect_blit_pso;
static MTLPixelFormat             s_eng_rect_blit_pso_fmt;
static id<MTLRenderPipelineState> s_eng_depth_pack24_pso;
static MTLPixelFormat             s_eng_depth_pack24_pso_fmt;

#if TARGET_OS_IPHONE
static u32 s_ios_sync_flushes;
static u32 s_ios_gpu_blits;
#endif

#define ENG_SNAP_POOL 24
typedef struct {
    id<MTLTexture> tex;
    id<MTLCommandBuffer> owner;
    MTLPixelFormat fmt;
    u32 w, h, mips;
    MTLTextureUsage usage;
    u8 in_use;
} EngSnapSlot;
static EngSnapSlot s_eng_snap_pool[ENG_SNAP_POOL];""",
)

replace(
    backend,
    r'''"fragment float eng_depth_fs(BOut i [[stage_in]],\n"
"                            depth2d<float> src [[texture(0)]]) {\n"
"    uint2 p = uint2(i.pos.xy);\n"
"    p.x = min(p.x, src.get_width() - 1u);\n"
"    p.y = min(p.y, src.get_height() - 1u);\n"
"    return src.read(p);\n"
"}\n";''',
    r'''"fragment float eng_depth_fs(BOut i [[stage_in]],\n"
"                            depth2d<float> src [[texture(0)]]) {\n"
"    uint2 p = uint2(i.pos.xy);\n"
"    p.x = min(p.x, src.get_width() - 1u);\n"
"    p.y = min(p.y, src.get_height() - 1u);\n"
"    return src.read(p);\n"
"}\n"
"vertex BOut eng_rect_blit_vs(uint vid [[vertex_id]],\n"
"                             constant float4& uv [[buffer(0)]]) {\n"
"    float2 p = float2((vid << 1) & 2, vid & 2);\n"
"    BOut o;\n"
"    o.pos = float4(p * 2.0 - 1.0, 0.0, 1.0);\n"
"    float2 t = float2(p.x, 1.0 - p.y);\n"
"    o.uv = mix(uv.xy, uv.zw, t);\n"
"    return o;\n"
"}\n"
"fragment float4 eng_depth_pack24_fs(BOut i [[stage_in]],\n"
"                                    depth2d<float> src [[texture(0)]],\n"
"                                    sampler s [[sampler(0)]]) {\n"
"    float d = src.sample(s, i.uv);\n"
"    uint v = uint(clamp(d, 0.0, 1.0) * 16777215.0 + 0.5);\n"
"    return float4(float((v >> 8) & 255u) / 255.0,\n"
"                  float(v & 255u) / 255.0,\n"
"                  0.0,\n"
"                  float((v >> 16) & 255u) / 255.0);\n"
"}\n";

static id<MTLTexture> eng_snap_pool_acquire(MTLPixelFormat fmt, u32 w, u32 h, u32 mips,
                                            MTLTextureUsage usage)
{
    int idle_slot = -1;
    int free_slot = -1;
    for (int i = 0; i < ENG_SNAP_POOL; ++i) {
        EngSnapSlot* e = &s_eng_snap_pool[i];
        if (!e->tex) {
            if (free_slot < 0) free_slot = i;
            continue;
        }
        if (e->in_use) continue;
        if (e->owner && e->owner.status < MTLCommandBufferStatusCompleted) continue;
        if (idle_slot < 0) idle_slot = i;
        if (e->fmt == fmt && e->w == w && e->h == h && e->mips == mips && e->usage == usage) {
            e->in_use = 1;
            return e->tex;
        }
    }
    MTLTextureDescriptor* td =
        [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:fmt
                                                           width:w height:h mipmapped:NO];
    td.storageMode = MTLStorageModePrivate;
    td.usage = usage;
    td.mipmapLevelCount = mips ? mips : 1u;
    id<MTLTexture> tex = [s_dev newTextureWithDescriptor:td];
    if (!tex) return nil;
    int slot = free_slot >= 0 ? free_slot : idle_slot;
    if (slot >= 0) {
        EngSnapSlot* e = &s_eng_snap_pool[slot];
        e->tex = tex;
        e->owner = nil;
        e->fmt = fmt;
        e->w = w;
        e->h = h;
        e->mips = td.mipmapLevelCount;
        e->usage = usage;
        e->in_use = 1;
    }
    return tex;
}

static void eng_snap_pool_mark_retired(id<MTLTexture> tex)
{
    if (!tex) return;
    for (int i = 0; i < ENG_SNAP_POOL; ++i) {
        if (s_eng_snap_pool[i].tex == tex) {
            s_eng_snap_pool[i].in_use = 0;
            return;
        }
    }
}

static void eng_snap_pool_stamp_cb(id<MTLCommandBuffer> cb)
{
    if (!cb) return;
    for (int i = 0; i < ENG_SNAP_POOL; ++i) {
        if (s_eng_snap_pool[i].in_use)
            s_eng_snap_pool[i].owner = cb;
    }
}''',
)

replace(
    backend,
    """    for (u32 i = 0; i < s_eng_obj_count; ++i) {
        if (!s_eng_obj_retired[i]) continue;
        s_eng_obj_retired[i] = 0;
        s_eng_obj[i] = nil;
        s_eng_obj_free[s_eng_obj_free_count++] = i;
    }""",
    """    for (u32 i = 0; i < s_eng_obj_count; ++i) {
        if (!s_eng_obj_retired[i]) continue;
        s_eng_obj_retired[i] = 0;
        eng_snap_pool_mark_retired(s_eng_obj[i]);
        s_eng_obj[i] = nil;
        s_eng_obj_free[s_eng_obj_free_count++] = i;
    }""",
)

replace(
    backend,
    """    s_eng_blit_pso = nil;
    s_eng_depth_pso = nil;""",
    """    for (int i = 0; i < ENG_SNAP_POOL; ++i) {
        s_eng_snap_pool[i].tex = nil;
        s_eng_snap_pool[i].owner = nil;
        s_eng_snap_pool[i].in_use = 0;
    }
    s_eng_blit_pso = nil;
    s_eng_depth_pso = nil;
    s_eng_rect_blit_pso = nil;
    s_eng_rect_blit_pso_fmt = MTLPixelFormatInvalid;
    s_eng_depth_pack24_pso = nil;
    s_eng_depth_pack24_pso_fmt = MTLPixelFormatInvalid;""",
)

replace(
    backend,
    """    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead |
               MTLTextureUsagePixelFormatView;
    id<MTLTexture> t = [s_dev newTextureWithDescriptor:td];""",
    """    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead |
               MTLTextureUsagePixelFormatView;
    td.storageMode = (seed && seed_row_bytes) ? MTLStorageModeShared : MTLStorageModePrivate;
    id<MTLTexture> t = [s_dev newTextureWithDescriptor:td];""",
)

replace(
    backend,
    """    MTLTextureDescriptor* td =
        [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:[src pixelFormat]
                         width:[src width] height:[src height] mipmapped:NO];
    td.storageMode = MTLStorageModePrivate;
    td.usage = MTLTextureUsageShaderRead | MTLTextureUsagePixelFormatView;
    td.mipmapLevelCount = levels;
    const u32 copy = eng_obj_add([s_dev newTextureWithDescriptor:td]);""",
    """    id<MTLTexture> tex = eng_snap_pool_acquire(
        [src pixelFormat], (u32)[src width], (u32)[src height], levels,
        MTLTextureUsageShaderRead | MTLTextureUsagePixelFormatView);
    const u32 copy = eng_obj_add(tex);""",
)

replace(
    backend,
    """    MTLTextureDescriptor* td =
        [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatR32Float
                                                           width:w height:h
                                                       mipmapped:NO];
    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    const u32 dst = eng_obj_add([s_dev newTextureWithDescriptor:td]);""",
    """    id<MTLTexture> tex = eng_snap_pool_acquire(
        MTLPixelFormatR32Float, w, h, 1u,
        MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead);
    const u32 dst = eng_obj_add(tex);""",
)

replace(
    backend,
    """static void eng_draw(void* user, rsx_topology topology, const void* vertices,
                     u32 vertex_count, u32 stride, const u32* indices,
                     u32 index_count)""",
    """static void* eng_stage_alloc(void* user, u32 bytes, u32* out_off)
{
    (void)user;
    if (!bytes) { if (out_off) *out_off = 0; return s_eng_stage; }
    const u32 start = (s_eng_stage_used + ENG_ALIGN - 1u) & ~(ENG_ALIGN - 1u);
    if ((u64)start + bytes > ENG_STAGE_MAX)
        return NULL;
    if (!eng_stage_reserve(bytes, out_off))
        return NULL;
    return s_eng_stage + *out_off;
}

static void eng_draw_staged(void* user, rsx_topology topology,
                            u32 vb_off, u32 vertex_count, u32 stride,
                            u32 ib_off, u32 index_count)
{
    (void)user;
    if (!vertex_count || !stride) return;
    if (s_eng_rec_count >= ENG_MAX_RECORDS) { s_eng_dropped++; return; }
    EngRecord* r = &s_eng_rec[s_eng_rec_count++];
    *r = s_eng_pending;
    r->kind         = ENG_REC_DRAW;
    r->topology     = topo_to_metal(topology);
    r->vb_off       = vb_off;
    r->stride       = stride;
    r->vertex_count = vertex_count;
    r->ib_off       = ib_off;
    r->index_count  = index_count;
}

static int eng_surface_blit(void* user, u32 src_surface,
                            float u0, float v0, float u1, float v1,
                            u32 dst_surface, u32 dx, u32 dy, u32 dw, u32 dh,
                            int linear, int overwrite)
{
    (void)user;
    if (!dw || !dh || !eng_obj(src_surface) || !eng_obj(dst_surface)) return 0;
    if (s_eng_rec_count >= ENG_MAX_RECORDS) { s_eng_dropped++; return 0; }
    EngRecord* r = &s_eng_rec[s_eng_rec_count++];
    memset(r, 0, sizeof *r);
    r->kind = ENG_REC_SURFACE_BLIT;
    r->rt[0] = dst_surface;
    r->nrt = 1;
    r->resolve_dst = src_surface;
    r->blit_uv[0] = u0; r->blit_uv[1] = v0; r->blit_uv[2] = u1; r->blit_uv[3] = v1;
    r->blit_dst_rect[0] = dx; r->blit_dst_rect[1] = dy;
    r->blit_dst_rect[2] = dw; r->blit_dst_rect[3] = dh;
    r->blit_linear = (u8)(linear != 0);
    r->blit_overwrite = (u8)(overwrite != 0);
#if TARGET_OS_IPHONE
    __atomic_fetch_add(&s_ios_gpu_blits, 1u, __ATOMIC_RELAXED);
#endif
    return 1;
}

static int eng_depth_pack24_blit(void* user, u32 src_depth,
                                 float u0, float v0, float u1, float v1,
                                 u32 dst_surface, u32 dx, u32 dy, u32 dw, u32 dh,
                                 int overwrite)
{
    (void)user;
    if (!dw || !dh || !eng_obj(src_depth) || !eng_obj(dst_surface)) return 0;
    if (s_eng_rec_count >= ENG_MAX_RECORDS) { s_eng_dropped++; return 0; }
    EngRecord* r = &s_eng_rec[s_eng_rec_count++];
    memset(r, 0, sizeof *r);
    r->kind = ENG_REC_DEPTH_PACK24;
    r->rt[0] = dst_surface;
    r->nrt = 1;
    r->depth = src_depth;
    r->blit_uv[0] = u0; r->blit_uv[1] = v0; r->blit_uv[2] = u1; r->blit_uv[3] = v1;
    r->blit_dst_rect[0] = dx; r->blit_dst_rect[1] = dy;
    r->blit_dst_rect[2] = dw; r->blit_dst_rect[3] = dh;
    r->blit_overwrite = (u8)(overwrite != 0);
#if TARGET_OS_IPHONE
    __atomic_fetch_add(&s_ios_gpu_blits, 1u, __ATOMIC_RELAXED);
#endif
    return 1;
}

static void eng_draw(void* user, rsx_topology topology, const void* vertices,
                     u32 vertex_count, u32 stride, const u32* indices,
                     u32 index_count)""",
)

replace(
    backend,
    """        if (s_eng_rec[i].kind == ENG_REC_DEPTH_RESOLVE) {""",
    """        if (s_eng_rec[i].kind == ENG_REC_SURFACE_BLIT ||
            s_eng_rec[i].kind == ENG_REC_DEPTH_PACK24) {
            const EngRecord* r = &s_eng_rec[i++];
            const int is_depth = (r->kind == ENG_REC_DEPTH_PACK24);
            id<MTLTexture> src = eng_obj(is_depth ? r->depth : r->resolve_dst);
            id<MTLTexture> dst = eng_obj(r->rt[0]);
            if (!src || !dst || !s_eng_helper_lib) { s_eng_encoding_failed = 1; continue; }
            const MTLPixelFormat fmt = [dst pixelFormat];
            id<MTLRenderPipelineState> pso = nil;
            if (is_depth) {
                if (!s_eng_depth_pack24_pso || s_eng_depth_pack24_pso_fmt != fmt) {
                    MTLRenderPipelineDescriptor* pd = [MTLRenderPipelineDescriptor new];
                    pd.vertexFunction = [s_eng_helper_lib newFunctionWithName:@"eng_rect_blit_vs"];
                    pd.fragmentFunction = [s_eng_helper_lib newFunctionWithName:@"eng_depth_pack24_fs"];
                    pd.colorAttachments[0].pixelFormat = fmt;
                    NSError* err = nil;
                    s_eng_depth_pack24_pso = [s_dev newRenderPipelineStateWithDescriptor:pd error:&err];
                    s_eng_depth_pack24_pso_fmt = s_eng_depth_pack24_pso ? fmt : MTLPixelFormatInvalid;
                }
                pso = s_eng_depth_pack24_pso;
            } else {
                if (!s_eng_rect_blit_pso || s_eng_rect_blit_pso_fmt != fmt) {
                    MTLRenderPipelineDescriptor* pd = [MTLRenderPipelineDescriptor new];
                    pd.vertexFunction = [s_eng_helper_lib newFunctionWithName:@"eng_rect_blit_vs"];
                    pd.fragmentFunction = [s_eng_helper_lib newFunctionWithName:@"eng_blit_fs"];
                    pd.colorAttachments[0].pixelFormat = fmt;
                    NSError* err = nil;
                    s_eng_rect_blit_pso = [s_dev newRenderPipelineStateWithDescriptor:pd error:&err];
                    s_eng_rect_blit_pso_fmt = s_eng_rect_blit_pso ? fmt : MTLPixelFormatInvalid;
                }
                pso = s_eng_rect_blit_pso;
            }
            if (!pso) { s_eng_encoding_failed = 1; continue; }
            const NSUInteger tw = [dst width], th = [dst height];
            NSUInteger dx = r->blit_dst_rect[0], dy = r->blit_dst_rect[1];
            NSUInteger dw = r->blit_dst_rect[2], dh = r->blit_dst_rect[3];
            if (dx >= tw || dy >= th) continue;
            if (dx + dw > tw) dw = tw - dx;
            if (dy + dh > th) dh = th - dy;
            if (!dw || !dh) continue;
            MTLRenderPassDescriptor* rp = [MTLRenderPassDescriptor renderPassDescriptor];
            rp.colorAttachments[0].texture     = dst;
            rp.colorAttachments[0].loadAction  = r->blit_overwrite ? MTLLoadActionDontCare : MTLLoadActionLoad;
            rp.colorAttachments[0].storeAction = MTLStoreActionStore;
            id<MTLRenderCommandEncoder> e = [cb renderCommandEncoderWithDescriptor:rp];
            if (!e) { s_eng_encoding_failed = 1; continue; }
            s_ft_resolves++;
            [e setViewport:(MTLViewport){ (double)dx, (double)dy, (double)dw, (double)dh, 0.0, 1.0 }];
            [e setScissorRect:(MTLScissorRect){ dx, dy, dw, dh }];
            [e setRenderPipelineState:pso];
            [e setVertexBytes:r->blit_uv length:sizeof r->blit_uv atIndex:0];
            [e setFragmentTexture:src atIndex:0];
            [e setFragmentSamplerState:((!is_depth && r->blit_linear) ? s_eng_linear_sampler : s_eng_point_sampler)
                               atIndex:0];
            [e drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
            [e endEncoding];
            continue;
        }
        if (s_eng_rec[i].kind == ENG_REC_DEPTH_RESOLVE) {""",
)

replace(
    backend,
    """        while (i < s_eng_rec_count && s_eng_rec[i].kind != ENG_REC_DRAW &&
               s_eng_rec[i].kind != ENG_REC_DEPTH_RESOLVE &&
               s_eng_rec[i].kind != ENG_REC_COLOR_SNAPSHOT) {""",
    """        while (i < s_eng_rec_count && s_eng_rec[i].kind != ENG_REC_DRAW &&
               s_eng_rec[i].kind != ENG_REC_DEPTH_RESOLVE &&
               s_eng_rec[i].kind != ENG_REC_COLOR_SNAPSHOT &&
               s_eng_rec[i].kind != ENG_REC_SURFACE_BLIT &&
               s_eng_rec[i].kind != ENG_REC_DEPTH_PACK24) {""",
)

replace(
    backend,
    """                    if (++samples == 150) {
                        fprintf(stderr, "[POWER] present_gpu_ms=%.2f stage_mib=%.2f\\n",
                                gpu_ms / samples, stage_mb / samples);
                        samples = 0;
                        gpu_ms = stage_mb = 0;
                    }""",
    """                    if (++samples == 150) {
                        const unsigned sf = __atomic_exchange_n(&s_ios_sync_flushes, 0u, __ATOMIC_RELAXED);
                        const unsigned gb = __atomic_exchange_n(&s_ios_gpu_blits, 0u, __ATOMIC_RELAXED);
                        fprintf(stderr, "[POWER] present_gpu_ms=%.2f stage_mib=%.2f sync_flushes=%u gpu_blits=%u\\n",
                                gpu_ms / samples, stage_mb / samples, sf, gb);
                        samples = 0;
                        gpu_ms = stage_mb = 0;
                    }""",
)

replace(
    backend,
    """        } else {
            const uint64_t ft_w0 = PS3_FT_ON() ? ps3_ft_now() : 0;
            [cb commit];
            [cb waitUntilCompleted];""",
    """        } else {
#if TARGET_OS_IPHONE
            if (!present_dst && (ft_nrec > 0 || stage))
                __atomic_fetch_add(&s_ios_sync_flushes, 1u, __ATOMIC_RELAXED);
#endif
            const uint64_t ft_w0 = PS3_FT_ON() ? ps3_ft_now() : 0;
            [cb commit];
            [cb waitUntilCompleted];""",
)

replace(
    backend,
    """        s_eng_last_vs_cb_bytes = 0;
        s_eng_last_vs_cb_serial = 0;
        s_eng_last_ps_cb_bytes = 0;
        eng_collect_retired_objects();""",
    """        s_eng_last_vs_cb_bytes = 0;
        s_eng_last_vs_cb_serial = 0;
        s_eng_last_ps_cb_bytes = 0;
        eng_snap_pool_stamp_cb(cb);
        eng_collect_retired_objects();""",
)

replace(
    backend,
    """    [t getBytes:out bytesPerRow:out_pitch
     fromRegion:MTLRegionMake2D(x, y, w, h) mipmapLevel:0];""",
    """    if ([t storageMode] == MTLStorageModePrivate) {
        size_t bpp = 4u;
        const MTLPixelFormat pf = [t pixelFormat];
        if (pf == MTLPixelFormatRGBA16Float) bpp = 8u;
        else if (pf == MTLPixelFormatRGBA32Float) bpp = 16u;
        else if (pf == MTLPixelFormatRG8Unorm) bpp = 2u;
        else if (pf == MTLPixelFormatR8Unorm) bpp = 1u;
        const size_t row_bytes = (size_t)w * bpp;
        const size_t copy_pitch = (row_bytes + 255u) & ~(size_t)255u;
        if (row_bytes <= out_pitch) {
            @autoreleasepool {
                id<MTLBuffer> staging = eng_readback_staging(copy_pitch * h);
                id<MTLCommandBuffer> cb = staging ? [s_queue commandBuffer] : nil;
                id<MTLBlitCommandEncoder> blit = cb ? [cb blitCommandEncoder] : nil;
                if (blit) {
                    [blit copyFromTexture:t sourceSlice:0 sourceLevel:0
                             sourceOrigin:MTLOriginMake(x, y, 0) sourceSize:MTLSizeMake(w, h, 1)
                                 toBuffer:staging destinationOffset:0
                      destinationBytesPerRow:copy_pitch destinationBytesPerImage:copy_pitch * h];
                    [blit endEncoding];
                    [cb commit];
                    [cb waitUntilCompleted];
                    if ([cb status] == MTLCommandBufferStatusCompleted && ![cb error]) {
                        const u8* bytes = [staging contents];
                        for (u32 r = 0; r < h; r++)
                            memcpy((u8*)out + (size_t)r * out_pitch,
                                   bytes + (size_t)r * copy_pitch, row_bytes);
                    }
                }
            }
        }
    } else {
        [t getBytes:out bytesPerRow:out_pitch
         fromRegion:MTLRegionMake2D(x, y, w, h) mipmapLevel:0];
    }""",
)

replace(
    backend,
    """    .depth_snapshot       = eng_depth_snapshot,
    .depth_readback       = eng_depth_readback,
    .color_snapshot       = eng_color_snapshot,
    .color_mip_snapshot   = eng_color_mip_snapshot,""",
    """    .depth_snapshot       = eng_depth_snapshot,
    .depth_readback       = eng_depth_readback,
    .color_snapshot       = eng_color_snapshot,
    .color_mip_snapshot   = eng_color_mip_snapshot,
    .surface_blit         = eng_surface_blit,
    .depth_pack24_blit    = eng_depth_pack24_blit,
    .stage_alloc          = eng_stage_alloc,
    .draw_staged          = eng_draw_staged,""",
)

# NEON vertex fetch & stable_guaranteed bounds elimination
replace(
    vcompact_h,
    """    const u8* stable_base;
    u32 stable_first;
    u32 stable_last;
} rsx_vertex_fetch_attr;""",
    """    const u8* stable_base;
    u32 stable_first;
    u32 stable_last;
    u8 stable_guaranteed;
} rsx_vertex_fetch_attr;""",
)

replace(
    vcompact,
    """        fetch->stable_base = NULL;
        fetch->stable_first = 0;
        fetch->stable_last = 0;""",
    """        fetch->stable_base = NULL;
        fetch->stable_first = 0;
        fetch->stable_last = 0;
        fetch->stable_guaranteed = 0;""",
)

replace(
    vcompact,
    """        fetch->stable_base = base;
        fetch->stable_first = first;
        fetch->stable_last = last;""",
    """        fetch->stable_base = base;
        fetch->stable_first = first;
        fetch->stable_last = last;
        fetch->stable_guaranteed = (fetch->desc.frequency <= 1u) ? 1u : 0u;""",
)

replace(
    vcompact,
    """            switch (vtype) {
            case RSX_VTX_TYPE_FLOAT:
                if (vcount == 4u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        const u32 elem = refs[i].vertex_id + refs[i].base_index;
                        if (elem < sfirst || elem > slast) {
                            if (attr == 0) return 0;
                            memcpy(dst, fetch->default_value, 16u);
                            continue;
                        }
                        const u8* src = sbase + (u64)(elem - sfirst) * fstride;
#if defined(__aarch64__)
                        vst1q_f32((float*)dst, vreinterpretq_f32_u8(vrev32q_u8(vld1q_u8(src))));
#else
                        float* fout = (float*)dst;
                        for (u32 c = 0; c < 4u; c++)
                            fout[c] = rsx_compact_be_f32(src + c * 4u);
#endif
                    }
                } else {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        const u32 elem = refs[i].vertex_id + refs[i].base_index;
                        if (elem < sfirst || elem > slast) {
                            if (attr == 0) return 0;
                            memcpy(dst, fetch->default_value, 16u);
                            continue;
                        }
                        const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                        float* fout = (float*)dst;
                        fout[0] = fout[1] = fout[2] = 0.0f;
                        fout[3] = 1.0f;
                        for (u32 c = 0; c < vcount; c++)
                            fout[c] = rsx_compact_be_f32(src + c * 4u);
                    }
                }
                break;
            case RSX_VTX_TYPE_HALF:
                for (u32 i = 0; i < count; i++, dst += stride) {
                    const u32 elem = refs[i].vertex_id + refs[i].base_index;
                    if (elem < sfirst || elem > slast) {
                        if (attr == 0) return 0;
                        memcpy(dst, fetch->default_value, 16u);
                        continue;
                    }
                    const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
#if defined(__aarch64__)
                    for (u32 c = 0; c < vcount; c++) {
                        u16 h;
                        memcpy(&h, src + c * 2u, 2u);
                        h = __builtin_bswap16(h);
                        __fp16 hf;
                        memcpy(&hf, &h, 2u);
                        fout[c] = (float)hf;
                    }
#else
                    for (u32 c = 0; c < vcount; c++)
                        fout[c] = rsx_compact_be_f16(src + c * 2u);
#endif
                }
                break;
            case RSX_VTX_TYPE_UNORM8: {
                const float k = 1.0f / 255.0f;
                for (u32 i = 0; i < count; i++, dst += stride) {
                    const u32 elem = refs[i].vertex_id + refs[i].base_index;
                    if (elem < sfirst || elem > slast) {
                        if (attr == 0) return 0;
                        memcpy(dst, fetch->default_value, 16u);
                        continue;
                    }
                    const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
                    for (u32 c = 0; c < vcount; c++)
                        fout[c] = (float)src[c] * k;
                }
                break;
            }
            case RSX_VTX_TYPE_SNORM16: {
                const float k = 1.0f / 32767.0f;
                for (u32 i = 0; i < count; i++, dst += stride) {
                    const u32 elem = refs[i].vertex_id + refs[i].base_index;
                    if (elem < sfirst || elem > slast) {
                        if (attr == 0) return 0;
                        memcpy(dst, fetch->default_value, 16u);
                        continue;
                    }
                    const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
                    for (u32 c = 0; c < vcount; c++) {
                        const s16 value = (s16)((src[c * 2u] << 8) | src[c * 2u + 1u]);
                        fout[c] = (float)value * k;
                    }
                }
                break;
            }
            case RSX_VTX_TYPE_CMP32:
                for (u32 i = 0; i < count; i++, dst += stride) {
                    const u32 elem = refs[i].vertex_id + refs[i].base_index;
                    if (elem < sfirst || elem > slast) {
                        if (attr == 0) return 0;
                        memcpy(dst, fetch->default_value, 16u);
                        continue;
                    }
                    const u8* src = sbase + (u64)(elem - sfirst) * fstride;
                    const u32 word = ((u32)src[0] << 24) | ((u32)src[1] << 16) |
                                     ((u32)src[2] << 8) | (u32)src[3];
                    s32 x = (s32)(word & 0x7FF);
                    s32 y = (s32)((word >> 11) & 0x7FF);
                    s32 z = (s32)((word >> 22) & 0x3FF);
                    if (x & 0x400) x -= 0x800;
                    if (y & 0x400) y -= 0x800;
                    if (z & 0x200) z -= 0x400;
                    float* fout = (float*)dst;
                    fout[0] = (float)x * (1.0f / 1023.0f);
                    fout[1] = (float)y * (1.0f / 1023.0f);
                    fout[2] = (float)z * (1.0f / 511.0f);
                    fout[3] = 1.0f;
                }
                break;
            default:
                specialized = 0;
                break;
            }""",
    """            const int guaranteed = fetch->stable_guaranteed != 0;
#define RSX_VTX_SRC(src_var) \\
    const u32 elem = refs[i].vertex_id + refs[i].base_index; \\
    if (!guaranteed && (elem < sfirst || elem > slast)) { \\
        if (attr == 0) return 0; \\
        memcpy(dst, fetch->default_value, 16u); \\
        continue; \\
    } \\
    const u8* src_var = sbase + (u64)(elem - sfirst) * fstride;
            switch (vtype) {
            case RSX_VTX_TYPE_FLOAT:
                if (vcount == 4u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        RSX_VTX_SRC(src)
#if defined(__aarch64__)
                        vst1q_f32((float*)dst, vreinterpretq_f32_u8(vrev32q_u8(vld1q_u8(src))));
#else
                        float* fout = (float*)dst;
                        for (u32 c = 0; c < 4u; c++)
                            fout[c] = rsx_compact_be_f32(src + c * 4u);
#endif
                    }
                } else if (vcount == 3u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        RSX_VTX_SRC(src)
                        u32 w0, w1, w2;
                        memcpy(&w0, src, 4u); memcpy(&w1, src + 4u, 4u); memcpy(&w2, src + 8u, 4u);
                        w0 = __builtin_bswap32(w0); w1 = __builtin_bswap32(w1); w2 = __builtin_bswap32(w2);
                        memcpy(dst, &w0, 4u); memcpy(dst + 4u, &w1, 4u); memcpy(dst + 8u, &w2, 4u);
                        ((float*)dst)[3] = 1.0f;
                    }
                } else if (vcount == 2u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        RSX_VTX_SRC(src)
#if defined(__aarch64__)
                        const float32x2_t xy = vreinterpret_f32_u8(vrev32_u8(vld1_u8(src)));
                        vst1q_f32((float*)dst, vcombine_f32(xy, (float32x2_t){ 0.0f, 1.0f }));
#else
                        float* fout = (float*)dst;
                        fout[0] = rsx_compact_be_f32(src);
                        fout[1] = rsx_compact_be_f32(src + 4u);
                        fout[2] = 0.0f; fout[3] = 1.0f;
#endif
                    }
                } else {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        RSX_VTX_SRC(src)
                        float* fout = (float*)dst;
                        fout[0] = rsx_compact_be_f32(src);
                        fout[1] = fout[2] = 0.0f; fout[3] = 1.0f;
                    }
                }
                break;
            case RSX_VTX_TYPE_HALF:
#if defined(__aarch64__)
                if (vcount == 4u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        RSX_VTX_SRC(src)
                        const uint8x8_t raw = vrev16_u8(vld1_u8(src));
                        vst1q_f32((float*)dst, vcvt_f32_f16(vreinterpret_f16_u8(raw)));
                    }
                    break;
                }
                if (vcount == 2u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        RSX_VTX_SRC(src)
                        u32 w;
                        memcpy(&w, src, 4u);
                        const uint8x8_t raw = vrev16_u8(vreinterpret_u8_u32(vdup_n_u32(w)));
                        const float32x2_t xy = vget_low_f32(vcvt_f32_f16(vreinterpret_f16_u8(raw)));
                        vst1q_f32((float*)dst, vcombine_f32(xy, (float32x2_t){ 0.0f, 1.0f }));
                    }
                    break;
                }
#endif
                for (u32 i = 0; i < count; i++, dst += stride) {
                    RSX_VTX_SRC(src)
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
#if defined(__aarch64__)
                    for (u32 c = 0; c < vcount; c++) {
                        u16 h;
                        memcpy(&h, src + c * 2u, 2u);
                        h = __builtin_bswap16(h);
                        __fp16 hf;
                        memcpy(&hf, &h, 2u);
                        fout[c] = (float)hf;
                    }
#else
                    for (u32 c = 0; c < vcount; c++)
                        fout[c] = rsx_compact_be_f16(src + c * 2u);
#endif
                }
                break;
            case RSX_VTX_TYPE_UNORM8: {
                const float k = 1.0f / 255.0f;
#if defined(__aarch64__)
                if (vcount == 4u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        RSX_VTX_SRC(src)
                        u32 w;
                        memcpy(&w, src, 4u);
                        const uint16x8_t u16v = vmovl_u8(vreinterpret_u8_u32(vdup_n_u32(w)));
                        const float32x4_t fv = vmulq_n_f32(vcvtq_f32_u32(vmovl_u16(vget_low_u16(u16v))), k);
                        vst1q_f32((float*)dst, fv);
                    }
                    break;
                }
#endif
                for (u32 i = 0; i < count; i++, dst += stride) {
                    RSX_VTX_SRC(src)
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
                    for (u32 c = 0; c < vcount; c++)
                        fout[c] = (float)src[c] * k;
                }
                break;
            }
            case RSX_VTX_TYPE_SNORM16: {
                const float k = 1.0f / 32767.0f;
#if defined(__aarch64__)
                if (vcount == 4u) {
                    for (u32 i = 0; i < count; i++, dst += stride) {
                        RSX_VTX_SRC(src)
                        const int16x4_t s16v = vreinterpret_s16_u8(vrev16_u8(vld1_u8(src)));
                        const float32x4_t fv = vmulq_n_f32(vcvtq_f32_s32(vmovl_s16(s16v)), k);
                        vst1q_f32((float*)dst, fv);
                    }
                    break;
                }
#endif
                for (u32 i = 0; i < count; i++, dst += stride) {
                    RSX_VTX_SRC(src)
                    float* fout = (float*)dst;
                    fout[0] = fout[1] = fout[2] = 0.0f;
                    fout[3] = 1.0f;
                    for (u32 c = 0; c < vcount; c++) {
                        const s16 value = (s16)((src[c * 2u] << 8) | src[c * 2u + 1u]);
                        fout[c] = (float)value * k;
                    }
                }
                break;
            }
            case RSX_VTX_TYPE_CMP32:
                for (u32 i = 0; i < count; i++, dst += stride) {
                    RSX_VTX_SRC(src)
                    u32 raw;
                    memcpy(&raw, src, 4u);
                    const u32 word = __builtin_bswap32(raw);
                    s32 x = (s32)(word & 0x7FFu);
                    s32 y = (s32)((word >> 11) & 0x7FFu);
                    s32 z = (s32)((word >> 22) & 0x3FFu);
                    if (x & 0x400) x -= 0x800;
                    if (y & 0x400) y -= 0x800;
                    if (z & 0x200) z -= 0x400;
                    float* fout = (float*)dst;
                    fout[0] = (float)x * (1.0f / 1023.0f);
                    fout[1] = (float)y * (1.0f / 1023.0f);
                    fout[2] = (float)z * (1.0f / 511.0f);
                    fout[3] = 1.0f;
                }
                break;
            default:
                specialized = 0;
                break;
            }
#undef RSX_VTX_SRC""",
)

# ---------------------------------------------------------------------------
# Cutscene integrity & CPU/GPU thermal pass (1.0.12):
# 1. Zero-initialize newly allocated unseeded MTLStorageModePrivate RTs.
# 2. Prevent stale g.surfaces[] aliasing against guest textures (DXT1/3/5 and
#    g_guest_page_gen coherence) and enlarge surface/zdepth tables.
# 3. Deduplicate eng_guest_programs per draw, gate static texture rehashes via
#    g_guest_page_gen, accelerate NV309E swizzle blits, and use FP16 in
#    FXAA/present Metal shaders.
# ---------------------------------------------------------------------------

replace(
    engine,
    "extern u32 ppu_vm_size;",
    """extern u32 ppu_vm_size;
extern uint32_t g_guest_gen;
extern uint32_t g_guest_page_gen[1u << 20];
extern void ps3_guest_stamp(uint32_t ea, uint32_t n);""",
)
replace(
    engine,
    """#define ENG_MAX_SURFACES   64
#define ENG_MAX_ZDEPTHS    64""",
    """#define ENG_MAX_SURFACES   128
#define ENG_MAX_ZDEPTHS    96""",
)
replace(
    engine,
    """    u64 color_serial;       /* g.write_serial of the last colour write, or 0 */
    int guest_dirty;        /* rendered since guest memory last got a copy   */
} eng_surface;""",
    """    u64 color_serial;       /* g.write_serial of the last colour write, or 0 */
    int guest_dirty;        /* rendered since guest memory last got a copy   */
    u32 guest_gen;          /* g_guest_gen of last GPU render/blit write     */
} eng_surface;""",
)
replace(
    engine,
    """    u32 prompt_gen;
    u8 prompt_eligible;
} eng_texture;""",
    """    u32 prompt_gen;
    u32 guest_gen;
    u8 prompt_eligible;
} eng_texture;""",
)
replace(
    engine,
    """static const u8* eng_guest_ptr(void* user, u32 location, u32 offset,
                               u32 min_bytes)
{
    (void)user;
    if (!min_bytes || min_bytes > (256u << 20)) return NULL;
    if (s_guest_reader) return s_guest_reader(s_guest_user, location, offset, min_bytes);
    if (!vm_base) return NULL;
    const u32 ea = cellGcmResolveLocated(location == RSX_LOCATION_LOCAL, offset);
    if (!ea) return NULL;
    if (ppu_vm_size && (u64)ea + min_bytes > ppu_vm_size) return NULL;
    return vm_base + ea;
}""",
    """static inline u32 eng_guest_ea(u32 location, u32 offset)
{
    return (vm_base && !s_guest_reader)
        ? cellGcmResolveLocated(location == RSX_LOCATION_LOCAL, offset)
        : 0u;
}

static int eng_pages_dirty(u32 location, u32 offset, u32 span, u32 gen)
{
    const u32 ea = eng_guest_ea(location, offset);
    if (!ea || !span || !gen) return 1;
    u32 p = ea >> 12;
    const u32 pe = (ea + (span - 1u)) >> 12;
    for (; p <= pe; ++p)
        if (g_guest_page_gen[p & ((1u << 20) - 1u)] > gen)
            return 1;
    return 0;
}

static const u8* eng_guest_ptr(void* user, u32 location, u32 offset,
                               u32 min_bytes)
{
    (void)user;
    if (!min_bytes || min_bytes > (256u << 20)) return NULL;
    if (s_guest_reader) return s_guest_reader(s_guest_user, location, offset, min_bytes);
    if (!vm_base) return NULL;
    const u32 ea = cellGcmResolveLocated(location == RSX_LOCATION_LOCAL, offset);
    if (!ea) return NULL;
    if (ppu_vm_size && (u64)ea + min_bytes > ppu_vm_size) return NULL;
    return vm_base + ea;
}""",
)
replace(
    engine,
    """    if (!handle)
        return (slot < g.n_surfaces && g.surfaces[slot].handle) ? slot : ENG_INVALID;

    eng_surface* s = &g.surfaces[slot];
    if (s->feedback) { g.be->texture_release(g.be->user, s->feedback); s->feedback = 0; }
    if (s->handle) g.be->color_target_release(g.be->user, s->handle);
    s->location = location; s->offset = offset;
    s->w = want_w; s->h = want_h; s->host_w = host_w; s->host_h = host_h; s->fmt = want_fmt;
    s->handle = handle;
    s->color_serial = 0;
    s->guest_dirty = 0;""",
    """    if (!handle)
        return (slot < g.n_surfaces && g.surfaces[slot].handle) ? slot : ENG_INVALID;
    /* Unseeded targets use MTLStorageModePrivate, which is uninitialized on GPU;
     * zero once at creation so partial MTLLoadActionLoad passes never read garbage. */
    if (!seed && g.be->clear_color) {
        static const float k_zero[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
        g.be->clear_color(g.be->user, handle, k_zero);
    }

    eng_surface* s = &g.surfaces[slot];
    if (s->feedback) { g.be->texture_release(g.be->user, s->feedback); s->feedback = 0; }
    if (s->handle) g.be->color_target_release(g.be->user, s->handle);
    s->location = location; s->offset = offset;
    s->w = want_w; s->h = want_h; s->host_w = host_w; s->host_h = host_h; s->fmt = want_fmt;
    s->handle = handle;
    s->color_serial = 0;
    s->guest_dirty = 0;
    s->guest_gen = g_guest_gen;""",
)
replace(
    engine,
    """        memcpy(dst, src + skip, bytes);
    }
}""",
    """        memcpy(dst, src + skip, bytes);
    }
    {
        const u32 ea = eng_guest_ea(location, offset);
        if (ea) {
            ps3_guest_stamp(ea, pitch * h);
            g.surfaces[slot].guest_gen = g_guest_gen;
        }
    }
}""",
)
replace(
    engine,
    """static void eng_surfaces_wrote(const u32* targets, u32 n_targets)
{
    const u64 serial = ++g.write_serial;
    for (u32 i = 0; i < n_targets; i++) {
        g.surfaces[targets[i]].color_serial = serial;
        g.surfaces[targets[i]].guest_dirty = 1;
    }
}""",
    """static void eng_surfaces_wrote(const u32* targets, u32 n_targets)
{
    const u64 serial = ++g.write_serial;
    const u32 gen = g_guest_gen;
    for (u32 i = 0; i < n_targets; i++) {
        g.surfaces[targets[i]].color_serial = serial;
        g.surfaces[targets[i]].guest_dirty = 1;
        g.surfaces[targets[i]].guest_gen = gen;
    }
}""",
)
replace(
    engine,
    """            e->last_hash_frame = g.frames - 4u;
            e->last_full_frame = g.frames - ENG_TEXHASH_FULL_EVERY;   /* hash it all */""",
    """            e->guest_gen = 0;
            e->last_hash_frame = g.frames - 32u;
            e->last_full_frame = g.frames - ENG_TEXHASH_FULL_EVERY;   /* hash it all */""",
)
replace(
    engine,
    """        if (e->handle && e->last_hash_frame != g.frames &&
            (location != RSX_LOCATION_LOCAL || span <= 16384u ||
             (u32)(g.frames - e->last_hash_frame) >= 4u)) {
            /* Every cached texture used to be hashed in full every frame;
             * in a big scene that is hundreds of MB a second for the few
             * that change. Now the sparse check every frame, and the full
             * hash when it differs, when this entry's turn has come, for a
             * small texture, or after a write the engine saw. */
            int readable = 0;
            u64 hash = e->content_hash;
            const u64 sparse = eng_texture_sparse_hash(location, offset, span,
                                                       &readable);
            if (readable && (sparse != e->sparse_hash ||
                             eng_texture_full_rehash(span, e->last_full_frame))) {
                hash = eng_texture_content_hash(location, offset, span, &readable);
                e->last_full_frame = g.frames;
            }
            if (readable) e->sparse_hash = sparse;
            e->last_hash_frame = g.frames;
            if (readable && hash != e->content_hash) {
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
        }""",
    """        if (e->handle && e->last_hash_frame != g.frames) {
            const int dirty = eng_pages_dirty(location, offset, span, e->guest_gen);
            if (dirty || s_texhash_full_always ||
                (u32)(g.frames - e->last_hash_frame) >= 32u) {
                int readable = 0;
                u64 hash = e->content_hash;
                const u64 sparse = eng_texture_sparse_hash(location, offset, span,
                                                           &readable);
                if (readable && (dirty || sparse != e->sparse_hash ||
                                 eng_texture_full_rehash(span, e->last_full_frame))) {
                    hash = eng_texture_content_hash(location, offset, span, &readable);
                    e->last_full_frame = g.frames;
                }
                if (readable) {
                    e->sparse_hash = sparse;
                    e->guest_gen = g_guest_gen;
                }
                e->last_hash_frame = g.frames;
                if (readable && hash != e->content_hash) {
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
        }""",
)
replace(
    engine,
    """    e.last_full_frame = g.frames - (index & (ENG_TEXHASH_FULL_EVERY - 1u));
    e.last_use_serial = ++g.texture_use_serial;""",
    """    e.last_full_frame = g.frames - (index & (ENG_TEXHASH_FULL_EVERY - 1u));
    e.last_use_serial = ++g.texture_use_serial;
    e.guest_gen = g_guest_gen;""",
)
replace(
    engine,
    """        int sampled = -1, own = 0, surface_at = -1;
        for (u32 i = 0; i < g.n_surfaces; i++) {
            if (!g.surfaces[i].handle || g.surfaces[i].location != t.location ||
                g.surfaces[i].offset != t.offset)
                continue;
            surface_at = (int)i;
            /* A current attachment requires an ordered immutable copy; it
             * cannot be sampled directly while the host pass writes it. */
            for (u32 k = 0; k < n_targets; k++) if (target_slots[k] == i) own = 1;
            if (own) break;
            sampled = (int)i;
            break;
        }
        const u32 base_fmt = t.format & RSX_TEX_FMT_BASE_MASK & ~(u32)RSX_TEX_FMT_UNNORM;""",
    """        const u32 base_fmt = t.format & RSX_TEX_FMT_BASE_MASK & ~(u32)RSX_TEX_FMT_UNNORM;
        const int is_dxt = (base_fmt == 0x86u || base_fmt == 0x87u || base_fmt == 0x88u);
        int sampled = -1, own = 0, surface_at = -1;
        for (u32 i = 0; i < g.n_surfaces; i++) {
            if (!g.surfaces[i].handle || g.surfaces[i].location != t.location ||
                g.surfaces[i].offset != t.offset)
                continue;
            surface_at = (int)i;
            /* A current attachment requires an ordered immutable copy; it
             * cannot be sampled directly while the host pass writes it. */
            for (u32 k = 0; k < n_targets; k++) if (target_slots[k] == i) own = 1;
            if (own) break;
            if (is_dxt) {
                surface_at = -1;
                break;
            }
            if (g.surfaces[i].guest_gen) {
                const u32 tex_ea = eng_guest_ea(t.location, t.offset);
                if (tex_ea &&
                    g_guest_page_gen[(tex_ea >> 12) & ((1u << 20) - 1u)] > g.surfaces[i].guest_gen) {
                    surface_at = -1;
                    break;
                }
            }
            sampled = (int)i;
            break;
        }""",
)
replace(
    engine,
    """static void eng_vertex_layout(rsx_vertex_layout_plan* layout)
{
    u32 mask = 0xFFFFu;
    const u8* uc = NULL;
    u32 instrs = 0;
    if (eng_guest_programs(&uc, &instrs, NULL, NULL))
        eng_vp_cache_lookup(uc, instrs, NULL, &mask);
    rsx_vertex_layout_plan_init(layout, mask);
}""",
    """static void eng_vertex_layout(rsx_vertex_layout_plan* layout,
                              const u8* vp_uc, u32 vp_instrs)
{
    u32 mask = 0xFFFFu;
    if (vp_uc && vp_instrs)
        eng_vp_cache_lookup(vp_uc, vp_instrs, NULL, &mask);
    rsx_vertex_layout_plan_init(layout, mask);
}""",
)
replace(
    engine,
    """    rsx_vertex_layout_plan layout;
    eng_vertex_layout(&layout);
    dc_prepare_refs(&layout, rebuild);""",
    """    const u8* vp_uc = NULL;
    const u8* fp_uc = NULL;
    u32 vp_instrs = 0, fp_size = 0;
    const int prog_fixed = !eng_guest_programs(&vp_uc, &vp_instrs, &fp_uc, &fp_size);

    rsx_vertex_layout_plan layout;
    eng_vertex_layout(&layout, prog_fixed ? NULL : vp_uc, prog_fixed ? 0u : vp_instrs);
    dc_prepare_refs(&layout, rebuild);""",
)
replace(
    root / "libs/video/tests/test_rsx_draw_engine.c",
    "u32 ppu_vm_size;",
    """u32 ppu_vm_size;
uint32_t g_guest_page_gen[1u << 20];
uint32_t g_guest_gen = 1;
void ps3_guest_stamp(uint32_t ea, uint32_t n)
{
    uint32_t p = ea >> 12, pe = (ea + (n ? n - 1u : 0u)) >> 12;
    for (; p <= pe; ++p) g_guest_page_gen[p & ((1u << 20) - 1u)] = ++g_guest_gen;
}""",
)
replace(
    gcm,
    """        { extern u8* vm_base;
          const u8* sbase = vm_base + src2;
          u8* dbase = vm_base + dst2;
          for (u32 y = 0; y < out_h; y++) {
              u64 sv = nv3089_origin(v0b) + (u64)y * s_nv3089.dt_dy;
              const u8* srow = sbase + (u32)(sv >> 20) * in_pitch;
              for (u32 x = 0; x < out_w; x++) {
                  u64 su = nv3089_origin(u0b) + (u64)x * s_nv3089.ds_dx;
                  memcpy(dbase + (u64)nv309e_swz(x, y, l2w, l2h) * 4,
                         srow + (u32)(su >> 20) * 4, 4);
              }
          } }""",
    """        { extern u8* vm_base;
          const u8* sbase = vm_base + src2;
          u8* dbase = vm_base + dst2;
          u32 x_swz[2048];
          const int use_lut = (out_w <= 2048u);
          if (use_lut) {
              for (u32 x = 0; x < out_w; x++)
                  x_swz[x] = nv309e_swz(x, 0, l2w, l2h);
          }
          const u64 su_start = nv3089_origin(u0b);
          u64 sv = nv3089_origin(v0b);
          for (u32 y = 0; y < out_h; y++, sv += s_nv3089.dt_dy) {
              const u8* srow = sbase + (u32)(sv >> 20) * in_pitch;
              const u32 y_swz = nv309e_swz(0, y, l2w, l2h);
              u64 su = su_start;
              if (use_lut) {
                  for (u32 x = 0; x < out_w; x++, su += s_nv3089.ds_dx) {
                      memcpy(dbase + (u64)(y_swz | x_swz[x]) * 4,
                             srow + (u32)(su >> 20) * 4, 4);
                  }
              } else {
                  for (u32 x = 0; x < out_w; x++, su += s_nv3089.ds_dx) {
                      memcpy(dbase + (u64)nv309e_swz(x, y, l2w, l2h) * 4,
                             srow + (u32)(su >> 20) * 4, 4);
                  }
              }
          } }""",
)
replace(
    backend,
    r'''"struct PresentP { float gamma; float sharp; float2 px; float sat; float con; float gam; float pad; };\n"
"fragment float4 eng_present_fs(BOut i [[stage_in]],\n"
"                               texture2d<float> src [[texture(0)]],\n"
"                               sampler s [[sampler(0)]],\n"
"                               constant PresentP& p [[buffer(0)]]) {\n"
"    float4 c = src.sample(s, i.uv);\n"
"    if (p.sharp > 0.0) {\n"
"        float2 d = p.px;\n"
"        float3 a  = saturate(src.sample(s, i.uv + float2(-d.x, -d.y)).rgb);\n"
"        float3 b  = saturate(src.sample(s, i.uv + float2( 0.0, -d.y)).rgb);\n"
"        float3 cc = saturate(src.sample(s, i.uv + float2( d.x, -d.y)).rgb);\n"
"        float3 l  = saturate(src.sample(s, i.uv + float2(-d.x,  0.0)).rgb);\n"
"        float3 e  = saturate(c.rgb);\n"
"        float3 r  = saturate(src.sample(s, i.uv + float2( d.x,  0.0)).rgb);\n"
"        float3 g  = saturate(src.sample(s, i.uv + float2(-d.x,  d.y)).rgb);\n"
"        float3 h  = saturate(src.sample(s, i.uv + float2( 0.0,  d.y)).rgb);\n"
"        float3 k  = saturate(src.sample(s, i.uv + float2( d.x,  d.y)).rgb);\n"
"        float3 mn = min(min(min(l, e), min(r, b)), h);\n"
"        mn += min(mn, min(min(a, cc), min(g, k)));\n"
"        float3 mx = max(max(max(l, e), max(r, b)), h);\n"
"        mx += max(mx, max(max(a, cc), max(g, k)));\n"
"        float3 amp = sqrt(saturate(min(mn, 2.0 - mx) / max(mx, 1e-5)));\n"
"        float3 w = amp * (-1.0 / mix(8.0, 5.0, saturate(p.sharp)));\n"
"        c.rgb = saturate((b * w + l * w + r * w + h * w + e) / (1.0 + 4.0 * w));\n"
"    }\n"
"    if (p.sat != 1.0 || p.con != 1.0 || p.gam != 1.0) {\n"
"        float luma = dot(c.rgb, float3(0.2126, 0.7152, 0.0722));\n"
"        c.rgb = saturate(mix(float3(luma), c.rgb, p.sat));\n"
"        c.rgb = saturate((c.rgb - 0.5) * p.con + 0.5);\n"
"        if (p.gam != 1.0) c.rgb = pow(max(c.rgb, 0.0), float3(p.gam));\n"
"    }\n"
"    if (p.gamma != 1.0) c.rgb = pow(max(c.rgb, 0.0), float3(p.gamma));\n"
"    return c;\n"
"}\n"
/* FXAA 3.11, quality preset 29 (Timothy Lottes, public domain), with luma
 * from RGB: the display buffer's alpha is not luma, and it is kept. */
"static float fx_l(float3 c) { return dot(c, float3(0.299, 0.587, 0.114)); }\n"
"constant float FX_P[12] = { 1.0, 1.5, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 4.0, 8.0 };\n"
"fragment float4 eng_fxaa_fs(BOut i [[stage_in]],\n"
"                            texture2d<float> t [[texture(0)]],\n"
"                            sampler s [[sampler(0)]],\n"
"                            constant float2& rcp [[buffer(0)]]) {\n"
"    const float subpix = 0.75, thr = 0.166, thr_min = 0.0833;\n"
"    float2 posM = i.uv;\n"
"    float4 rgbyM = t.sample(s, posM);\n"
"    float lumaM = fx_l(rgbyM.rgb);\n"
"    float lumaS = fx_l(t.sample(s, posM, int2( 0,  1)).rgb);\n"
"    float lumaE = fx_l(t.sample(s, posM, int2( 1,  0)).rgb);\n"
"    float lumaN = fx_l(t.sample(s, posM, int2( 0, -1)).rgb);\n"
"    float lumaW = fx_l(t.sample(s, posM, int2(-1,  0)).rgb);\n"
"    float rangeMax = max(max(lumaN, lumaW), max(lumaE, max(lumaS, lumaM)));\n"
"    float rangeMin = min(min(lumaN, lumaW), min(lumaE, min(lumaS, lumaM)));\n"
"    float range = rangeMax - rangeMin;\n"
"    if (range < max(thr_min, rangeMax * thr)) return rgbyM;\n"
"    float lumaNW = fx_l(t.sample(s, posM, int2(-1, -1)).rgb);\n"
"    float lumaSE = fx_l(t.sample(s, posM, int2( 1,  1)).rgb);\n"
"    float lumaNE = fx_l(t.sample(s, posM, int2( 1, -1)).rgb);\n"
"    float lumaSW = fx_l(t.sample(s, posM, int2(-1,  1)).rgb);\n"
"    float lumaNS = lumaN + lumaS, lumaWE = lumaW + lumaE;\n"
"    float subpixRcpRange = 1.0 / range;\n"
"    float subpixNSWE = lumaNS + lumaWE;\n"
"    float edgeHorz1 = -2.0 * lumaM + lumaNS, edgeVert1 = -2.0 * lumaM + lumaWE;\n"
"    float lumaNESE = lumaNE + lumaSE, lumaNWNE = lumaNW + lumaNE;\n"
"    float edgeHorz2 = -2.0 * lumaE + lumaNESE, edgeVert2 = -2.0 * lumaN + lumaNWNE;\n"
"    float lumaNWSW = lumaNW + lumaSW, lumaSWSE = lumaSW + lumaSE;\n"
"    float edgeHorz4 = abs(edgeHorz1) * 2.0 + abs(edgeHorz2);\n"
"    float edgeVert4 = abs(edgeVert1) * 2.0 + abs(edgeVert2);\n"
"    float edgeHorz3 = -2.0 * lumaW + lumaNWSW, edgeVert3 = -2.0 * lumaS + lumaSWSE;\n"
"    float edgeHorz = abs(edgeHorz3) + edgeHorz4, edgeVert = abs(edgeVert3) + edgeVert4;\n"
"    float subpixNWSWNESE = lumaNWSW + lumaNESE;\n"
"    float lengthSign = rcp.x;\n"
"    bool horzSpan = edgeHorz >= edgeVert;\n"
"    float subpixA = subpixNSWE * 2.0 + subpixNWSWNESE;\n"
"    if (!horzSpan) { lumaN = lumaW; lumaS = lumaE; }\n"
"    if (horzSpan) lengthSign = rcp.y;\n"
"    float subpixB = subpixA * (1.0 / 12.0) - lumaM;\n"
"    float gradientN = lumaN - lumaM, gradientS = lumaS - lumaM;\n"
"    float lumaNN = lumaN + lumaM, lumaSS = lumaS + lumaM;\n"
"    bool pairN = abs(gradientN) >= abs(gradientS);\n"
"    float gradient = max(abs(gradientN), abs(gradientS));\n"
"    if (pairN) lengthSign = -lengthSign;\n"
"    float subpixC = saturate(abs(subpixB) * subpixRcpRange);\n"
"    float2 posB = posM;\n"
"    float2 offNP = float2(horzSpan ? rcp.x : 0.0, horzSpan ? 0.0 : rcp.y);\n"
"    if (!horzSpan) posB.x += lengthSign * 0.5; else posB.y += lengthSign * 0.5;\n"
"    float2 posN = posB - offNP * FX_P[0], posP = posB + offNP * FX_P[0];\n"
"    float subpixD = -2.0 * subpixC + 3.0;\n"
"    float lumaEndN = fx_l(t.sample(s, posN).rgb);\n"
"    float subpixE = subpixC * subpixC;\n"
"    float lumaEndP = fx_l(t.sample(s, posP).rgb);\n"
"    if (!pairN) lumaNN = lumaSS;\n"
"    float gradientScaled = gradient * (1.0 / 4.0);\n"
"    float lumaMM = lumaM - lumaNN * 0.5;\n"
"    float subpixF = subpixD * subpixE;\n"
"    bool lumaMLTZero = lumaMM < 0.0;\n"
"    lumaEndN -= lumaNN * 0.5; lumaEndP -= lumaNN * 0.5;\n"
"    bool doneN = abs(lumaEndN) >= gradientScaled, doneP = abs(lumaEndP) >= gradientScaled;\n"
"    if (!doneN) posN -= offNP * FX_P[1];\n"
"    if (!doneP) posP += offNP * FX_P[1];\n"
"    for (int k = 2; k < 12 && (!doneN || !doneP); k++) {\n"
"        if (!doneN) lumaEndN = fx_l(t.sample(s, posN).rgb) - lumaNN * 0.5;\n"
"        if (!doneP) lumaEndP = fx_l(t.sample(s, posP).rgb) - lumaNN * 0.5;\n"
"        doneN = abs(lumaEndN) >= gradientScaled; doneP = abs(lumaEndP) >= gradientScaled;\n"
"        if (!doneN) posN -= offNP * FX_P[k];\n"
"        if (!doneP) posP += offNP * FX_P[k];\n"
"    }\n"
"    float dstN = horzSpan ? posM.x - posN.x : posM.y - posN.y;\n"
"    float dstP = horzSpan ? posP.x - posM.x : posP.y - posM.y;\n"
"    bool goodSpanN = (lumaEndN < 0.0) != lumaMLTZero;\n"
"    bool goodSpanP = (lumaEndP < 0.0) != lumaMLTZero;\n"
"    float spanLengthRcp = 1.0 / (dstP + dstN);\n"
"    bool directionN = dstN < dstP;\n"
"    float dst = min(dstN, dstP);\n"
"    bool goodSpan = directionN ? goodSpanN : goodSpanP;\n"
"    float subpixG = subpixF * subpixF;\n"
"    float pixelOffset = dst * (-spanLengthRcp) + 0.5;\n"
"    float subpixH = subpixG * subpix;\n"
"    float pixelOffsetSubpix = max(goodSpan ? pixelOffset : 0.0, subpixH);\n"
"    if (!horzSpan) posM.x += pixelOffsetSubpix * lengthSign;\n"
"    else           posM.y += pixelOffsetSubpix * lengthSign;\n"
"    return float4(t.sample(s, posM).rgb, rgbyM.a);\n"
"}\n"''',
    r'''"struct PresentP { float gamma; float sharp; float2 px; float sat; float con; float gam; float pad; };\n"
"fragment half4 eng_present_fs(BOut i [[stage_in]],\n"
"                              texture2d<half> src [[texture(0)]],\n"
"                              sampler s [[sampler(0)]],\n"
"                              constant PresentP& p [[buffer(0)]]) {\n"
"    half4 c = src.sample(s, i.uv);\n"
"    if (p.sharp > 0.0) {\n"
"        float2 d = p.px;\n"
"        half3 a  = saturate(src.sample(s, i.uv + float2(-d.x, -d.y)).rgb);\n"
"        half3 b  = saturate(src.sample(s, i.uv + float2( 0.0, -d.y)).rgb);\n"
"        half3 cc = saturate(src.sample(s, i.uv + float2( d.x, -d.y)).rgb);\n"
"        half3 l  = saturate(src.sample(s, i.uv + float2(-d.x,  0.0)).rgb);\n"
"        half3 e  = saturate(c.rgb);\n"
"        half3 r  = saturate(src.sample(s, i.uv + float2( d.x,  0.0)).rgb);\n"
"        half3 g  = saturate(src.sample(s, i.uv + float2(-d.x,  d.y)).rgb);\n"
"        half3 h  = saturate(src.sample(s, i.uv + float2( 0.0,  d.y)).rgb);\n"
"        half3 k  = saturate(src.sample(s, i.uv + float2( d.x,  d.y)).rgb);\n"
"        half3 mn = min(min(min(l, e), min(r, b)), h);\n"
"        mn += min(mn, min(min(a, cc), min(g, k)));\n"
"        half3 mx = max(max(max(l, e), max(r, b)), h);\n"
"        mx += max(mx, max(max(a, cc), max(g, k)));\n"
"        half3 amp = sqrt(saturate(min(mn, half3(2.0h) - mx) / max(mx, half3(1e-4h))));\n"
"        half3 w = amp * (half(-1.0h) / mix(half(8.0h), half(5.0h), saturate(half(p.sharp))));\n"
"        c.rgb = saturate((b * w + l * w + r * w + h * w + e) / (half3(1.0h) + half(4.0h) * w));\n"
"    }\n"
"    if (p.sat != 1.0 || p.con != 1.0 || p.gam != 1.0) {\n"
"        half luma = dot(c.rgb, half3(0.2126h, 0.7152h, 0.0722h));\n"
"        c.rgb = saturate(mix(half3(luma), c.rgb, half(p.sat)));\n"
"        c.rgb = saturate((c.rgb - half3(0.5h)) * half(p.con) + half3(0.5h));\n"
"        if (p.gam != 1.0) c.rgb = pow(max(c.rgb, half3(0.0h)), half3(half(p.gam)));\n"
"    }\n"
"    if (p.gamma != 1.0) c.rgb = pow(max(c.rgb, half3(0.0h)), half3(half(p.gamma)));\n"
"    return c;\n"
"}\n"
/* FXAA 3.11, quality preset 29 (Timothy Lottes, public domain), with luma
 * from RGB: the display buffer's alpha is not luma, and it is kept. */
"static half fx_l(half3 c) { return dot(c, half3(0.299h, 0.587h, 0.114h)); }\n"
"constant float FX_P[12] = { 1.0, 1.5, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 4.0, 8.0 };\n"
"fragment half4 eng_fxaa_fs(BOut i [[stage_in]],\n"
"                           texture2d<half> t [[texture(0)]],\n"
"                           sampler s [[sampler(0)]],\n"
"                           constant float2& rcp [[buffer(0)]]) {\n"
"    const half subpix = 0.75h, thr = 0.166h, thr_min = 0.0833h;\n"
"    float2 posM = i.uv;\n"
"    half4 rgbyM = t.sample(s, posM);\n"
"    half lumaM = fx_l(rgbyM.rgb);\n"
"    half lumaS = fx_l(t.sample(s, posM, int2( 0,  1)).rgb);\n"
"    half lumaE = fx_l(t.sample(s, posM, int2( 1,  0)).rgb);\n"
"    half lumaN = fx_l(t.sample(s, posM, int2( 0, -1)).rgb);\n"
"    half lumaW = fx_l(t.sample(s, posM, int2(-1,  0)).rgb);\n"
"    half rangeMax = max(max(lumaN, lumaW), max(lumaE, max(lumaS, lumaM)));\n"
"    half rangeMin = min(min(lumaN, lumaW), min(lumaE, min(lumaS, lumaM)));\n"
"    half range = rangeMax - rangeMin;\n"
"    if (range < max(thr_min, rangeMax * thr)) return rgbyM;\n"
"    half lumaNW = fx_l(t.sample(s, posM, int2(-1, -1)).rgb);\n"
"    half lumaSE = fx_l(t.sample(s, posM, int2( 1,  1)).rgb);\n"
"    half lumaNE = fx_l(t.sample(s, posM, int2( 1, -1)).rgb);\n"
"    half lumaSW = fx_l(t.sample(s, posM, int2(-1,  1)).rgb);\n"
"    half lumaNS = lumaN + lumaS, lumaWE = lumaW + lumaE;\n"
"    half subpixRcpRange = 1.0h / range;\n"
"    half subpixNSWE = lumaNS + lumaWE;\n"
"    half edgeHorz1 = -2.0h * lumaM + lumaNS, edgeVert1 = -2.0h * lumaM + lumaWE;\n"
"    half lumaNESE = lumaNE + lumaSE, lumaNWNE = lumaNW + lumaNE;\n"
"    half edgeHorz2 = -2.0h * lumaE + lumaNESE, edgeVert2 = -2.0h * lumaN + lumaNWNE;\n"
"    half lumaNWSW = lumaNW + lumaSW, lumaSWSE = lumaSW + lumaSE;\n"
"    half edgeHorz4 = abs(edgeHorz1) * 2.0h + abs(edgeHorz2);\n"
"    half edgeVert4 = abs(edgeVert1) * 2.0h + abs(edgeVert2);\n"
"    half edgeHorz3 = -2.0h * lumaW + lumaNWSW, edgeVert3 = -2.0h * lumaS + lumaSWSE;\n"
"    half edgeHorz = abs(edgeHorz3) + edgeHorz4, edgeVert = abs(edgeVert3) + edgeVert4;\n"
"    half subpixNWSWNESE = lumaNWSW + lumaNESE;\n"
"    float lengthSign = rcp.x;\n"
"    bool horzSpan = edgeHorz >= edgeVert;\n"
"    half subpixA = subpixNSWE * 2.0h + subpixNWSWNESE;\n"
"    if (!horzSpan) { lumaN = lumaW; lumaS = lumaE; }\n"
"    if (horzSpan) lengthSign = rcp.y;\n"
"    half subpixB = subpixA * (1.0h / 12.0h) - lumaM;\n"
"    half gradientN = lumaN - lumaM, gradientS = lumaS - lumaM;\n"
"    half lumaNN = lumaN + lumaM, lumaSS = lumaS + lumaM;\n"
"    bool pairN = abs(gradientN) >= abs(gradientS);\n"
"    half gradient = max(abs(gradientN), abs(gradientS));\n"
"    if (pairN) lengthSign = -lengthSign;\n"
"    half subpixC = saturate(abs(subpixB) * subpixRcpRange);\n"
"    float2 posB = posM;\n"
"    float2 offNP = float2(horzSpan ? rcp.x : 0.0, horzSpan ? 0.0 : rcp.y);\n"
"    if (!horzSpan) posB.x += lengthSign * 0.5; else posB.y += lengthSign * 0.5;\n"
"    float2 posN = posB - offNP * FX_P[0], posP = posB + offNP * FX_P[0];\n"
"    half subpixD = -2.0h * subpixC + 3.0h;\n"
"    half lumaEndN = fx_l(t.sample(s, posN).rgb);\n"
"    half subpixE = subpixC * subpixC;\n"
"    half lumaEndP = fx_l(t.sample(s, posP).rgb);\n"
"    if (!pairN) lumaNN = lumaSS;\n"
"    half gradientScaled = gradient * 0.25h;\n"
"    half lumaMM = lumaM - lumaNN * 0.5h;\n"
"    half subpixF = subpixD * subpixE;\n"
"    bool lumaMLTZero = lumaMM < 0.0h;\n"
"    lumaEndN -= lumaNN * 0.5h; lumaEndP -= lumaNN * 0.5h;\n"
"    bool doneN = abs(lumaEndN) >= gradientScaled, doneP = abs(lumaEndP) >= gradientScaled;\n"
"    if (!doneN) posN -= offNP * FX_P[1];\n"
"    if (!doneP) posP += offNP * FX_P[1];\n"
"    for (int k = 2; k < 12 && (!doneN || !doneP); k++) {\n"
"        if (!doneN) lumaEndN = fx_l(t.sample(s, posN).rgb) - lumaNN * 0.5h;\n"
"        if (!doneP) lumaEndP = fx_l(t.sample(s, posP).rgb) - lumaNN * 0.5h;\n"
"        doneN = abs(lumaEndN) >= gradientScaled; doneP = abs(lumaEndP) >= gradientScaled;\n"
"        if (!doneN) posN -= offNP * FX_P[k];\n"
"        if (!doneP) posP += offNP * FX_P[k];\n"
"    }\n"
"    float dstN = horzSpan ? posM.x - posN.x : posM.y - posN.y;\n"
"    float dstP = horzSpan ? posP.x - posM.x : posP.y - posM.y;\n"
"    bool goodSpanN = (lumaEndN < 0.0h) != lumaMLTZero;\n"
"    bool goodSpanP = (lumaEndP < 0.0h) != lumaMLTZero;\n"
"    float spanLengthRcp = 1.0 / (dstP + dstN);\n"
"    bool directionN = dstN < dstP;\n"
"    float dst = min(dstN, dstP);\n"
"    bool goodSpan = directionN ? goodSpanN : goodSpanP;\n"
"    half subpixG = subpixF * subpixF;\n"
"    float pixelOffset = dst * (-spanLengthRcp) + 0.5;\n"
"    half subpixH = subpixG * subpix;\n"
"    float pixelOffsetSubpix = max(goodSpan ? pixelOffset : 0.0, float(subpixH));\n"
"    if (!horzSpan) posM.x += pixelOffsetSubpix * lengthSign;\n"
"    else           posM.y += pixelOffsetSubpix * lengthSign;\n"
"    return half4(t.sample(s, posM).rgb, rgbyM.a);\n"
"}\n"''',
)

# 1.0.13: arena transitions and synchronous depth transfers.
replace(
    engine,
    '    u32 zfmt, pitch;',
    r"""    u32 guest_gen;
    u32 zfmt, pitch;""",
)
replace(
    engine,
    '    z->depth_serial = ++g.write_serial;',
    r"""    z->depth_serial = ++g.write_serial;
    z->guest_gen = g_guest_gen;
    z->snapshot_valid = 0;""",
)
replace(
    engine,
    '    z->depth_serial = 0;',
    r"""    z->depth_serial = 0;
    z->guest_gen = 0;""",
)
replace(
    engine,
    'static u32 eng_surface_at(',
    r"""/* A reused allocation can be overwritten from the middle. Check the live
 * rows, excluding padding after the last row. Synthetic guest readers have
 * no page table. A GPU write establishes a new generation for the target. */
static int eng_target_stale(u32 loc, u32 off, u32 pitch, u32 row, u32 h, u32 gen)
{
    if (!gen || !h || !row || gen == g_guest_gen || !eng_guest_ea(loc, off)) return 0;
    const u64 span = (u64)(h - 1u) * (pitch ? pitch : row) + row;
    if (span <= UINT32_MAX && !eng_pages_dirty(loc, off, (u32)span, gen)) return 0;
    static u32 logs;
    if (PS3_LOG_FIRST(logs, 12))
        fprintf(stderr, "[RSX alias] guest newer %u:%08x pitch=%u row=%u h=%u\n",
                loc, off, pitch, row, h);
    return 1;
}

static int eng_color_stale(const eng_surface* s)
{
    return eng_target_stale(s->location, s->offset, s->pitch,
                            s->w * eng_transfer_bpp(s->fmt), s->h, s->guest_gen);
}

static int eng_depth_stale(const eng_zdepth* z)
{
    const u32 w = z->used_w < z->w ? z->used_w : z->w;
    const u32 h = z->used_h < z->h ? z->used_h : z->h;
    return eng_target_stale(z->location, z->offset, z->pitch,
                            w * (z->zfmt == 1u ? 2u : 4u), h, z->guest_gen);
}

static u32 eng_surface_at(""",
)
replace(
    engine,
    r"""            if (g.surfaces[i].guest_gen) {
                const u32 tex_ea = eng_guest_ea(t.location, t.offset);
                if (tex_ea &&
                    g_guest_page_gen[(tex_ea >> 12) & ((1u << 20) - 1u)] > g.surfaces[i].guest_gen) {
                    surface_at = -1;
                    break;
                }
            }
""",
    r"""            if (eng_color_stale(&g.surfaces[i])) {
                surface_at = -1;
                break;
            }
""",
)
replace(
    engine,
    'z->offset != t.offset || !z->depth_serial)',
    r"""z->offset != t.offset || !z->depth_serial ||
                is_dxt || eng_depth_stale(z))""",
)
replace(
    engine,
    'if (!z->handle || !z->had_write) return 0;',
    'if (!z->handle || !z->had_write || eng_depth_stale(z)) return 0;',
)
replace(
    engine,
    'if (ss->fmt != RSX_BE_FMT_R8G8B8A8 || !ss->color_serial || (base_xb % 4u) != 0)',
    r"""if (ss->fmt != RSX_BE_FMT_R8G8B8A8 || !ss->color_serial ||
            (base_xb % 4u) != 0 || eng_color_stale(ss))""",
)
replace(
    engine,
    'if (zy >= z->h || zxb >= z->w * 4u || (zxb % 4u) != 0) continue;',
    r"""if (zy >= z->h || zxb >= z->w * 4u || (zxb % 4u) != 0 ||
                eng_depth_stale(z)) continue;""",
)
replace(
    engine,
    r"""    if (slot == ENG_INVALID) {
        if (eng_coherence_log())""",
    r"""    if (slot == ENG_INVALID || eng_color_stale(&g.surfaces[slot])) {
        if (eng_coherence_log())""",
)
replace(
    engine,
    'ps3_guest_stamp(ea, pitch * h);',
    'ps3_guest_stamp(ea, pitch * (h - 1u) + bytes);',
)
replace(
    engine,
    r"""    s->handle = handle;
    s->color_serial""",
    r"""    s->handle = handle;
    s->pitch = pitch;
    s->color_serial""",
)
replace(
    engine,
    r"""    if (g.n_textures < ENG_MAX_TEXTURES) {
        index = g.n_textures++;""",
    r"""    /* Publish only a successful upload. A zero handle used to poison the
     * key forever and leave a duplicate hash slot on later eviction. */
    if (g.n_textures < ENG_MAX_TEXTURES) {
        index = g.n_textures;""",
)
replace(
    engine,
    r"""    if (e.handle && evicted) g.be->texture_release(g.be->user, evicted);
    if (e.handle || !evicted) {
        g.textures[index] = e;
        if (evicted) eng_tex_ht_rebuild();
        else g.tex_ht[ht_slot] = (u16)(index + 1u);
    }
""",
    r"""    if (!e.handle) return 0;
    if (evicted) g.be->texture_release(g.be->user, evicted);
    else g.n_textures++;
    g.textures[index] = e;
    if (evicted) eng_tex_ht_rebuild();
    else g.tex_ht[ht_slot] = (u16)(index + 1u);
""",
)
replace(
    engine,
    '                    e->guest_gen = g_guest_gen;',
    '                    if (hash == e->content_hash) e->guest_gen = g_guest_gen;',
)
replace(
    engine,
    '                        e->content_hash = hash;',
    r"""                        e->content_hash = hash;
                        e->guest_gen = g_guest_gen;""",
)
replace(
    engine,
    r"""                        e->prompt_gen = __atomic_load_n(&s_prompt_gen, __ATOMIC_RELAXED);
                    }""",
    r"""                        e->prompt_gen = __atomic_load_n(&s_prompt_gen, __ATOMIC_RELAXED);
                    } else {
                        e->guest_gen = 0; /* Retry the changed payload next frame. */
                    }""",
)
replace(
    engine,
    'if (g.n_surfaces >= ENG_MAX_SURFACES) return ENG_INVALID;',
    r"""if (g.n_surfaces >= ENG_MAX_SURFACES) {
            static u32 reports;
            if (PS3_LOG_FIRST(reports, 2)) fprintf(stderr, "[RSX limit] surfaces=%u\n", g.n_surfaces);
            return ENG_INVALID;
        }""",
)
replace(
    engine,
    'if (g.n_zdepths >= ENG_MAX_ZDEPTHS) return ENG_INVALID;',
    r"""if (g.n_zdepths >= ENG_MAX_ZDEPTHS) {
            static u32 reports;
            if (PS3_LOG_FIRST(reports, 2)) fprintf(stderr, "[RSX limit] zdepths=%u\n", g.n_zdepths);
            return ENG_INVALID;
        }""",
)
replace(
    engine,
    'if (g.n_pipelines >= ENG_MAX_PIPELINES) return 0;',
    r"""if (g.n_pipelines >= ENG_MAX_PIPELINES) {
        static u32 reports;
        if (PS3_LOG_FIRST(reports, 2)) fprintf(stderr, "[RSX limit] pipelines=%u\n", g.n_pipelines);
        return 0;
    }""",
)
replace(
    backend,
    r"""        const u32 snap = eng_depth_snapshot(user, depth, (u32)[src width],
                                                        (u32)[src height]);
        if (!snap) return -1;
        eng_encode_and_commit(nil);
        if (!s_eng_checked_completed) { eng_obj_release(user, snap); return -1; }
        id<MTLTexture> resolved = eng_obj(snap);
        id<MTLCommandBuffer> cb = [s_queue commandBuffer];
        id<MTLBlitCommandEncoder> blit = [cb blitCommandEncoder];
        if (!resolved || [resolved pixelFormat] != MTLPixelFormatR32Float || !cb || !blit) {
            [blit endEncoding]; eng_obj_release(user, snap); return -1;
        }
        [blit copyFromTexture:resolved sourceSlice:0 sourceLevel:0
                sourceOrigin:MTLOriginMake(x, y, 0) sourceSize:MTLSizeMake(w, h, 1)
                    toBuffer:staging destinationOffset:0
         destinationBytesPerRow:copy_pitch destinationBytesPerImage:copy_pitch * h];
        [blit endEncoding];
""",
    r"""        /* submit_and_wait has already fenced these draws. The private
         * Depth32Float_Stencil8 depth plane is float32. Copy it directly
         * without a second render pass, R32Float target or extra fence. */
        if (!s_eng_checked_completed) return -1;
        id<MTLCommandBuffer> cb = [s_queue commandBuffer];
        id<MTLBlitCommandEncoder> blit = [cb blitCommandEncoder];
        if (!blit) return -1;
        [blit copyFromTexture:src sourceSlice:0 sourceLevel:0
                sourceOrigin:MTLOriginMake(x, y, 0) sourceSize:MTLSizeMake(w, h, 1)
                    toBuffer:staging destinationOffset:0
         destinationBytesPerRow:copy_pitch destinationBytesPerImage:copy_pitch * h
                     options:MTLBlitOptionDepthFromDepthStencil];
        [blit endEncoding];
""",
)
replace(
    backend,
    r"""        eng_obj_release(user, snap);
        return ok""",
    '        return ok',
)

# 1.0.14: publish writes after the copy. Only the renderer advances time.
# Repeated guest stores within an epoch don't contend on a global increment.
epoch_header = root / "include/ps3emu/ios_guest_epoch.h"
epoch_header.write_text(r"""#pragma once
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif
#ifdef IOS_DEFINE_GUEST_EPOCH
uint64_t g_guest_gen = 1;
uint64_t g_guest_page_gen[1u << 20];
uint64_t g_vram_line_gen[1u << 21];
#else
extern uint64_t g_guest_gen;
extern uint64_t g_guest_page_gen[1u << 20];
extern uint64_t g_vram_line_gen[1u << 21];
#endif

static inline uint64_t ios_gpu_epoch(void)
{
    return __atomic_fetch_add(&g_guest_gen, 1ull, __ATOMIC_ACQ_REL);
}

static inline void ios_publish_epoch(uint64_t* slot, uint64_t gen)
{
    uint64_t old = __atomic_load_n(slot, __ATOMIC_RELAXED);
    while (old < gen && !__atomic_compare_exchange_n(slot, &old, gen, 1,
                                                     __ATOMIC_RELEASE, __ATOMIC_RELAXED)) {}
}

static inline void ios_stamp_range(uint32_t ea, uint32_t n)
{
    if (!n) return;
    const uint64_t gen = __atomic_load_n(&g_guest_gen, __ATOMIC_ACQUIRE);
    const uint64_t end = (uint64_t)ea + n - 1u;
    const uint32_t last = end > UINT32_MAX ? UINT32_MAX : (uint32_t)end;
    for (uint32_t p = ea >> 12; p <= (last >> 12); ++p) {
        /* The port maps 256 MiB of RSX LOCAL at 0xc0000000. Two allocations
         * may share a page. Retain 128-byte detail for boundary checks. */
        if ((p >> 16) == 12u) {
            const uint32_t lo = (p == (ea >> 12)) ? ((ea & 4095u) >> 7) : 0u;
            const uint32_t hi = (p == (last >> 12)) ? ((last & 4095u) >> 7) : 31u;
            for (uint32_t i = lo; i <= hi; ++i)
                ios_publish_epoch(&g_vram_line_gen[((p & 65535u) << 5) + i], gen);
        }
        ios_publish_epoch(&g_guest_page_gen[p], gen);
    }
}

static inline int ios_range_dirty(uint32_t ea, uint32_t n, uint64_t gen)
{
    if (!n || !gen || (uint64_t)ea + n - 1u > UINT32_MAX) return 1;
    const uint32_t last = ea + n - 1u;
    for (uint32_t p = ea >> 12; p <= (last >> 12); ++p) {
        if (__atomic_load_n(&g_guest_page_gen[p], __ATOMIC_ACQUIRE) <= gen) continue;
        if ((p >> 16) != 12u || (p != (ea >> 12) && p != (last >> 12))) return 1;
        const uint32_t lo = (p == (ea >> 12)) ? ((ea & 4095u) >> 7) : 0u;
        const uint32_t hi = (p == (last >> 12)) ? ((last & 4095u) >> 7) : 31u;
        for (uint32_t i = lo; i <= hi; ++i)
            if (__atomic_load_n(&g_vram_line_gen[((p & 65535u) << 5) + i],
                                __ATOMIC_ACQUIRE) > gen) return 1;
    }
    return 0;
}
#ifdef __cplusplus
}
#endif
""", encoding="utf-8", newline="\n")

epoch_defs = '#define IOS_DEFINE_GUEST_EPOCH\n#include "ps3emu/ios_guest_epoch.h"'
replace(loader, "uint32_t g_guest_page_gen[1u << 20];\nuint32_t g_guest_gen = 1;", epoch_defs)
epoch_fixture = root / "libs/video/tests/test_rsx_draw_engine.c"
replace(epoch_fixture, "uint32_t g_guest_page_gen[1u << 20];\nuint32_t g_guest_gen = 1;", epoch_defs)
for path in (loader, epoch_fixture):
    replace(path, """    uint32_t p = ea >> 12, pe = (ea + (n ? n - 1u : 0u)) >> 12;
    for (; p <= pe; ++p) g_guest_page_gen[p & ((1u << 20) - 1u)] = ++g_guest_gen;""",
            "    ios_stamp_range(ea, n);")

# Keep the reservation protocol intact. Stamp the bytes after memcpy.
source = loader.read_text(encoding="utf-8")
start = source.index("#define VM_WRITE_STAMP(a, n)")
stop = source.index("#define VM_WRITE_COH(a, src, n)", start)
replace(loader, source[start:stop], "")
replace(loader, "        VM_WRITE_STAMP(a, n);", "        /* Publish after copying. */")
replace(loader, "            memcpy(vm_base + (uint32_t)(a), (src), (n));                      \\\n        }                                                                     \\\n    } while (0)",
        "            memcpy(vm_base + (uint32_t)(a), (src), (n));                      \\\n        }                                                                     \\\n        ios_stamp_range((uint32_t)(a), (uint32_t)(n));                       \\\n    } while (0)")

replace(engine, "extern uint32_t g_guest_gen;\nextern uint32_t g_guest_page_gen[1u << 20];",
        '#include "ps3emu/ios_guest_epoch.h"')
source = engine.read_text(encoding="utf-8")
assert source.count("u32 guest_gen;") == 3
source = source.replace("u32 guest_gen;", "u64 guest_gen;")
source = source.replace("const u32 gen = g_guest_gen;", "const u64 gen = ios_gpu_epoch();")
source = source.replace("gen == g_guest_gen || ", "")
source = source.replace("u32 row, u32 h, u32 gen)", "u32 row, u32 h, u64 gen)")
source = source.replace("guest_gen = g_guest_gen;", "guest_gen = ios_gpu_epoch();")
engine.write_text(source, encoding="utf-8", newline="\n")
replace(
    engine,
    r"""static int eng_pages_dirty(u32 location, u32 offset, u32 span, u32 gen)
{
    const u32 ea = eng_guest_ea(location, offset);
    if (!ea || !span || !gen) return 1;
    u32 p = ea >> 12;
    const u32 pe = (ea + (span - 1u)) >> 12;
    for (; p <= pe; ++p)
        if (g_guest_page_gen[p & ((1u << 20) - 1u)] > gen)
            return 1;
    return 0;
}

""",
    r"""static int eng_pages_dirty(u32 location, u32 offset, u32 span, u64 gen)
{
    const u32 ea = eng_guest_ea(location, offset);
    return !ea || ios_range_dirty(ea, span, gen);
}

""",
)
replace(
    engine,
    '    u32 prompt_gen;',
    r"""    u32 levels;
    u32 prompt_gen;""",
)
replace(
    engine,
    'e->cubemap != (u32)(cube != 0) || e->depth != depth)',
    'e->cubemap != (u32)(cube != 0) || e->depth != depth || e->levels != levels)',
)
replace(
    engine,
    '    e.width = w; e.height = h; e.pitch = pitch;',
    '    e.width = w; e.height = h; e.pitch = pitch; e.levels = levels;',
)
replace(
    engine,
    r"""        if (e->handle && e->last_hash_frame != g.frames) {
            const int dirty = eng_pages_dirty(location, offset, span, e->guest_gen);""",
    r"""        /* A DMA can replace a local texture between two draws of one frame. */
        const int dirty = eng_pages_dirty(location, offset, span, e->guest_gen);
        if (e->handle && (e->last_hash_frame != g.frames ||
                          (dirty && location == RSX_LOCATION_LOCAL && !s_guest_reader))) {""",
)

# Capture the epoch before hashing so concurrent uploads remain visible.
replace(engine, "                int readable = 0;\n                u64 hash = e->content_hash;",
        "                const u64 observed = ios_gpu_epoch();\n                int readable = 0;\n                u64 hash = e->content_hash;")
replace(engine, "if (hash == e->content_hash) e->guest_gen = ios_gpu_epoch();",
        "if (hash == e->content_hash) e->guest_gen = observed;")
replace(engine, "                        e->guest_gen = ios_gpu_epoch();",
        "                        e->guest_gen = observed;")
replace(
    backend,
    r"""            [e setViewport:(MTLViewport){ (double)dx, (double)dy, (double)dw, (double)dh, 0.0, 1.0 }];
            [e setScissorRect:(MTLScissorRect){ dx, dy, dw, dh }];
            [e setRenderPipelineState:pso];
            [e setVertexBytes:r->blit_uv length:sizeof r->blit_uv atIndex:0];
            [e setFragmentTexture:src atIndex:0];
            [e setFragmentSamplerState:((!is_depth && r->blit_linear) ? s_eng_linear_sampler : s_eng_point_sampler)
                               atIndex:0];
            [e drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
""",
    r"""            /* NV3089 emits adjacent strips. Keep the same attachment in
             * tile memory, preserving every rectangle, UV and sampler. */
            [e setRenderPipelineState:pso];
            [e setFragmentTexture:src atIndex:0];
            for (;;) {
                [e setViewport:(MTLViewport){ (double)dx, (double)dy, (double)dw, (double)dh, 0.0, 1.0 }];
                [e setScissorRect:(MTLScissorRect){ dx, dy, dw, dh }];
                [e setVertexBytes:r->blit_uv length:sizeof r->blit_uv atIndex:0];
                [e setFragmentSamplerState:((!is_depth && r->blit_linear) ? s_eng_linear_sampler : s_eng_point_sampler)
                                   atIndex:0];
                [e drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
                if (i >= s_eng_rec_count || src == dst) break;
                const EngRecord* next = &s_eng_rec[i];
                if (next->kind != r->kind || next->rt[0] != r->rt[0] ||
                    (is_depth ? next->depth != r->depth : next->resolve_dst != r->resolve_dst) ||
                    next->blit_dst_rect[0] != dx + dw || next->blit_dst_rect[1] != dy ||
                    next->blit_dst_rect[3] != dh || !next->blit_dst_rect[2] ||
                    dx + dw + next->blit_dst_rect[2] > tw) break;
                dx += dw;
                dw = next->blit_dst_rect[2];
                r = next;
                ++i;
            }
""",
)
replace(
    backend,
    r"""        id<MTLBuffer> staging = [s_dev newBufferWithLength:copy_pitch * h
                                                 options:MTLResourceStorageModeShared];""",
    r"""        /* Synchronous readbacks finish copying before the next allocation. */
        id<MTLBuffer> staging = eng_readback_staging(copy_pitch * h);""",
)
replace(
    backend,
    r"""    id<MTLTexture> src = eng_obj(depth);
    if (!s_dev || !s_queue""",
    r"""    (void)user;
    id<MTLTexture> src = eng_obj(depth);
    if (!s_dev || !s_queue""",
)

# 1.0.15: keep the title's dynamic portrait by guest identity. Only an
# actual colour producer (draw or resolve) publishes a replacement.
replace(engine, "    u32 feedback;          /* last immutable own-target copy, engine-owned */",
        """    u32 feedback;          /* last immutable own-target copy, engine-owned */
    u32 portrait;          /* retained battle image, may equal handle */
    u32 selector;          /* independent selection image at the same guest EA */""")
replace(engine, "    if (s->handle) g.be->color_target_release(g.be->user, s->handle);",
        """    if (s->handle && s->handle != s->portrait && s->handle != s->selector)
        g.be->color_target_release(g.be->user, s->handle);""")
replace(engine, "static int eng_color_stale(const eng_surface* s)",
        r"""/* 1.0.16: the game uses both 832 and 1024 byte rows for a 200px
 * portrait. Metal samples the rendered image by normalized UV, so the
 * guest padding is not part of its identity. */
static int eng_portrait_pitch(u32 pitch)
{
    return !pitch || (pitch >= 200u * 4u && !(pitch & 3u));
}

/* The selector renders the customized model before the battle HUD
 * exists. Retain by layout and address, never by a fixed VRAM offset. */
static int eng_selector_layout(u32 w, u32 h)
{
    return w == 552 && h == 308;
}

static void eng_publish_portrait(eng_surface* s)
{
    const int selector = eng_selector_layout(s->w, s->h);
    if (selector) {
        if (s->pitch != 2560) return;
    } else if (s->w != 200 || s->h != 200 || !eng_portrait_pitch(s->pitch)) {
        return;
    }
    if (s->location != RSX_LOCATION_LOCAL || s->fmt != RSX_BE_FMT_R8G8B8A8 ||
        !s->handle) return;
    u32* image = selector ? &s->selector : &s->portrait;
    if (*image == s->handle) return;
    if (*image) g.be->color_target_release(g.be->user, *image);
    *image = s->handle;
    static u32 reports[2];
    if (PS3_LOG_FIRST(reports[selector], 12))
        fprintf(stderr, "[RSX portrait] render off=%08x target=%u host=%ux%u pitch=%u role=%s\n",
                s->offset, s->handle, s->host_w, s->host_h, s->pitch,
                selector ? "selector" : "battle");
}

static int eng_color_stale(const eng_surface* s)""")
replace(engine, "    return eng_target_stale(s->location, s->offset, s->pitch,",
        """    if (s->portrait && s->portrait == s->handle) return 0;
    if (s->selector && s->selector == s->handle) return 0;
    return eng_target_stale(s->location, s->offset, s->pitch,""")
replace(engine, "    dst_s->guest_gen = ios_gpu_epoch();",
        """    dst_s->guest_gen = ios_gpu_epoch();
    if (!is_depth_src) eng_publish_portrait(dst_s);""")
replace(engine, "    if (rs.color_mask) eng_surfaces_wrote(targets, n_targets);",
        """    if (rs.color_mask) {
        eng_surfaces_wrote(targets, n_targets);
        for (u32 k = 0; k < n_targets; ++k)
            eng_publish_portrait(&g.surfaces[targets[k]]);
    }""")
replace(engine, "        int sampled = -1, own = 0, surface_at = -1;",
        """        int sampled = -1, own = 0, surface_at = -1;
        u32 portrait = 0;
        int selector = 0;""")
replace(engine, "            if (own) break;\n            if (is_dxt) {",
        """            if (own) break;
            if (g.surfaces[i].selector && eng_selector_layout(t.width, t.height) &&
                t.dimension == 2 && !t.cubemap && t.depth <= 1 &&
                base_fmt == RSX_TEX_FMT_A8R8G8B8 && (!t.pitch || t.pitch >= 552u * 4u)) {
                selector = 1;
                portrait = g.surfaces[i].selector;
                break;
            }
            if (g.surfaces[i].selector && !is_dxt) {
                static u32 other_views;
                if (PS3_LOG_FIRST(other_views, 6))
                    fprintf(stderr, "[RSX portrait] selector view off=%08x size=%ux%u pitch=%u fmt=%x\\n",
                            t.offset, t.width, t.height, t.pitch, t.format);
            }
            if (g.surfaces[i].portrait && t.width == 200 && t.height == 200 &&
                t.dimension == 2 && !t.cubemap && t.depth <= 1 &&
                base_fmt == RSX_TEX_FMT_A8R8G8B8 && eng_portrait_pitch(t.pitch)) {
                portrait = g.surfaces[i].portrait;
                break;
            }
            if (is_dxt) {""")
replace(engine, "        /* The depth at this address, when it was written after any colour",
        r"""        if (portrait) {
            const u32 view = g.be->surface_view
                ? g.be->surface_view(g.be->user, portrait, t.remap & 0xffffu, t.format) : 0;
            textures[u] = view ? view : portrait;
            static u32 samples[2];
            if (PS3_LOG_FIRST(samples[selector], 8))
                fprintf(stderr, "[RSX portrait] sample off=%08x target=%u remap=%04x unit=%u pitch=%u role=%s\n",
                        t.offset, portrait, t.remap & 0xffffu, u, t.pitch,
                        selector ? "selector" : "battle");
            continue;
        }
        if (((t.width == 200 && t.height == 200) || eng_selector_layout(t.width, t.height)) &&
            !own && !is_dxt) {
            static u32 reports;
            if (PS3_LOG_FIRST(reports, 12))
                fprintf(stderr, "[RSX portrait] lookup %u:%08x pitch=%u fmt=%x surface=%d\n",
                        t.location, t.offset, t.pitch, t.format, sampled);
        }
        /* The depth at this address, when it was written after any colour""")
replace(engine, "        if (g.surfaces[i].handle) g.be->color_target_release(g.be->user, g.surfaces[i].handle);",
        """        if (g.surfaces[i].selector && g.surfaces[i].selector != g.surfaces[i].handle)
            g.be->color_target_release(g.be->user, g.surfaces[i].selector);
        if (g.surfaces[i].portrait && g.surfaces[i].portrait != g.surfaces[i].handle)
            g.be->color_target_release(g.be->user, g.surfaces[i].portrait);
        if (g.surfaces[i].handle) g.be->color_target_release(g.be->user, g.surfaces[i].handle);""")

# Decode only sampled descriptors in the binding pass. Shader specialization
# still sees the complete register file.
replace(engine, """        rsx_dsp_texture t;
        rsx_dsp_get_texture(&g.rsx, u, &t);
        /* A unit left enabled""",
        """        if (!(tex_used & (1u << u))) continue;
        rsx_dsp_texture t;
        rsx_dsp_get_texture(&g.rsx, u, &t);
        /* A unit left enabled""")
replace(engine, "        if (!t.enabled || !((tex_used >> u) & 1u)) continue;",
        "        if (!t.enabled) continue;")

# Every draw in one encoder uses the same staged buffer. Rebind the
# resource on encoder creation, then update only offsets.
replace(backend, "    u8 vp_valid, sc_valid, vs_cb_bound, ps_cb_bound;",
        "    u8 vp_valid, sc_valid, vs_cb_bound, ps_cb_bound, vb_bound;")
replace(backend, "    es->vs_cb_bound = 0;", "    es->vb_bound = 0;\n    es->vs_cb_bound = 0;")
replace(backend, "    [enc setVertexBuffer:stage offset:r->vb_off atIndex:MTL_VB_INDEX];",
        """    if (es->vb_bound) {
        [enc setVertexBufferOffset:r->vb_off atIndex:MTL_VB_INDEX];
    } else {
        [enc setVertexBuffer:stage offset:r->vb_off atIndex:MTL_VB_INDEX];
        es->vb_bound = 1;
    }""")
replace(backend, "        [enc setVertexBuffer:stage offset:r->vs_cb_off atIndex:0];",
        """        if (es->vs_cb_bound) [enc setVertexBufferOffset:r->vs_cb_off atIndex:0];
        else [enc setVertexBuffer:stage offset:r->vs_cb_off atIndex:0];""")
replace(backend, "        [enc setFragmentBuffer:stage offset:r->ps_cb_off atIndex:1];",
        """        if (es->ps_cb_bound) [enc setFragmentBufferOffset:r->ps_cb_off atIndex:1];
        else [enc setFragmentBuffer:stage offset:r->ps_cb_off atIndex:1];""")
replace(backend, "    for (u32 i = 0; i < s_eng_view_count; i++)\n        if (s_eng_view[i].surface == surface",
        """    /* Identity ARGB remaps need no view of an RGBA render target. */
    if ((rsx_format & 0x9fu) == 0x85u && (!remap || remap == 0xaae4u))
        return surface;
    for (u32 i = 0; i < s_eng_view_count; i++)
        if (s_eng_view[i].surface == surface""")

# A retained handle still points to mutable pixels. When this target is
# cleared again, let the new pass draw into fresh storage. The first colour
# draw publishes it and retires the old image in Metal command order.
replace(
    engine,
    """        for (u32 i = 0; i < n_targets; i++)
            g.be->clear_color(g.be->user, g.surfaces[targets[i]].handle, rgba);""",
    """        for (u32 i = 0; i < n_targets; i++) {
            eng_surface* s = &g.surfaces[targets[i]];
            if (s->handle && (s->portrait == s->handle || s->selector == s->handle)) {
                const u32 next = g.be->color_target_create(
                    g.be->user, s->fmt, s->host_w, s->host_h, NULL, 0);
                if (next) s->handle = next;
            }
            g.be->clear_color(g.be->user, s->handle, rgba);
        }""",
)

# A 640-wide scratch target can share the selector's padded row pitch.
# Its normalized coordinates would sample the wrong extent for the avatar.
replace(
    engine,
    "                 (pitch && s->pitch == pitch && s->w >= want_w && s->h >= want_h)))",
    """                 (pitch && s->pitch == pitch && s->w >= want_w && s->h >= want_h &&
                  !(location == RSX_LOCATION_LOCAL && pitch == 2560 &&
                    (eng_selector_layout(want_w, want_h) || eng_selector_layout(s->w, s->h))))))""",
)
replace(engine, "static u32 eng_surface_get(u32 location, u32 offset, u32 want_w, u32 want_h,",
        """static int eng_selector_layout(u32 w, u32 h);

static u32 eng_surface_get(u32 location, u32 offset, u32 want_w, u32 want_h,""")

# 1.0.18: expose only savedata through Files. Keep trophies, installed
# game data, ROM extraction and the cache in Application Support.
replace(
    root / "libs/system/cellSaveData.c",
    '    const char* env = getenv("PS3_GAMEDATA_ROOT");',
    """    const char* saves = getenv("PS3_SAVEDATA_ROOT");
    if (saves && *saves) {
        snprintf(s_save_root, sizeof(s_save_root), "%s", saves);
        return;
    }
    const char* env = getenv("PS3_GAMEDATA_ROOT");""",
)

# Direct filesystem calls must see the same slots as cellSaveData.
for source, signature, guest, output, capacity in (
    (ppu_fs, "static void host_path(char* out, size_t cap, const char* guest)", "guest", "out", "cap"),
    (root / "runtime/syscalls/sys_fs.c",
     "void sys_fs_translate_path(const char* ps3_path, char* host_path, int host_path_size)",
     "ps3_path", "host_path", "(size_t)host_path_size"),
):
    begin = signature + "\n{"
    replace(source, begin, begin + f"""
    static const char save_prefix[] = "/dev_hdd0/home/00000001/savedata";
    const size_t prefix_len = sizeof(save_prefix) - 1;
    if (strncmp({guest}, save_prefix, prefix_len) == 0 &&
        ({guest}[prefix_len] == '/' || {guest}[prefix_len] == 0)) {{
        const char* saves = getenv("PS3_SAVEDATA_ROOT");
        if (saves && *saves) {{
            snprintf({output}, {capacity}, "%s%s", saves, {guest} + prefix_len);
            return;
        }}
    }}""")
