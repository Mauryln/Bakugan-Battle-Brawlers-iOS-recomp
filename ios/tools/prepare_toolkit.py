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
    '        "$<$<NOT:$<PLATFORM_ID:iOS>>:-framework AppKit>"\n',
)

backend = root / "libs/video/rsx_metal_backend.m"
replace(
    backend,
    "static NSWindow*           s_window;",
    """#if TARGET_OS_IPHONE
// The UIKit host owns the layer and sets it before starting the RSX thread.
static CAMetalLayer* s_host_layer;
static int s_host_probe;
static unsigned s_ios_present_frames;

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
        if (port_no == 0 &&
            !(data->button[CELL_PAD_BTN_OFFSET_DIGITAL1] & (CELL_PAD_CTRL_R3 | CELL_PAD_CTRL_L3))) {
            const uint64_t sens = atomic_load_explicit(&s_ios_touch_sensors, memory_order_relaxed);
            if (sens & (1ULL << 40)) {
                data->button[CELL_PAD_BTN_OFFSET_SENSOR_X] = (u16)(sens & 0x3FFu);
                data->button[CELL_PAD_BTN_OFFSET_SENSOR_Y] = (u16)((sens >> 10) & 0x3FFu);
                data->button[CELL_PAD_BTN_OFFSET_SENSOR_Z] = (u16)((sens >> 20) & 0x3FFu);
                data->button[CELL_PAD_BTN_OFFSET_SENSOR_G] = (u16)((sens >> 30) & 0x3FFu);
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

engine = root / "libs/video/rsx_draw_engine.c"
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
                } else if (sample && [_unused status] == MTLCommandBufferStatusCompleted) {
                    const u32* pixels = [sample contents];
                    fprintf(stderr, "[scanout] GPU frame=%u format=%lu samples=%08x,%08x,%08x\\n",
                            frame, (unsigned long)format, pixels[0], pixels[64], pixels[128]);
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
