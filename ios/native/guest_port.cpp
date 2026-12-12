#include "guest_port.h"

#include <atomic>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>

#include "input_bridge.h"

extern "C" int bakugan_ios_run_guest(int argc, char** argv);
extern "C" void bakugan_metal_attach_layer(void* layer);

namespace {
std::atomic<bool> foreground{true};
}

extern "C" int bakugan_ios_start_guest(void* layer, const char* elf, const char* data)
{
    std::error_code error;
    const std::filesystem::path root(data);
    const auto hdd0 = root / "dev_hdd0";
    const auto hdd1 = root / "dev_hdd1";
    for (const auto& folder : {hdd0, hdd1}) {
        std::filesystem::create_directories(folder, error);
        if (error)
            return 2;
    }

    setenv("PS3_GAMEDATA_ROOT", data, 1);
    setenv("PS3_HDD0_ROOT", hdd0.c_str(), 1);
    setenv("PS3_HDD1_ROOT", hdd1.c_str(), 1);
    setenv("PS3_INTERNAL", "720", 1);
    setenv("PS3_VERBOSE", "0", 1);
    setenv("SPU_INTERP_UNLIFTED", "1", 1);
    setenv("RSX_ACCUM_FRAME", "1", 1);
    setenv("GCM_FULL_FRAMES", "1", 1);
    bakugan_metal_attach_layer(layer);

    char name[] = "BakuganMetal";
    char option[] = "--game";
    std::string path(elf);
    char* argv[] = {name, option, path.data(), nullptr};
    const int status = bakugan_ios_run_guest(3, argv);
    bakugan_metal_attach_layer(nullptr);
    return status;
}

extern "C" void bakugan_ios_set_foreground(int active) { foreground.store(active != 0); }
extern "C" int bakugan_ios_in_foreground(void) { return foreground.load(); }

// Native controllers use the runtime's SDL cellPad path. Windows-specific
// prompt, cursor and exit-dialog hooks stay neutral on the mobile host.
bool bakugan_input_gamepad_owns_port(unsigned) { return false; }
void bakugan_input_update_battle_prompt_port(int) {}
void bakugan_input_update_duel_prompt_ports(int, int) {}
void bakugan_input_update_pause_prompts() {}
int bakugan_input_pc_mouse_port() { return -1; }
bool bakugan_input_pc_mouse_enabled() { return false; }
void bakugan_input_observe_title_screen(bool) {}
player::ExitDialog::Selection bakugan_input_exit_selection() { return player::ExitDialog::Closed; }
extern "C" bool bakugan_input_pointer(float*, float*) { return false; }

// Title hooks query these Windows host values even when using SDL and Metal.
// The trial renderer uses the guest resolution and has no host video plane.
extern "C" int rsx_d3d12_backend_video_active() { return 0; }
extern "C" uint32_t rsx_d3d12_backend_render_scale() { return 1; }
