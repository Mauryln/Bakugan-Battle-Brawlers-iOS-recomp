#import <Foundation/Foundation.h>

@interface BakuganControllerMonitor : NSObject
@property(nonatomic, readonly) NSInteger connectedCount;
@property(nonatomic, readonly, copy) NSString* primaryName;
@property(nonatomic, readonly) int detectedStyle; // 0=PlayStation, 1=Xbox, 2=Nintendo
@property(nonatomic, copy) void (^onChanged)(NSInteger count, NSString* name, int style);

- (void)start;
- (void)refresh;
@end
