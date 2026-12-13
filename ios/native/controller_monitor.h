#import <Foundation/Foundation.h>
#include <stdint.h>

@interface BakuganControllerMonitor : NSObject
@property(nonatomic, readonly) NSInteger connectedCount;
@property(nonatomic, readonly, copy) NSString* primaryName;
@property(nonatomic, readonly) int detectedStyle; // 0=PlayStation, 1=Xbox, 2=Nintendo
@property(nonatomic, copy) void (^onChanged)(NSInteger count, NSString* name, int style);

- (void)start;
- (void)refresh;
@end

int bakugan_ios_gc_poll(uint32_t port_no, uint16_t* buttons,
                        uint8_t* lx, uint8_t* ly, uint8_t* rx, uint8_t* ry,
                        uint8_t* l2, uint8_t* r2);
int bakugan_ios_gc_poll_motion(uint32_t port_no, float g[3], float u[3], float rot[3]);
int bakugan_ios_gc_set_rumble(uint32_t port_no, uint16_t lo, uint16_t hi, void* userdata);
void bakugan_ios_gc_stop_all_rumble(void);
