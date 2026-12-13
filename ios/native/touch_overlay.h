#import <UIKit/UIKit.h>

@interface BakuganTouchOverlay : UIView
@property(nonatomic) BOOL controlsVisible;
@property(nonatomic) BOOL autoHiddenByController;
@property(nonatomic) CGFloat controlsOpacity;
@property(nonatomic) BOOL fpsHidden;
@property(nonatomic) BOOL editMode;
@property(nonatomic, copy) void (^onGearTapped)(UIView* sourceView);
@property(nonatomic, copy) void (^onEditFinished)(void);

+ (void)resetSavedLayout;
- (void)reloadSavedLayout;
- (void)updateFPS:(double)fps;
- (void)resetAllInputs;
@end
