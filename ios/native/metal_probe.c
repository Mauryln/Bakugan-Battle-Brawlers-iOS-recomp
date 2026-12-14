#include "metal_probe.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#ifndef BAKUGAN_HAS_GUEST
// The standalone renderer has no PPU loader to own its coherence counters.
#define IOS_DEFINE_GUEST_EPOCH
#include "ps3emu/ios_guest_epoch.h"
#endif

#include "rsx_commands.h"
#include "rsx_metal_backend.h"
#include "rsx_shader_msl.h"

void bakugan_metal_attach_layer(void* layer);
void bakugan_metal_probe_mode(int enabled);

#ifndef BAKUGAN_HAS_GUEST
uint8_t* vm_base;

int bakugan_ios_realtime_cutscene(void)
{
    return 0;
}

// The launcher probe has no guest RAM.
void ps3_guest_stamp(uint32_t ea, uint32_t size)
{
    (void)ea;
    (void)size;
}
#endif

static void clear_rsx_surface(rsx_state* state)
{
    rsx_state_init(state);
    rsx_process_method(state, NV4097_SET_COLOR_CLEAR_VALUE, 0xff164c70u);
    rsx_process_method(state, NV4097_CLEAR_SURFACE, 0xf0u);
    rsx_metal_backend_present();
}

const char* bakugan_metal_probe(void* layer)
{
    fprintf(stderr, "[probe] Starting RSX → Metal test\n");
    if (!rsx_hlsl_to_msl_available())
        return "Falta el traductor de shaders RSX a Metal.";

    rsx_state* state = calloc(1, sizeof *state);
    if (!state)
        return "No hay memoria para preparar la prueba RSX.";

    // Feed the legacy callback directly. A full game drives the FIFO.
    bakugan_metal_probe_mode(1);
    bakugan_metal_attach_layer(NULL);
    int ready = rsx_metal_backend_init(64, 64, "RSX probe") == 0;
    uint32_t pixel = 0;
    if (ready) {
        clear_rsx_surface(state);
        pixel = rsx_metal_backend_readback_center();
    }
    fprintf(stderr, "[probe] Offscreen init=%d pixel=0x%08x expected=0xff164c70\n", ready, pixel);
    rsx_metal_backend_shutdown();
    if (!ready || pixel != 0xff164c70u) {
        bakugan_metal_probe_mode(0);
        free(state);
        return "Falló la comprobación del píxel RSX en Metal.";
    }

    bakugan_metal_attach_layer(layer);
    ready = rsx_metal_backend_init(1280, 720, "Bakugan Battle Brawlers") == 0;
    fprintf(stderr, "[probe] Visible surface init=%d\n", ready);
    if (ready)
        clear_rsx_surface(state);
    else
        bakugan_metal_close_probe();

    bakugan_metal_probe_mode(0);
    free(state);
    return ready ? NULL : "Metal no pudo inicializar la vista de iOS.";
}

void bakugan_metal_close_probe(void)
{
    rsx_metal_backend_shutdown();
    bakugan_metal_attach_layer(NULL);
}
