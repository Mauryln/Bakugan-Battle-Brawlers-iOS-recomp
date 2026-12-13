#ifndef BAKUGAN_IOS_TEX_OVERRIDE_H
#define BAKUGAN_IOS_TEX_OVERRIDE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum {
    BAKUGAN_PROMPT_PLAYSTATION = 0,
    BAKUGAN_PROMPT_XBOX = 1,
    BAKUGAN_PROMPT_NINTENDO = 2,
};

void bakugan_ios_tex_override_init(const char* docs_dir, const char* bundle_dir,
                                   int hd_enabled, int prompt_style);
void bakugan_ios_set_button_prompts(int style);
int  bakugan_ios_get_button_prompts(void);
void bakugan_ios_tex_override_stats(unsigned* hd_files,
                                    unsigned* xbox_files,
                                    unsigned* nintendo_files,
                                    unsigned* hd_hits,
                                    unsigned* prompt_hits);

#ifdef __cplusplus
}
#endif

#endif
