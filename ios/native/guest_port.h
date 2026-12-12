#ifndef BAKUGAN_IOS_GUEST_PORT_H
#define BAKUGAN_IOS_GUEST_PORT_H

#ifdef __cplusplus
extern "C" {
#endif

int bakugan_ios_start_guest(void* layer, const char* elf, const char* data);
void bakugan_ios_set_foreground(int foreground);
int bakugan_ios_in_foreground(void);

#ifdef __cplusplus
}
#endif

#endif
