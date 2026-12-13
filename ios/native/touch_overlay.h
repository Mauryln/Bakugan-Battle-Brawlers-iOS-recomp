#import <UIKit/UIKit.h>

@interface BakuganTouchOverlay : UIView
@property(nonatomic) BOOL controlsVisible;
@property(nonatomic) BOOL autoHiddenByController;
@property(nonatomic) CGFloat controlsOpacity;
@property(nonatomic) BOOL fpsHidden;
@property(nonatomic, copy) void (^onGearTapped)(UIView* sourceView);

- (void)updateFPS:(double)fps;
- (void)resetAllInputs;
@end
