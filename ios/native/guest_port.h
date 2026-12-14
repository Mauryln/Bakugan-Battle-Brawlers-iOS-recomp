#ifndef BAKUGAN_IOS_GUEST_PORT_H
#define BAKUGAN_IOS_GUEST_PORT_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

int bakugan_ios_prepare_saves(const char* data, const char* game);
int bakugan_ios_start_guest(void* layer, const char* elf, const char* data);
void bakugan_ios_set_foreground(int foreground);
int bakugan_ios_in_foreground(void);
void bakugan_ios_touch_button(uint16_t button, int pressed);
void bakugan_ios_touch_set_sticks(uint8_t lx, uint8_t ly, uint8_t rx, uint8_t ry);
void bakugan_ios_touch_set_sensors(int enabled, uint16_t sx, uint16_t sy, uint16_t sz, uint16_t sg);
void bakugan_ios_set_sixaxis_mode(int mode);
void bakugan_ios_touch_reset(void);
void bakugan_ios_set_mute(int muted);
int bakugan_ios_is_muted(void);
unsigned bakugan_ios_present_frame_count(void);
void bakugan_ios_sync_movie_mute(int muted);
void bakugan_metal_set_output_pixels(uint32_t w, uint32_t h);
const char* bakugan_ios_gpu_name(void);
double bakugan_ios_perf_sample(double* out_avg_ms, double* out_p95_ms, double* out_max_ms);

#ifdef __cplusplus
}
#endif

#endif
