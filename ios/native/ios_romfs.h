#ifndef BAKUGAN_IOS_ROMFS_H
#define BAKUGAN_IOS_ROMFS_H

#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#ifdef __cplusplus
extern "C" {
#endif

int bakugan_ios_romfs_mount(const char* img_path);
void bakugan_ios_romfs_unmount(void);
int bakugan_ios_romfs_is_mounted(void);

int bakugan_ios_romfs_lookup(const char* rel_path, uint32_t* out_idx, int* out_is_dir,
                             uint64_t* out_off, uint64_t* out_size);
ssize_t bakugan_ios_romfs_pread(uint64_t file_off, uint64_t file_size, uint64_t pos,
                                void* buf, size_t nbytes);
int bakugan_ios_romfs_dir_info(uint32_t dir_idx, uint32_t* out_first, uint32_t* out_count);
int bakugan_ios_romfs_entry_info(uint32_t idx, char* name_out, size_t cap,
                                 int* out_is_dir, uint64_t* out_size);
int bakugan_ios_romfs_read_all(const char* rel_path, uint8_t** out_buf, size_t* out_size);
int bakugan_ios_romfs_extract(const char* rel_path, const char* dst_path);

#ifdef __cplusplus
}
#endif

#endif
