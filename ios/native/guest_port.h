#ifndef BAKUGAN_IOS_GUEST_PORT_H
#define BAKUGAN_IOS_GUEST_PORT_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

int bakugan_ios_start_guest(void* layer, const char* elf, const char* data);
void bakugan_ios_set_foreground(int foreground);
int bakugan_ios_in_foreground(void);
void bakugan_ios_touch_button(uint16_t button, int pressed);
void bakugan_ios_touch_reset(void);

#ifdef __cplusplus
}
#endif

#endif
