#import <QuartzCore/CAMetalLayer.h>
#import <UIKit/UIKit.h>

#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "metal_probe.h"
#ifdef BAKUGAN_HAS_GUEST
#import <AVFoundation/AVFoundation.h>
#import <CommonCrypto/CommonDigest.h>
#include "guest_port.h"
#include "sixaxis_motion.h"
#include "touch_overlay.h"
extern void SDL_SetMainReady(void);
extern void bakugan_ios_set_movie_layer(void* layer);
extern void bakugan_ios_set_save_picker(UIViewController* controller);
#endif

static NSURL* diagnostic_log_url;

static NSString* const kPrefFPSCap = @"bakugan.fpsCap";
static NSString* const kPrefFXAA = @"bakugan.fxaa";
static NSString* const kPrefSharpen = @"bakugan.sharpen";
static NSString* const kPrefAniso = @"bakugan.aniso";
static NSString* const kPrefLanguage = @"bakugan.language";
static NSString* const kPrefMute = @"bakugan.mute";
static NSString* const kPrefFPSCounter = @"bakugan.fpsCounter";
static NSString* const kPrefScreenFill = @"bakugan.screenFill";
static NSString* const kPrefCustomViewport = @"bakugan.customViewport";
static NSString* const kPrefPictureSize = @"bakugan.pictureSize";
static NSString* const kPrefPosX = @"bakugan.posX";
static NSString* const kPrefPosY = @"bakugan.posY";
static NSString* const kPrefTouchVisible = @"bakugan.touchVisible";
static NSString* const kPrefTouchOpacity = @"bakugan.touchOpacity";
static NSString* const kPrefSixaxisEnabled = @"bakugan.sixaxisEnabled";
static NSString* const kPrefSixaxisSensitivity = @"bakugan.sixaxisSensitivity";
static NSString* const kPrefSixaxisInvertX = @"bakugan.sixaxisInvertX";

static void register_default_preferences(void)
{
    [NSUserDefaults.standardUserDefaults registerDefaults:@{
        kPrefFPSCap : @"30",
        kPrefFXAA : @NO,
        kPrefSharpen : @0.0,
        kPrefAniso : @16,
        kPrefLanguage : @"auto",
        kPrefMute : @NO,
        kPrefFPSCounter : @NO,
        kPrefScreenFill : @"fit",
        kPrefCustomViewport : @NO,
        kPrefPictureSize : @100.0,
        kPrefPosX : @0.0,
        kPrefPosY : @0.0,
        kPrefTouchVisible : @YES,
        kPrefTouchOpacity : @85.0,
        kPrefSixaxisEnabled : @YES,
        kPrefSixaxisSensitivity : @100.0,
        kPrefSixaxisInvertX : @NO,
    }];
}

static void start_diagnostics(void)
{
    // The guest runtime turns on verbose tracing when stderr is redirected.
    setenv("PS3_VERBOSE", "0", 1);
    NSError* error = nil;
    NSURL* documents = [NSFileManager.defaultManager URLForDirectory:NSDocumentDirectory
        inDomain:NSUserDomainMask appropriateForURL:nil create:YES error:&error];
    if (!documents) {
        NSLog(@"[launcher] Documents: %@", error);
        return;
    }
    NSURL* log = [documents URLByAppendingPathComponent:@"BakuganMetal.log"];
    NSNumber* size = nil;
    [log getResourceValue:&size forKey:NSURLFileSizeKey error:NULL];
    if (size.unsignedLongLongValue >= 2u * 1024u * 1024u) {
        NSURL* previous = [documents URLByAppendingPathComponent:@"BakuganMetal.previous.log"];
        if (rename(log.fileSystemRepresentation, previous.fileSystemRepresentation) != 0)
            NSLog(@"[launcher] Could not rotate diagnostic log: %s", strerror(errno));
    }
    int fd = open(log.fileSystemRepresentation, O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (fd < 0) {
        NSLog(@"[launcher] Could not open diagnostic log: %s", strerror(errno));
        return;
    }
    if (dup2(fd, STDERR_FILENO) < 0) {
        NSLog(@"[launcher] Could not redirect stderr: %s", strerror(errno));
        close(fd);
        return;
    }
    if (dup2(fd, STDOUT_FILENO) < 0)
        fprintf(stderr, "[launcher] Could not redirect stdout: %s\n", strerror(errno));
    if (fd != STDOUT_FILENO && fd != STDERR_FILENO)
        close(fd);
    setvbuf(stdout, NULL, _IOLBF, 0);
    diagnostic_log_url = log;
}

@interface MetalSurface : UIView
#ifdef BAKUGAN_HAS_GUEST
@property(nonatomic) AVPlayerLayer* movie_layer;
#endif
@end

@implementation MetalSurface
+ (Class)layerClass
{
    return CAMetalLayer.class;
}
#ifdef BAKUGAN_HAS_GUEST
- (void)layoutSubviews
{
    [super layoutSubviews];
    self.movie_layer.frame = self.bounds;
}
#endif
@end

@interface LauncherController : UIViewController
@property(nonatomic) UIView* launcherView;
@property(nonatomic) UIImageView* heroIcon;
@property(nonatomic) UILabel* dataStatusLabel;
@property(nonatomic) UILabel* metalStatusLabel;
@property(nonatomic) MetalSurface* surface;
@property(nonatomic) UIButton* primaryButton;
@property(nonatomic) UIButton* secondaryProbeButton;
@property(nonatomic) NSURL* gameELF;

// Settings UI controls
@property(nonatomic) UIButton* fpsPickerButton;
@property(nonatomic) UISwitch* fxaaSwitch;
@property(nonatomic) UISlider* sharpenSlider;
@property(nonatomic) UILabel* sharpenValueLabel;
@property(nonatomic) UIButton* anisoPickerButton;
@property(nonatomic) UIButton* langPickerButton;
@property(nonatomic) UISwitch* muteSwitch;
@property(nonatomic) UISwitch* fpsCounterSwitch;

@property(nonatomic) UIButton* fillPickerButton;
@property(nonatomic) UISwitch* customViewportSwitch;
@property(nonatomic) UISlider* sizeSlider;
@property(nonatomic) UILabel* sizeValueLabel;
@property(nonatomic) UISlider* posXSlider;
@property(nonatomic) UILabel* posXValueLabel;
@property(nonatomic) UISlider* posYSlider;
@property(nonatomic) UILabel* posYValueLabel;

@property(nonatomic) UISwitch* touchVisibleSwitch;
@property(nonatomic) UISlider* touchOpacitySlider;
@property(nonatomic) UILabel* touchOpacityValueLabel;
@property(nonatomic) UISwitch* sixaxisSwitch;
@property(nonatomic) UISlider* sixaxisSensSlider;
@property(nonatomic) UILabel* sixaxisSensValueLabel;
@property(nonatomic) UISwitch* sixaxisInvertXSwitch;

#ifdef BAKUGAN_HAS_GUEST
@property(nonatomic) BOOL guestStarted;
@property(nonatomic) BakuganTouchOverlay* touchOverlay;
@property(nonatomic) BakuganSixaxisMotion* sixaxis;
@property(nonatomic) NSTimer* fpsTimer;
@property(nonatomic) unsigned lastPresentFrames;
@property(nonatomic) CFTimeInterval lastFPSTimestamp;
#endif
@end

@implementation LauncherController

- (UIStatusBarStyle)preferredStatusBarStyle
{
    return UIStatusBarStyleLightContent;
}

- (BOOL)prefersStatusBarHidden
{
#ifdef BAKUGAN_HAS_GUEST
    return self.guestStarted;
#else
    return NO;
#endif
}

- (UIRectEdge)preferredScreenEdgesDeferringSystemGestures
{
#ifdef BAKUGAN_HAS_GUEST
    return self.guestStarted ? UIRectEdgeAll : UIRectEdgeNone;
#else
    return UIRectEdgeNone;
#endif
}

- (void)viewDidLoad
{
    [super viewDidLoad];
    register_default_preferences();
    self.view.backgroundColor = UIColor.blackColor;
    self.view.clipsToBounds = YES;

    self.surface = [MetalSurface new];
    self.surface.backgroundColor = UIColor.blackColor;
    self.surface.accessibilityLabel = @"Salida Metal";
    self.surface.hidden = YES;
    [self.view addSubview:self.surface];

    self.launcherView = [UIView new];
    self.launcherView.backgroundColor = UIColor.blackColor;
    self.launcherView.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:self.launcherView];

    UILayoutGuide* safe = self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [self.launcherView.topAnchor constraintEqualToAnchor:self.view.topAnchor],
        [self.launcherView.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
        [self.launcherView.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [self.launcherView.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
    ]];

    // Left Hero Column (~34% width)
    UIView* heroColumn = [UIView new];
    heroColumn.translatesAutoresizingMaskIntoConstraints = NO;
    [self.launcherView addSubview:heroColumn];

    self.heroIcon = [UIImageView new];
    self.heroIcon.contentMode = UIViewContentModeScaleAspectFill;
    self.heroIcon.clipsToBounds = YES;
    self.heroIcon.layer.cornerRadius = 22;
    self.heroIcon.layer.borderWidth = 1.0;
    self.heroIcon.layer.borderColor = [UIColor colorWithWhite:1.0 alpha:0.14].CGColor;
    self.heroIcon.backgroundColor = [UIColor colorWithRed:0.10 green:0.12 blue:0.18 alpha:1.0];
    self.heroIcon.tintColor = [UIColor colorWithRed:0.88 green:0.24 blue:0.22 alpha:1.0];
    self.heroIcon.image = [UIImage systemImageNamed:@"flame.circle.fill"];

    UILabel* titleLabel = [UILabel new];
    titleLabel.text = @"Bakugan: Battle Brawlers";
    titleLabel.font = [UIFont systemFontOfSize:22 weight:UIFontWeightBold];
    titleLabel.textColor = UIColor.whiteColor;
    titleLabel.textAlignment = NSTextAlignmentCenter;
    titleLabel.numberOfLines = 2;

    NSString* shortVer = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"] ?: @"0.1";
    NSString* buildNum = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleVersion"] ?: @"1";
    UILabel* versionLabel = [UILabel new];
    versionLabel.text = [NSString stringWithFormat:@"Versión %@ (%@)", shortVer, buildNum];
    versionLabel.font = [UIFont systemFontOfSize:13 weight:UIFontWeightMedium];
    versionLabel.textColor = [UIColor colorWithWhite:0.55 alpha:1.0];
    versionLabel.textAlignment = NSTextAlignmentCenter;

    self.dataStatusLabel = [UILabel new];
    self.dataStatusLabel.font = [UIFont systemFontOfSize:12 weight:UIFontWeightRegular];
    self.dataStatusLabel.textColor = [UIColor colorWithWhite:0.65 alpha:1.0];
    self.dataStatusLabel.textAlignment = NSTextAlignmentCenter;
    self.dataStatusLabel.numberOfLines = 2;

    self.primaryButton = [UIButton buttonWithType:UIButtonTypeSystem];
    UIButtonConfiguration* playCfg = [UIButtonConfiguration filledButtonConfiguration];
    playCfg.cornerStyle = UIButtonConfigurationCornerStyleCapsule;
    playCfg.baseBackgroundColor = [UIColor colorWithRed:0.04 green:0.52 blue:1.0 alpha:1.0];
    playCfg.baseForegroundColor = UIColor.whiteColor;
    playCfg.contentInsets = NSDirectionalEdgeInsetsMake(11, 32, 11, 32);
    NSMutableAttributedString* playTitle = [[NSMutableAttributedString alloc]
        initWithString:
#ifdef BAKUGAN_HAS_GUEST
            @"Jugar"
#else
            @"Probar Metal"
#endif
        attributes:@{NSFontAttributeName : [UIFont systemFontOfSize:16 weight:UIFontWeightSemibold]}];
    playCfg.attributedTitle = playTitle;
    self.primaryButton.configuration = playCfg;
#ifdef BAKUGAN_HAS_GUEST
    self.primaryButton.enabled = NO;
    [self.primaryButton addTarget:self action:@selector(start_game) forControlEvents:UIControlEventTouchUpInside];
#else
    [self.primaryButton addTarget:self action:@selector(test_metal) forControlEvents:UIControlEventTouchUpInside];
#endif

    UIButton* shareLogBtn = [UIButton buttonWithType:UIButtonTypeSystem];
    [shareLogBtn setTitle:diagnostic_log_url ? @"Compartir log" : @"Log no disponible"
                 forState:UIControlStateNormal];
    shareLogBtn.enabled = diagnostic_log_url != nil;
    shareLogBtn.titleLabel.font = [UIFont systemFontOfSize:13 weight:UIFontWeightMedium];
    [shareLogBtn setTitleColor:[UIColor colorWithRed:0.35 green:0.70 blue:1.0 alpha:1.0]
                      forState:UIControlStateNormal];
    [shareLogBtn addTarget:self action:@selector(share_log:) forControlEvents:UIControlEventTouchUpInside];

    self.secondaryProbeButton = [UIButton buttonWithType:UIButtonTypeSystem];
    [self.secondaryProbeButton setTitle:@"Probar Metal" forState:UIControlStateNormal];
    self.secondaryProbeButton.titleLabel.font = [UIFont systemFontOfSize:12 weight:UIFontWeightRegular];
    [self.secondaryProbeButton setTitleColor:[UIColor colorWithWhite:0.58 alpha:1.0]
                                    forState:UIControlStateNormal];
    [self.secondaryProbeButton addTarget:self action:@selector(test_metal)
                        forControlEvents:UIControlEventTouchUpInside];
#ifndef BAKUGAN_HAS_GUEST
    self.secondaryProbeButton.hidden = YES;
#endif

    self.metalStatusLabel = [UILabel new];
    self.metalStatusLabel.font = [UIFont systemFontOfSize:11 weight:UIFontWeightRegular];
    self.metalStatusLabel.textColor = [UIColor colorWithWhite:0.50 alpha:1.0];
    self.metalStatusLabel.textAlignment = NSTextAlignmentCenter;
    self.metalStatusLabel.numberOfLines = 2;

    UIStackView* heroStack = [[UIStackView alloc] initWithArrangedSubviews:@[
        self.heroIcon,
        titleLabel,
        versionLabel,
        self.primaryButton,
        self.dataStatusLabel,
        shareLogBtn,
        self.secondaryProbeButton,
        self.metalStatusLabel,
    ]];
    heroStack.axis = UILayoutConstraintAxisVertical;
    heroStack.alignment = UIStackViewAlignmentCenter;
    heroStack.spacing = 8;
    [heroStack setCustomSpacing:14 afterView:versionLabel];
    [heroStack setCustomSpacing:12 afterView:self.primaryButton];
    heroStack.translatesAutoresizingMaskIntoConstraints = NO;
    [heroColumn addSubview:heroStack];

    [NSLayoutConstraint activateConstraints:@[
        [self.heroIcon.widthAnchor constraintEqualToConstant:104],
        [self.heroIcon.heightAnchor constraintEqualToConstant:104],
        [self.primaryButton.widthAnchor constraintGreaterThanOrEqualToConstant:168],
        [heroStack.centerYAnchor constraintEqualToAnchor:heroColumn.centerYAnchor],
        [heroStack.leadingAnchor constraintEqualToAnchor:heroColumn.leadingAnchor constant:16],
        [heroStack.trailingAnchor constraintEqualToAnchor:heroColumn.trailingAnchor constant:-16],
        [heroStack.topAnchor constraintGreaterThanOrEqualToAnchor:heroColumn.topAnchor constant:8],
        [heroStack.bottomAnchor constraintLessThanOrEqualToAnchor:heroColumn.bottomAnchor constant:-8],
    ]];

    // Right Scrollable Settings Column (~66% width)
    UIScrollView* scroll = [UIScrollView new];
    scroll.translatesAutoresizingMaskIntoConstraints = NO;
    scroll.indicatorStyle = UIScrollViewIndicatorStyleWhite;
    scroll.alwaysBounceVertical = YES;
    [self.launcherView addSubview:scroll];

    UIStackView* settingsStack = [UIStackView new];
    settingsStack.axis = UILayoutConstraintAxisVertical;
    settingsStack.spacing = 12;
    settingsStack.translatesAutoresizingMaskIntoConstraints = NO;
    [scroll addSubview:settingsStack];

    [NSLayoutConstraint activateConstraints:@[
        [heroColumn.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor],
        [heroColumn.topAnchor constraintEqualToAnchor:safe.topAnchor],
        [heroColumn.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor],
        [heroColumn.widthAnchor constraintEqualToAnchor:safe.widthAnchor multiplier:0.34],

        [scroll.leadingAnchor constraintEqualToAnchor:heroColumn.trailingAnchor constant:8],
        [scroll.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-14],
        [scroll.topAnchor constraintEqualToAnchor:safe.topAnchor],
        [scroll.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor],

        [settingsStack.topAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.topAnchor constant:14],
        [settingsStack.bottomAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.bottomAnchor constant:-22],
        [settingsStack.leadingAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.leadingAnchor],
        [settingsStack.trailingAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.trailingAnchor],
        [settingsStack.widthAnchor constraintEqualToAnchor:scroll.frameLayoutGuide.widthAnchor],
    ]];

    [self buildSettingsInStack:settingsStack];
    [self loadPreferencesIntoUI];
    [self refresh_game_data:nil];
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(refresh_game_data:)
        name:UIApplicationDidBecomeActiveNotification object:nil];
}

- (UIView*)sectionHeader:(NSString*)title
{
    UILabel* l = [UILabel new];
    l.text = title;
    l.font = [UIFont systemFontOfSize:13 weight:UIFontWeightMedium];
    l.textColor = [UIColor colorWithWhite:0.55 alpha:1.0];
    UIView* wrap = [UIView new];
    l.translatesAutoresizingMaskIntoConstraints = NO;
    [wrap addSubview:l];
    [NSLayoutConstraint activateConstraints:@[
        [l.leadingAnchor constraintEqualToAnchor:wrap.leadingAnchor constant:14],
        [l.trailingAnchor constraintEqualToAnchor:wrap.trailingAnchor constant:-14],
        [l.topAnchor constraintEqualToAnchor:wrap.topAnchor constant:4],
        [l.bottomAnchor constraintEqualToAnchor:wrap.bottomAnchor constant:-2],
    ]];
    return wrap;
}

- (UIView*)cardWithRows:(NSArray<UIView*>*)rows
{
    UIView* card = [UIView new];
    card.backgroundColor = [UIColor colorWithWhite:0.11 alpha:1.0];
    card.layer.cornerRadius = 14;
    card.clipsToBounds = YES;

    UIStackView* v = [UIStackView new];
    v.axis = UILayoutConstraintAxisVertical;
    v.translatesAutoresizingMaskIntoConstraints = NO;
    [card addSubview:v];
    [NSLayoutConstraint activateConstraints:@[
        [v.topAnchor constraintEqualToAnchor:card.topAnchor],
        [v.bottomAnchor constraintEqualToAnchor:card.bottomAnchor],
        [v.leadingAnchor constraintEqualToAnchor:card.leadingAnchor],
        [v.trailingAnchor constraintEqualToAnchor:card.trailingAnchor],
    ]];

    for (NSUInteger i = 0; i < rows.count; ++i) {
        [v addArrangedSubview:rows[i]];
        if (i + 1 < rows.count) {
            UIView* sep = [UIView new];
            sep.backgroundColor = [UIColor colorWithWhite:0.22 alpha:1.0];
            UIView* wrap = [UIView new];
            sep.translatesAutoresizingMaskIntoConstraints = NO;
            [wrap addSubview:sep];
            [NSLayoutConstraint activateConstraints:@[
                [sep.heightAnchor constraintEqualToConstant:0.5],
                [sep.leadingAnchor constraintEqualToAnchor:wrap.leadingAnchor constant:16],
                [sep.trailingAnchor constraintEqualToAnchor:wrap.trailingAnchor],
                [sep.topAnchor constraintEqualToAnchor:wrap.topAnchor],
                [sep.bottomAnchor constraintEqualToAnchor:wrap.bottomAnchor],
            ]];
            [v addArrangedSubview:wrap];
        }
    }
    return card;
}

- (UIView*)rowWithTitle:(NSString*)title rightView:(UIView*)rightView
{
    UIView* row = [UIView new];
    UILabel* label = [UILabel new];
    label.text = title;
    label.font = [UIFont systemFontOfSize:15 weight:UIFontWeightRegular];
    label.textColor = UIColor.whiteColor;
    label.translatesAutoresizingMaskIntoConstraints = NO;
    rightView.translatesAutoresizingMaskIntoConstraints = NO;
    [row addSubview:label];
    [row addSubview:rightView];
    [NSLayoutConstraint activateConstraints:@[
        [row.heightAnchor constraintGreaterThanOrEqualToConstant:46],
        [label.leadingAnchor constraintEqualToAnchor:row.leadingAnchor constant:16],
        [label.centerYAnchor constraintEqualToAnchor:row.centerYAnchor],
        [rightView.leadingAnchor constraintGreaterThanOrEqualToAnchor:label.trailingAnchor constant:12],
        [rightView.trailingAnchor constraintEqualToAnchor:row.trailingAnchor constant:-16],
        [rightView.centerYAnchor constraintEqualToAnchor:row.centerYAnchor],
    ]];
    return row;
}

- (UIView*)sliderRowWithTitle:(NSString*)title
                          min:(float)minVal
                          max:(float)maxVal
                    outSlider:(UISlider* __strong*)outSlider
                     outValue:(UILabel* __strong*)outValue
                       action:(SEL)action
{
    UIView* row = [UIView new];
    UILabel* label = [UILabel new];
    label.text = title;
    label.font = [UIFont systemFontOfSize:15 weight:UIFontWeightRegular];
    label.textColor = UIColor.whiteColor;
    label.translatesAutoresizingMaskIntoConstraints = NO;

    UISlider* slider = [UISlider new];
    slider.minimumValue = minVal;
    slider.maximumValue = maxVal;
    slider.minimumTrackTintColor = [UIColor colorWithRed:0.04 green:0.52 blue:1.0 alpha:1.0];
    slider.maximumTrackTintColor = [UIColor colorWithWhite:0.28 alpha:1.0];
    slider.translatesAutoresizingMaskIntoConstraints = NO;
    [slider addTarget:self action:action forControlEvents:UIControlEventValueChanged];

    UILabel* valLabel = [UILabel new];
    valLabel.font = [UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightRegular];
    valLabel.textColor = [UIColor colorWithWhite:0.65 alpha:1.0];
    valLabel.textAlignment = NSTextAlignmentRight;
    valLabel.translatesAutoresizingMaskIntoConstraints = NO;

    [row addSubview:label];
    [row addSubview:slider];
    [row addSubview:valLabel];

    [NSLayoutConstraint activateConstraints:@[
        [row.heightAnchor constraintGreaterThanOrEqualToConstant:46],
        [label.leadingAnchor constraintEqualToAnchor:row.leadingAnchor constant:16],
        [label.centerYAnchor constraintEqualToAnchor:row.centerYAnchor],
        [slider.leadingAnchor constraintEqualToAnchor:label.trailingAnchor constant:16],
        [slider.centerYAnchor constraintEqualToAnchor:row.centerYAnchor],
        [slider.widthAnchor constraintGreaterThanOrEqualToConstant:110],
        [valLabel.leadingAnchor constraintEqualToAnchor:slider.trailingAnchor constant:10],
        [valLabel.trailingAnchor constraintEqualToAnchor:row.trailingAnchor constant:-16],
        [valLabel.centerYAnchor constraintEqualToAnchor:row.centerYAnchor],
        [valLabel.widthAnchor constraintGreaterThanOrEqualToConstant:52],
    ]];
    *outSlider = slider;
    *outValue = valLabel;
    return row;
}

- (UIButton*)makeMenuButton
{
    UIButton* btn = [UIButton buttonWithType:UIButtonTypeSystem];
    UIButtonConfiguration* cfg = [UIButtonConfiguration plainButtonConfiguration];
    cfg.baseForegroundColor = [UIColor colorWithWhite:0.70 alpha:1.0];
    cfg.imagePlacement = NSDirectionalRectEdgeTrailing;
    cfg.imagePadding = 5;
    UIImageSymbolConfiguration* imgCfg =
        [UIImageSymbolConfiguration configurationWithPointSize:12 weight:UIFontWeightMedium];
    cfg.image = [UIImage systemImageNamed:@"chevron.up.chevron.down" withConfiguration:imgCfg];
    cfg.contentInsets = NSDirectionalEdgeInsetsMake(4, 4, 4, 0);
    btn.configuration = cfg;
    btn.showsMenuAsPrimaryAction = YES;
    return btn;
}

- (void)configureMenuButton:(UIButton*)btn
                    options:(NSArray<NSArray<NSString*>*>*)options
               currentValue:(NSString*)current
                     onPick:(void (^)(NSString* value))onPick
{
    NSString* currentTitle = options.firstObject[1];
    NSMutableArray<UIAction*>* actions = [NSMutableArray arrayWithCapacity:options.count];
    for (NSArray<NSString*>* pair in options) {
        NSString* val = pair[0];
        NSString* title = pair[1];
        const BOOL selected = [val isEqualToString:current];
        if (selected)
            currentTitle = title;
        UIAction* act = [UIAction actionWithTitle:title image:nil identifier:nil
                                          handler:^(UIAction* action) {
            (void)action;
            onPick(val);
        }];
        act.state = selected ? UIMenuElementStateOn : UIMenuElementStateOff;
        [actions addObject:act];
    }
    UIButtonConfiguration* cfg = btn.configuration;
    cfg.title = currentTitle;
    btn.configuration = cfg;
    btn.menu = [UIMenu menuWithChildren:actions];
}

- (UISwitch*)makeSwitchWithAction:(SEL)action
{
    UISwitch* sw = [UISwitch new];
    sw.onTintColor = [UIColor colorWithRed:0.20 green:0.78 blue:0.35 alpha:1.0];
    [sw addTarget:self action:action forControlEvents:UIControlEventValueChanged];
    return sw;
}

- (void)buildSettingsInStack:(UIStackView*)stack
{
    // 1. Juego y Gráficos
    [stack addArrangedSubview:[self sectionHeader:@"Juego y Gráficos"]];

    self.fpsPickerButton = [self makeMenuButton];
    self.fxaaSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    UISlider* shSl = nil;
    UILabel* shVal = nil;
    UIView* shRow = [self sliderRowWithTitle:@"Nitidez (CAS)" min:0 max:100
                                   outSlider:&shSl outValue:&shVal action:@selector(onSettingChanged)];
    self.sharpenSlider = shSl;
    self.sharpenValueLabel = shVal;

    self.anisoPickerButton = [self makeMenuButton];
    self.langPickerButton = [self makeMenuButton];
    self.muteSwitch = [self makeSwitchWithAction:@selector(onMuteSwitchChanged)];
    self.fpsCounterSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];

    [stack addArrangedSubview:[self cardWithRows:@[
        [self rowWithTitle:@"Límite de FPS" rightView:self.fpsPickerButton],
        [self rowWithTitle:@"Suavizado (FXAA)" rightView:self.fxaaSwitch],
        shRow,
        [self rowWithTitle:@"Filtrado anisotrópico" rightView:self.anisoPickerButton],
        [self rowWithTitle:@"Idioma del juego" rightView:self.langPickerButton],
        [self rowWithTitle:@"Silenciar sonido" rightView:self.muteSwitch],
        [self rowWithTitle:@"Contador de FPS" rightView:self.fpsCounterSwitch],
    ]]];

    // 2. Pantalla
    [stack addArrangedSubview:[self sectionHeader:@"Pantalla"]];
    self.fillPickerButton = [self makeMenuButton];
    self.customViewportSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    UISlider *szSl = nil, *pxSl = nil, *pySl = nil;
    UILabel *szVal = nil, *pxVal = nil, *pyVal = nil;
    UIView* szRow = [self sliderRowWithTitle:@"Tamaño de imagen" min:50 max:100
                                   outSlider:&szSl outValue:&szVal action:@selector(onSettingChanged)];
    UIView* pxRow = [self sliderRowWithTitle:@"Posición horizontal" min:-20 max:20
                                   outSlider:&pxSl outValue:&pxVal action:@selector(onSettingChanged)];
    UIView* pyRow = [self sliderRowWithTitle:@"Posición vertical" min:-20 max:20
                                   outSlider:&pySl outValue:&pyVal action:@selector(onSettingChanged)];
    self.sizeSlider = szSl; self.sizeValueLabel = szVal;
    self.posXSlider = pxSl; self.posXValueLabel = pxVal;
    self.posYSlider = pySl; self.posYValueLabel = pyVal;

    [stack addArrangedSubview:[self cardWithRows:@[
        [self rowWithTitle:@"Ajuste de pantalla" rightView:self.fillPickerButton],
        [self rowWithTitle:@"Vista personalizada" rightView:self.customViewportSwitch],
        szRow,
        pxRow,
        pyRow,
    ]]];

    // 3. Controles y SIXAXIS
    [stack addArrangedSubview:[self sectionHeader:@"Controles y SIXAXIS"]];
    self.touchVisibleSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    UISlider *opSl = nil, *sxSl = nil;
    UILabel *opVal = nil, *sxVal = nil;
    UIView* opRow = [self sliderRowWithTitle:@"Opacidad táctil" min:25 max:100
                                   outSlider:&opSl outValue:&opVal action:@selector(onSettingChanged)];
    self.sixaxisSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    UIView* sxRow = [self sliderRowWithTitle:@"Sensibilidad SIXAXIS" min:50 max:200
                                   outSlider:&sxSl outValue:&sxVal action:@selector(onSettingChanged)];
    self.sixaxisInvertXSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    self.touchOpacitySlider = opSl; self.touchOpacityValueLabel = opVal;
    self.sixaxisSensSlider = sxSl; self.sixaxisSensValueLabel = sxVal;

    [stack addArrangedSubview:[self cardWithRows:@[
        [self rowWithTitle:@"Controles táctiles" rightView:self.touchVisibleSwitch],
        opRow,
        [self rowWithTitle:@"Giroscopio SIXAXIS" rightView:self.sixaxisSwitch],
        sxRow,
        [self rowWithTitle:@"Invertir eje X (SIXAXIS)" rightView:self.sixaxisInvertXSwitch],
    ]]];

    UILabel* footnote = [UILabel new];
    footnote.text =
        @"FXAA y nitidez CAS se aplican en Metal sobre la resolución interna de 720p. "
        @"Vista personalizada ajusta tamaño y encuadre manteniendo los controles táctiles fijos. "
        @"SIXAXIS calibra automáticamente la postura inicial al arrancar; pulsa ⚙ arriba para recalibrar.";
    footnote.font = [UIFont systemFontOfSize:12 weight:UIFontWeightRegular];
    footnote.textColor = [UIColor colorWithWhite:0.46 alpha:1.0];
    footnote.numberOfLines = 0;
    UIView* footWrap = [UIView new];
    footnote.translatesAutoresizingMaskIntoConstraints = NO;
    [footWrap addSubview:footnote];
    [NSLayoutConstraint activateConstraints:@[
        [footnote.leadingAnchor constraintEqualToAnchor:footWrap.leadingAnchor constant:14],
        [footnote.trailingAnchor constraintEqualToAnchor:footWrap.trailingAnchor constant:-14],
        [footnote.topAnchor constraintEqualToAnchor:footWrap.topAnchor constant:2],
        [footnote.bottomAnchor constraintEqualToAnchor:footWrap.bottomAnchor],
    ]];
    [stack addArrangedSubview:footWrap];
}

- (void)loadPreferencesIntoUI
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    __weak typeof(self) weakSelf = self;

    [self configureMenuButton:self.fpsPickerButton
                      options:@[@[@"30", @"30 fps"], @[@"60", @"60 fps"], @[@"0", @"Sin límite"]]
                 currentValue:[d stringForKey:kPrefFPSCap]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefFPSCap];
        [weakSelf loadPreferencesIntoUI];
    }];

    NSString* anisoStr = [NSString stringWithFormat:@"%ld", (long)[d integerForKey:kPrefAniso]];
    [self configureMenuButton:self.anisoPickerButton
                      options:@[@[@"1", @"1x"], @[@"2", @"2x"], @[@"4", @"4x"], @[@"8", @"8x"], @[@"16", @"16x"]]
                 currentValue:anisoStr
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setInteger:val.integerValue forKey:kPrefAniso];
        [weakSelf loadPreferencesIntoUI];
    }];

    [self configureMenuButton:self.langPickerButton
                      options:@[
        @[@"auto", @"Automático"], @[@"es", @"Español"], @[@"en", @"English"],
        @[@"fr", @"Français"], @[@"de", @"Deutsch"], @[@"it", @"Italiano"],
        @[@"nl", @"Nederlands"], @[@"sv", @"Svenska"]
    ]
                 currentValue:[d stringForKey:kPrefLanguage]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefLanguage];
        [weakSelf loadPreferencesIntoUI];
    }];

    [self configureMenuButton:self.fillPickerButton
                      options:@[
        @[@"fit", @"Ajustar (16:9)"],
        @[@"fill", @"Llenar (recortar)"],
        @[@"stretch", @"Estirar"],
    ]
                 currentValue:[d stringForKey:kPrefScreenFill]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefScreenFill];
        [weakSelf loadPreferencesIntoUI];
    }];

    self.fxaaSwitch.on = [d boolForKey:kPrefFXAA];
    self.sharpenSlider.value = (float)[d doubleForKey:kPrefSharpen];
    self.muteSwitch.on = [d boolForKey:kPrefMute];
    self.fpsCounterSwitch.on = [d boolForKey:kPrefFPSCounter];
    self.customViewportSwitch.on = [d boolForKey:kPrefCustomViewport];
    self.sizeSlider.value = (float)[d doubleForKey:kPrefPictureSize];
    self.posXSlider.value = (float)[d doubleForKey:kPrefPosX];
    self.posYSlider.value = (float)[d doubleForKey:kPrefPosY];
    self.touchVisibleSwitch.on = [d boolForKey:kPrefTouchVisible];
    self.touchOpacitySlider.value = (float)[d doubleForKey:kPrefTouchOpacity];
    self.sixaxisSwitch.on = [d boolForKey:kPrefSixaxisEnabled];
    self.sixaxisSensSlider.value = (float)[d doubleForKey:kPrefSixaxisSensitivity];
    self.sixaxisInvertXSwitch.on = [d boolForKey:kPrefSixaxisInvertX];

    [self syncValueLabels];
}

- (void)syncValueLabels
{
    const long sharp = lroundf(self.sharpenSlider.value);
    const long size = lroundf(self.sizeSlider.value);
    const long px = lroundf(self.posXSlider.value);
    const long py = lroundf(self.posYSlider.value);
    const long op = lroundf(self.touchOpacitySlider.value);
    const long sens = lroundf(self.sixaxisSensSlider.value);

    self.sharpenValueLabel.text = [NSString stringWithFormat:@"%ld %%", sharp];
    self.sizeValueLabel.text = [NSString stringWithFormat:@"%ld %%", size];
    self.posXValueLabel.text = [NSString stringWithFormat:@"%ld %%", px];
    self.posYValueLabel.text = [NSString stringWithFormat:@"%ld %%", py];
    self.touchOpacityValueLabel.text = [NSString stringWithFormat:@"%ld %%", op];
    self.sixaxisSensValueLabel.text = [NSString stringWithFormat:@"%ld %%", sens];

    const BOOL customOn = self.customViewportSwitch.on;
    self.sizeSlider.enabled = customOn;
    self.posXSlider.enabled = customOn;
    self.posYSlider.enabled = customOn;
    self.sizeSlider.alpha = customOn ? 1.0 : 0.4;
    self.posXSlider.alpha = customOn ? 1.0 : 0.4;
    self.posYSlider.alpha = customOn ? 1.0 : 0.4;

    const BOOL gyroOn = self.sixaxisSwitch.on;
    self.sixaxisSensSlider.enabled = gyroOn;
    self.sixaxisInvertXSwitch.enabled = gyroOn;
    self.sixaxisSensSlider.alpha = gyroOn ? 1.0 : 0.4;
}

- (void)onSettingChanged
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    [d setBool:self.fxaaSwitch.on forKey:kPrefFXAA];
    [d setDouble:round(self.sharpenSlider.value) forKey:kPrefSharpen];
    [d setBool:self.fpsCounterSwitch.on forKey:kPrefFPSCounter];
    [d setBool:self.customViewportSwitch.on forKey:kPrefCustomViewport];
    [d setDouble:round(self.sizeSlider.value) forKey:kPrefPictureSize];
    [d setDouble:round(self.posXSlider.value) forKey:kPrefPosX];
    [d setDouble:round(self.posYSlider.value) forKey:kPrefPosY];
    [d setBool:self.touchVisibleSwitch.on forKey:kPrefTouchVisible];
    [d setDouble:round(self.touchOpacitySlider.value) forKey:kPrefTouchOpacity];
    [d setBool:self.sixaxisSwitch.on forKey:kPrefSixaxisEnabled];
    [d setDouble:round(self.sixaxisSensSlider.value) forKey:kPrefSixaxisSensitivity];
    [d setBool:self.sixaxisInvertXSwitch.on forKey:kPrefSixaxisInvertX];
    [self syncValueLabels];
}

- (void)onMuteSwitchChanged
{
    const BOOL muted = self.muteSwitch.on;
    [NSUserDefaults.standardUserDefaults setBool:muted forKey:kPrefMute];
#ifdef BAKUGAN_HAS_GUEST
    bakugan_ios_set_mute(muted ? 1 : 0);
    bakugan_ios_sync_movie_mute(muted ? 1 : 0);
#endif
}

- (void)refresh_game_data:(NSNotification*)notification
{
#ifdef BAKUGAN_HAS_GUEST
    if (self.guestStarted)
        return;
#endif
    self.gameELF = nil;
#ifdef BAKUGAN_HAS_GUEST
    self.primaryButton.enabled = NO;
#endif
    NSFileManager* files = NSFileManager.defaultManager;
    fprintf(stderr, "[data] Scan (%s): game/PS3_GAME/USRDIR/EBOOT.elf\n",
            notification ? "foreground" : "startup");
    NSError* directory_error = nil;
    NSURL* documents = [files URLForDirectory:NSDocumentDirectory inDomain:NSUserDomainMask
                               appropriateForURL:nil create:YES error:&directory_error];
    NSURL* game = [documents URLByAppendingPathComponent:@"game" isDirectory:YES];
    if (!game || ![files createDirectoryAtURL:game withIntermediateDirectories:YES
                                    attributes:nil error:&directory_error]) {
        fprintf(stderr, "[data] Documents/game unavailable: %s\n",
                directory_error.description.UTF8String ?: "unknown error");
        self.dataStatusLabel.text = @"No se pudo abrir la carpeta game de Bakugan Metal.";
        return;
    }
    NSURL* title = [game URLByAppendingPathComponent:@"PS3_GAME" isDirectory:YES];
    NSURL* icon = [title URLByAppendingPathComponent:@"ICON0.PNG" isDirectory:NO];
    UIImage* discIcon = [UIImage imageWithContentsOfFile:icon.path];
    if (discIcon) {
        self.heroIcon.image = discIcon;
    } else {
        self.heroIcon.image = [UIImage systemImageNamed:@"flame.circle.fill"];
    }

    NSURL* usrdir = [title URLByAppendingPathComponent:@"USRDIR" isDirectory:YES];
    NSURL* elf = [usrdir URLByAppendingPathComponent:@"EBOOT.elf" isDirectory:NO];
    NSNumber* is_file = nil;
    NSError* file_error = nil;
    if (![elf getResourceValue:&is_file forKey:NSURLIsRegularFileKey error:&file_error] ||
        !is_file.boolValue || ![files isReadableFileAtPath:elf.path]) {
        fprintf(stderr, "[data] ELF unavailable: PS3_GAME=%d USRDIR=%d regular=%d error=%s\n",
                [files fileExistsAtPath:title.path], [files fileExistsAtPath:usrdir.path],
                is_file.boolValue, file_error.description.UTF8String ?: "none");
        self.dataStatusLabel.text = @"Copia PS3_GAME en Archivos → Bakugan Metal → game.";
        return;
    }
    NSNumber* elf_size = nil;
    [elf getResourceValue:&elf_size forKey:NSURLFileSizeKey error:NULL];
    fprintf(stderr, "[data] ELF readable, size=%s bytes\n", elf_size.stringValue.UTF8String ?: "unknown");
    self.gameELF = elf;
#ifdef BAKUGAN_HAS_GUEST
    self.dataStatusLabel.text = @"Datos listos para jugar.";
    self.primaryButton.enabled = YES;
#else
    self.dataStatusLabel.text = @"Datos detectados. Ejecuta la prueba Metal.";
#endif
}

- (void)share_log:(UIButton*)sender
{
    UIActivityViewController* share = [[UIActivityViewController alloc]
        initWithActivityItems:@[diagnostic_log_url] applicationActivities:nil];
    share.popoverPresentationController.sourceView = sender;
    share.popoverPresentationController.sourceRect = sender.bounds;
    [self presentViewController:share animated:YES completion:nil];
}

- (void)test_metal
{
    bakugan_metal_close_probe();
    self.surface.hidden = NO;
    [self.view layoutIfNeeded];
    const char* error = bakugan_metal_probe((__bridge void*)self.surface.layer);
    self.metalStatusLabel.text = error ? [NSString stringWithUTF8String:error] :
        @"Píxel RSX verificado. Metal activo.";
    fprintf(stderr, "[launcher] Metal probe: %s\n", self.metalStatusLabel.text.UTF8String);
}

- (void)viewDidLayoutSubviews
{
    [super viewDidLayoutSubviews];
#ifdef BAKUGAN_HAS_GUEST
    if (self.guestStarted) {
        [self updateGameSurfaceFrame];
        return;
    }
#endif
    const UIEdgeInsets safe = self.view.safeAreaInsets;
    const CGFloat w = 160.0;
    const CGFloat h = 90.0;
    self.surface.frame = CGRectMake(safe.left + 16.0, self.view.bounds.size.height - h - safe.bottom - 12.0, w, h);
}

#ifdef BAKUGAN_HAS_GUEST
- (void)updateGameSurfaceFrame
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    NSString* fill = [d stringForKey:kPrefScreenFill] ?: @"fit";
    const CGRect bounds = self.view.bounds;
    const CGRect safe = UIEdgeInsetsInsetRect(bounds, self.view.safeAreaInsets);

    CGRect container = safe;
    CGFloat w = safe.size.width;
    CGFloat h = safe.size.height;

    if ([fill isEqualToString:@"stretch"]) {
        container = bounds;
        w = bounds.size.width;
        h = bounds.size.height;
    } else if ([fill isEqualToString:@"fill"]) {
        container = bounds;
        const CGFloat bw = bounds.size.width, bh = bounds.size.height;
        if (bw / MAX(1.0, bh) > 16.0 / 9.0) {
            w = bw;
            h = bw * (9.0 / 16.0);
        } else {
            h = bh;
            w = bh * (16.0 / 9.0);
        }
    } else {
        const CGFloat sw = safe.size.width, sh = safe.size.height;
        if (sw / MAX(1.0, sh) > 16.0 / 9.0) {
            h = sh;
            w = sh * (16.0 / 9.0);
        } else {
            w = sw;
            h = sw * (9.0 / 16.0);
        }
    }

    if ([d boolForKey:kPrefCustomViewport]) {
        const CGFloat scale = MAX(0.5, MIN(1.0, [d doubleForKey:kPrefPictureSize] / 100.0));
        w *= scale;
        h *= scale;
        const CGFloat ox = ([d doubleForKey:kPrefPosX] / 100.0) * container.size.width * 0.5;
        const CGFloat oy = ([d doubleForKey:kPrefPosY] / 100.0) * container.size.height * 0.5;
        const CGFloat cx = CGRectGetMidX(container) + ox;
        const CGFloat cy = CGRectGetMidY(container) + oy;
        self.surface.frame = CGRectMake(cx - w * 0.5, cy - h * 0.5, w, h);
    } else {
        const CGFloat cx = CGRectGetMidX(container);
        const CGFloat cy = CGRectGetMidY(container);
        self.surface.frame = CGRectMake(cx - w * 0.5, cy - h * 0.5, w, h);
    }
}

static BOOL matches_pal_elf(NSURL* elf)
{
    NSNumber* file_size;
    if (![elf getResourceValue:&file_size forKey:NSURLFileSizeKey error:nil] ||
        file_size.unsignedLongLongValue != 7144736u)
        return NO;
    NSData* image = [NSData dataWithContentsOfURL:elf options:NSDataReadingMappedIfSafe error:nil];
    if (image.length != file_size.unsignedLongLongValue)
        return NO;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(image.bytes, (CC_LONG)image.length, digest);
    NSMutableString* hex = [NSMutableString stringWithCapacity:2 * sizeof digest];
    for (size_t i = 0; i < sizeof digest; ++i)
        [hex appendFormat:@"%02x", digest[i]];
    return [hex isEqualToString:@"2bfd1732128fa58cfbc2f1c76b46f78dfc97c0ac9bc87a2f9176bf005a06aba1"];
}

static NSString* resolved_language_code(NSString* pref)
{
    if (pref && ![pref isEqualToString:@"auto"])
        return pref;
    NSString* sys = NSLocale.preferredLanguages.firstObject.lowercaseString ?: @"en";
    NSArray<NSString*>* supported = @[@"es", @"en", @"fr", @"de", @"it", @"nl", @"sv"];
    for (NSString* code in supported) {
        if ([sys hasPrefix:code])
            return code;
    }
    return @"en";
}

- (void)applyRuntimeEnvironment
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    NSString* fpsCap = [d stringForKey:kPrefFPSCap] ?: @"30";
    setenv("PS3_FPS_CAP", fpsCap.UTF8String, 1);

    setenv("PS3_AA", [d boolForKey:kPrefFXAA] ? "fxaa" : "off", 1);

    const double sharpen = MAX(0.0, MIN(100.0, [d doubleForKey:kPrefSharpen])) / 100.0;
    char sharpBuf[16];
    snprintf(sharpBuf, sizeof sharpBuf, "%.2f", sharpen);
    setenv("PS3_SHARPEN", sharpBuf, 1);

    const long aniso = MAX(1, [d integerForKey:kPrefAniso]);
    char anisoBuf[16];
    snprintf(anisoBuf, sizeof anisoBuf, "%ld", aniso);
    setenv("PS3_ANISO", anisoBuf, 1);

    NSString* lang = resolved_language_code([d stringForKey:kPrefLanguage]);
    setenv("PS3_LANG", lang.UTF8String, 1);

    const BOOL muted = [d boolForKey:kPrefMute];
    if (muted)
        setenv("PS3_MUTE", "1", 1);
    else
        unsetenv("PS3_MUTE");
    bakugan_ios_set_mute(muted ? 1 : 0);

    fprintf(stderr, "[settings] fps=%s aa=%s sharpen=%s aniso=%s lang=%s mute=%d\n",
            fpsCap.UTF8String, [d boolForKey:kPrefFXAA] ? "fxaa" : "off",
            sharpBuf, anisoBuf, lang.UTF8String, muted ? 1 : 0);
}

- (BOOL)isLandscapeLeftOrientation
{
    UIWindowScene* scene = self.view.window.windowScene;
    if (scene)
        return scene.interfaceOrientation != UIInterfaceOrientationLandscapeRight;
    return YES;
}

- (void)viewWillTransitionToSize:(CGSize)size
       withTransitionCoordinator:(id<UIViewControllerTransitionCoordinator>)coordinator
{
    [super viewWillTransitionToSize:size withTransitionCoordinator:coordinator];
    __weak typeof(self) weakSelf = self;
    [coordinator animateAlongsideTransition:nil completion:^(id<UIViewControllerTransitionCoordinatorContext> ctx) {
        (void)ctx;
        typeof(self) s = weakSelf;
        if (s && s.sixaxis)
            s.sixaxis.landscapeLeft = [s isLandscapeLeftOrientation];
    }];
}

- (void)openInGameQuickMenuFromView:(UIView*)source
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    UIAlertController* menu = [UIAlertController alertControllerWithTitle:@"Opciones rápidas"
                                                                  message:nil
                                                           preferredStyle:UIAlertControllerStyleActionSheet];

    __weak typeof(self) weakSelf = self;
    [menu addAction:[UIAlertAction actionWithTitle:@"Recalibrar giroscopio SIXAXIS"
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        [weakSelf.sixaxis recalibrate];
    }]];

    const BOOL gyroOn = self.sixaxis.enabled;
    [menu addAction:[UIAlertAction actionWithTitle:gyroOn ? @"Giroscopio SIXAXIS: Activado" : @"Giroscopio SIXAXIS: Desactivado"
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        const BOOL next = !weakSelf.sixaxis.enabled;
        weakSelf.sixaxis.enabled = next;
        [d setBool:next forKey:kPrefSixaxisEnabled];
        weakSelf.sixaxisSwitch.on = next;
        [weakSelf syncValueLabels];
    }]];

    const BOOL touchOn = self.touchOverlay.controlsVisible;
    [menu addAction:[UIAlertAction actionWithTitle:touchOn ? @"Controles táctiles: Visibles" : @"Controles táctiles: Ocultos"
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        const BOOL next = !weakSelf.touchOverlay.controlsVisible;
        weakSelf.touchOverlay.controlsVisible = next;
        [d setBool:next forKey:kPrefTouchVisible];
        weakSelf.touchVisibleSwitch.on = next;
    }]];

    const BOOL muted = bakugan_ios_is_muted() != 0;
    [menu addAction:[UIAlertAction actionWithTitle:muted ? @"Sonido: Silenciado (activar)" : @"Sonido: Activo (silenciar)"
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        const BOOL next = (bakugan_ios_is_muted() == 0);
        bakugan_ios_set_mute(next ? 1 : 0);
        bakugan_ios_sync_movie_mute(next ? 1 : 0);
        [d setBool:next forKey:kPrefMute];
        weakSelf.muteSwitch.on = next;
    }]];

    [menu addAction:[UIAlertAction actionWithTitle:@"Opacidad táctil: 45 %"
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        weakSelf.touchOverlay.controlsOpacity = 0.45;
        [d setDouble:45.0 forKey:kPrefTouchOpacity];
        weakSelf.touchOpacitySlider.value = 45.0f;
        [weakSelf syncValueLabels];
    }]];

    [menu addAction:[UIAlertAction actionWithTitle:@"Opacidad táctil: 85 %"
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        weakSelf.touchOverlay.controlsOpacity = 0.85;
        [d setDouble:85.0 forKey:kPrefTouchOpacity];
        weakSelf.touchOpacitySlider.value = 85.0f;
        [weakSelf syncValueLabels];
    }]];

    [menu addAction:[UIAlertAction actionWithTitle:@"Cerrar" style:UIAlertActionStyleCancel handler:nil]];
    menu.popoverPresentationController.sourceView = source;
    menu.popoverPresentationController.sourceRect = source.bounds;
    [self presentViewController:menu animated:YES completion:nil];
}

- (void)startFPSTimerIfNeeded
{
    [self.fpsTimer invalidate];
    self.fpsTimer = nil;
    if (self.touchOverlay.fpsHidden)
        return;
    self.lastPresentFrames = bakugan_ios_present_frame_count();
    self.lastFPSTimestamp = CACurrentMediaTime();
    __weak typeof(self) weakSelf = self;
    self.fpsTimer = [NSTimer scheduledTimerWithTimeInterval:0.5 repeats:YES block:^(NSTimer* t) {
        (void)t;
        typeof(self) s = weakSelf;
        if (!s || !s.guestStarted)
            return;
        const CFTimeInterval now = CACurrentMediaTime();
        const CFTimeInterval dt = now - s.lastFPSTimestamp;
        const unsigned cur = bakugan_ios_present_frame_count();
        if (dt >= 0.1) {
            const double fps = (double)(cur - s.lastPresentFrames) / dt;
            [s.touchOverlay updateFPS:fps];
            s.lastPresentFrames = cur;
            s.lastFPSTimestamp = now;
        }
    }];
}

- (void)start_game
{
    NSURL* elf = self.gameELF;
    if (!matches_pal_elf(elf)) {
        fprintf(stderr, "[launcher] ELF validation failed for BLES00758\n");
        self.dataStatusLabel.text = @"El ELF descifrado no coincide con BLES00758.";
        return;
    }
    NSURL* support = [NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory
                                                           inDomains:NSUserDomainMask].firstObject;
    NSURL* data = [support URLByAppendingPathComponent:@"Bakugan" isDirectory:YES];

    [self applyRuntimeEnvironment];

    self.guestStarted = YES;
    fprintf(stderr, "[launcher] Boot requested for BLES00758\n");
    self.primaryButton.enabled = NO;
    bakugan_metal_close_probe();
    self.secondaryProbeButton.enabled = NO;
    self.launcherView.hidden = YES;
    self.surface.hidden = NO;
    UIApplication.sharedApplication.idleTimerDisabled = YES;
    [self setNeedsStatusBarAppearanceUpdate];
    [self setNeedsUpdateOfScreenEdgesDeferringSystemGestures];

    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    BakuganTouchOverlay* overlay = [[BakuganTouchOverlay alloc] initWithFrame:self.view.bounds];
    overlay.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    overlay.controlsVisible = [d boolForKey:kPrefTouchVisible];
    overlay.controlsOpacity = MAX(0.25, MIN(1.0, [d doubleForKey:kPrefTouchOpacity] / 100.0));
    overlay.fpsHidden = ![d boolForKey:kPrefFPSCounter];
    __weak typeof(self) weakSelf = self;
    overlay.onGearTapped = ^(UIView* source) {
        [weakSelf openInGameQuickMenuFromView:source];
    };
    [self.view addSubview:overlay];
    self.touchOverlay = overlay;

    BakuganSixaxisMotion* sixaxis = [BakuganSixaxisMotion new];
    sixaxis.enabled = [d boolForKey:kPrefSixaxisEnabled];
    sixaxis.sensitivity = (float)MAX(0.5, MIN(2.0, [d doubleForKey:kPrefSixaxisSensitivity] / 100.0));
    sixaxis.invertX = [d boolForKey:kPrefSixaxisInvertX];
    sixaxis.landscapeLeft = [self isLandscapeLeftOrientation];
    [sixaxis start];
    self.sixaxis = sixaxis;

    [self updateGameSurfaceFrame];
    [self startFPSTimerIfNeeded];

    CAMetalLayer* layer = (CAMetalLayer*)self.surface.layer;
    AVPlayerLayer* movie_layer = [AVPlayerLayer layer];
    movie_layer.frame = self.surface.bounds;
    movie_layer.videoGravity = AVLayerVideoGravityResizeAspect;
    movie_layer.hidden = YES;
    [layer addSublayer:movie_layer];
    self.surface.movie_layer = movie_layer;
    bakugan_ios_set_movie_layer((__bridge void*)movie_layer);
    bakugan_ios_set_save_picker(self);

    NSThread* worker = [[NSThread alloc] initWithBlock:^{
        @autoreleasepool {
            int status = bakugan_ios_start_guest((__bridge void*)layer, elf.fileSystemRepresentation,
                                                 data.fileSystemRepresentation);
            fprintf(stderr, "[launcher] Guest returned %d\n", status);
            dispatch_async(dispatch_get_main_queue(), ^{
                UIApplication.sharedApplication.idleTimerDisabled = NO;
                [self.fpsTimer invalidate];
                self.fpsTimer = nil;
                [self.sixaxis stop];
                self.sixaxis = nil;
                bakugan_ios_set_save_picker(nil);
                bakugan_ios_set_movie_layer(NULL);
                bakugan_ios_touch_reset();
                [self.touchOverlay removeFromSuperview];
                self.touchOverlay = nil;
                [movie_layer removeFromSuperlayer];
                self.surface.hidden = YES;
                self.launcherView.hidden = NO;
                self.guestStarted = NO;
                [self setNeedsStatusBarAppearanceUpdate];
                [self setNeedsUpdateOfScreenEdgesDeferringSystemGestures];
                self.metalStatusLabel.text = [NSString stringWithFormat:
                    @"Sesión terminada (%d). Reinicia antes de volver a jugar.", status];
            });
        }
    }];
    worker.name = @"Bakugan PPU";
    worker.stackSize = 256u * 1024u * 1024u;
    [worker start];
}
#endif
@end

@interface LauncherDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic) UIWindow* window;
@end

@implementation LauncherDelegate
- (BOOL)application:(UIApplication*)application didFinishLaunchingWithOptions:(NSDictionary*)options
{
    (void)application;
    (void)options;
    NSBundle* bundle = NSBundle.mainBundle;
    UIDevice* device = UIDevice.currentDevice;
#ifdef BAKUGAN_HAS_GUEST
    const char* variant = "private runner";
    // UIKit owns UIApplicationMain, so SDL's stock main wrapper never runs.
    SDL_SetMainReady();
#else
    const char* variant = "public launcher";
#endif
    NSISO8601DateFormatter* clock = [NSISO8601DateFormatter new];
    fprintf(stderr, "\n[launcher] %s | Bakugan Metal %s (%s) | %s | %s %s\n",
            [clock stringFromDate:NSDate.date].UTF8String,
            [[bundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"] UTF8String],
            [[bundle objectForInfoDictionaryKey:@"CFBundleVersion"] UTF8String],
            variant, device.model.UTF8String, device.systemVersion.UTF8String);
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    self.window.backgroundColor = UIColor.blackColor;
    self.window.rootViewController = [LauncherController new];
    [self.window makeKeyAndVisible];
    return YES;
}

#ifdef BAKUGAN_HAS_GUEST
- (void)applicationWillResignActive:(UIApplication*)application
{
    (void)application;
    bakugan_ios_touch_reset();
    bakugan_ios_set_foreground(0);
}

- (void)applicationDidBecomeActive:(UIApplication*)application
{
    (void)application;
    bakugan_ios_set_foreground(1);
}
#endif
@end

int main(int argc, char* argv[])
{
    @autoreleasepool {
        start_diagnostics();
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(LauncherDelegate.class));
    }
}
