#include "guest_port.h"
#include "ios_savedata.h"
#include "cutscene_pacing.h"

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>

#include "input_bridge.h"
#include <cstdint>

extern "C" int bakugan_ios_run_guest(int argc, char** argv);
extern "C" void bakugan_metal_attach_layer(void* layer);
extern "C" int bakugan_ios_gc_set_rumble(uint32_t port_no, uint16_t lo, uint16_t hi, void* userdata);
extern "C" void bakugan_ios_gc_stop_all_rumble(void);
typedef int (*ps3_host_pad_actuator)(uint32_t port_no, uint16_t lo, uint16_t hi, void* userdata);
extern "C" void ps3_pad_set_host_actuator(ps3_host_pad_actuator actuator, void* userdata);

extern "C" int bakugan_ios_realtime_cutscene(void)
{
    return bakugan::realtime_cutscene_active();
}

namespace {
std::atomic<bool> foreground{true};
}

extern "C" int bakugan_ios_prepare_saves(const char* data, const char* game)
{
    if (!data || !game) return 0;
    try {
        const auto saves = bakugan::prepare_ios_savedata(data, game);
        if (saves.native().size() >= 1024 || setenv("PS3_SAVEDATA_ROOT", saves.c_str(), 1) != 0)
            return 0;
        std::fprintf(stderr, "[savedata] Documents/game/%s ready\n", bakugan::IOS_SAVE_PATH);
        return 1;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "[savedata] Could not prepare saves: %s\n", error.what());
        return 0;
    }
}

extern "C" int bakugan_ios_start_guest(void* layer, const char* elf, const char* data)
{
    std::error_code error;
    const std::filesystem::path root(data);
    const auto hdd0 = root / "dev_hdd0";
    const auto hdd1 = root / "dev_hdd1";
    for (const auto& folder : {hdd0, hdd1}) {
        std::filesystem::create_directories(folder, error);
        if (error) {
            std::fprintf(stderr, "[guest] Could not create %s: %s\n", folder.filename().c_str(),
                         error.message().c_str());
            return 2;
        }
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
    ps3_pad_set_host_actuator(bakugan_ios_gc_set_rumble, nullptr);

    char name[] = "BakuganMetal";
    char option[] = "--game";
    std::string path(elf);
    char* argv[] = {name, option, path.data(), nullptr};
    const int status = bakugan_ios_run_guest(3, argv);
    bakugan_ios_gc_stop_all_rumble();
    ps3_pad_set_host_actuator(nullptr, nullptr);
    bakugan_metal_attach_layer(nullptr);
    return status;
}

extern "C" void bakugan_ios_set_foreground(int active) {
    foreground.store(active != 0);
    if (!active) bakugan_ios_gc_stop_all_rumble();
}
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

