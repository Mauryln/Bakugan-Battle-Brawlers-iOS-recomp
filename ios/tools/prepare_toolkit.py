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

void bakugan_metal_attach_layer(void* layer)
{
    s_host_layer = (__bridge CAMetalLayer*)layer;
}
#else
static NSWindow*           s_window;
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
# Return the same conservative result as POSIX if a diagnostic asks for the
# mapped region. The iOS boot path still checks guest ranges before access.
compat = root / "runtime/platform/win32_compat.c"
replace(
    compat,
    "#  include <mach/mach_vm.h>",
    """#  include <TargetConditionals.h>
#  if !TARGET_OS_IPHONE
#    include <mach/mach_vm.h>
#  endif""",
)
replace(
    compat,
    """#if defined(__APPLE__)
    /* mach_vm_region searches""",
    """#if defined(__APPLE__) && !TARGET_OS_IPHONE
    /* mach_vm_region searches""",
)
