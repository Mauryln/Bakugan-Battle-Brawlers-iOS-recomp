#import <QuartzCore/CAMetalLayer.h>
#import <UIKit/UIKit.h>

#include <errno.h>
#include <execinfo.h>
#include <fcntl.h>
#include <mach/mach.h>
#include <math.h>
#include <os/proc.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/resource.h>

#include "metal_probe.h"
#ifdef BAKUGAN_HAS_GUEST
#import <AVFoundation/AVFoundation.h>
#import <CommonCrypto/CommonDigest.h>
#import <Metal/Metal.h>
#import <MetalFX/MetalFX.h>
#include "controller_monitor.h"
#include "guest_port.h"
#include "ios_romfs.h"
#include "ios_tex_override.h"
#include "sixaxis_motion.h"
#include "touch_overlay.h"
extern void SDL_SetMainReady(void);
extern void bakugan_ios_set_movie_layer(void* layer);
extern void bakugan_ios_set_save_picker(UIViewController* controller);
#endif

static NSURL* diagnostic_log_url;

static BOOL ui_is_spanish(void)
{
    static int cached = -1;
    if (cached < 0) {
        NSString* lang = NSLocale.preferredLanguages.firstObject.lowercaseString ?: @"en";
        cached = [lang hasPrefix:@"es"] ? 1 : 0;
    }
    return cached != 0;
}

static inline NSString* L(NSString* en, NSString* es)
{
    return ui_is_spanish() ? es : en;
}

static NSString* const kPrefRenderResolution = @"bakugan.renderResolution";
static NSString* const kPrefUpscale = @"bakugan.upscale";
static NSString* const kPrefFXAA = @"bakugan.fxaa";
static NSString* const kPrefSharpen = @"bakugan.sharpen";
static NSString* const kPrefAniso = @"bakugan.aniso";
static NSString* const kPrefGrade = @"bakugan.grade";
static NSString* const kPrefHDTextures = @"bakugan.hdTextures";
static NSString* const kPrefLanguage = @"bakugan.language";
static NSString* const kPrefMute = @"bakugan.mute";

static NSString* const kPrefScreenFill = @"bakugan.screenFill";
static NSString* const kPrefCustomViewport = @"bakugan.customViewport";
static NSString* const kPrefPictureSize = @"bakugan.pictureSize";
static NSString* const kPrefPosX = @"bakugan.posX";
static NSString* const kPrefPosY = @"bakugan.posY";
static NSString* const kPrefFPSCounter = @"bakugan.fpsCounter";
static NSString* const kPrefMetalHUD = @"bakugan.metalHUD";
static NSString* const kPrefAdvancedLogs = @"bakugan.advancedLogs";

static NSString* const kPrefButtonPrompts = @"bakugan.buttonPrompts";
static NSString* const kPrefAutoHideTouch = @"bakugan.autoHideTouchWithPad";
static NSString* const kPrefTouchVisible = @"bakugan.touchVisible";
static NSString* const kPrefTouchOpacity = @"bakugan.touchOpacity";
static NSString* const kPrefSixaxisMode = @"bakugan.sixaxisMode";
static NSString* const kPrefSixaxisSensitivity = @"bakugan.sixaxisSensitivity";
static NSString* const kPrefSixaxisInvertX = @"bakugan.sixaxisInvertX";

static NSArray<NSString*>* all_preference_keys(void)
{
    return @[
        kPrefRenderResolution, kPrefUpscale, kPrefFXAA, kPrefSharpen,
        kPrefAniso, kPrefGrade, kPrefHDTextures, kPrefLanguage, kPrefMute,
        kPrefScreenFill, kPrefCustomViewport, kPrefPictureSize, kPrefPosX, kPrefPosY,
        kPrefFPSCounter, kPrefMetalHUD, kPrefAdvancedLogs,
        kPrefButtonPrompts, kPrefAutoHideTouch, kPrefTouchVisible, kPrefTouchOpacity,
        kPrefSixaxisMode, kPrefSixaxisSensitivity, kPrefSixaxisInvertX,
    ];
}

static void register_default_preferences(void)
{
    [NSUserDefaults.standardUserDefaults registerDefaults:@{
        kPrefRenderResolution : @"720p",
        kPrefUpscale : @"off",
        kPrefFXAA : @NO,
        kPrefSharpen : @0.0,
        kPrefAniso : @1,
        kPrefGrade : @"off",
        kPrefHDTextures : @NO,
        kPrefLanguage : @"auto",
        kPrefMute : @NO,

        kPrefScreenFill : @"fit",
        kPrefCustomViewport : @NO,
        kPrefPictureSize : @100.0,
        kPrefPosX : @0.0,
        kPrefPosY : @0.0,
        kPrefFPSCounter : @NO,
        kPrefMetalHUD : @NO,
        kPrefAdvancedLogs : @NO,

        kPrefButtonPrompts : @"auto",
        kPrefAutoHideTouch : @YES,
        kPrefTouchVisible : @YES,
        kPrefTouchOpacity : @85.0,
        kPrefSixaxisMode : @"hybrid",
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
@property(nonatomic) UILabel* padStatusLabel;
@property(nonatomic) UILabel* metalStatusLabel;
@property(nonatomic) MetalSurface* surface;
@property(nonatomic) UIButton* primaryButton;
@property(nonatomic) UIButton* secondaryProbeButton;
@property(nonatomic) NSURL* gameELF;
@property(nonatomic) NSURL* romfsImageURL;

// Settings UI controls
@property(nonatomic) UIButton* resPickerButton;
@property(nonatomic) UIButton* upscalePickerButton;
@property(nonatomic) UISwitch* fxaaSwitch;
@property(nonatomic) UISlider* sharpenSlider;
@property(nonatomic) UILabel* sharpenValueLabel;
@property(nonatomic) UIButton* anisoPickerButton;
@property(nonatomic) UIButton* gradePickerButton;
@property(nonatomic) UISwitch* hdTexturesSwitch;
@property(nonatomic) UIButton* langPickerButton;
@property(nonatomic) UISwitch* muteSwitch;

@property(nonatomic) UIButton* fillPickerButton;
@property(nonatomic) UISwitch* customViewportSwitch;
@property(nonatomic) UISlider* sizeSlider;
@property(nonatomic) UILabel* sizeValueLabel;
@property(nonatomic) UISlider* posXSlider;
@property(nonatomic) UILabel* posXValueLabel;
@property(nonatomic) UISlider* posYSlider;
@property(nonatomic) UILabel* posYValueLabel;
@property(nonatomic) UISwitch* fpsCounterSwitch;
@property(nonatomic) UISwitch* metalHUDSwitch;
@property(nonatomic) UISwitch* advancedLogsSwitch;

@property(nonatomic) UIButton* promptPickerButton;
@property(nonatomic) UISwitch* autoHideTouchSwitch;
@property(nonatomic) UISwitch* touchVisibleSwitch;
@property(nonatomic) UISlider* touchOpacitySlider;
@property(nonatomic) UILabel* touchOpacityValueLabel;
@property(nonatomic) UIButton* sixaxisModeButton;
@property(nonatomic) UISlider* sixaxisSensSlider;
@property(nonatomic) UILabel* sixaxisSensValueLabel;
@property(nonatomic) UISwitch* sixaxisInvertXSwitch;

#ifdef BAKUGAN_HAS_GUEST
@property(nonatomic) BOOL guestStarted;
@property(nonatomic) BakuganTouchOverlay* touchOverlay;
@property(nonatomic) BakuganSixaxisMotion* sixaxis;
@property(nonatomic) BakuganControllerMonitor* controllerMonitor;
@property(nonatomic) NSTimer* fpsTimer;
@property(nonatomic) unsigned lastPresentFrames;
@property(nonatomic) CFTimeInterval lastFPSTimestamp;
@property(nonatomic) unsigned perfLogTicks;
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
    self.heroIcon.layer.borderColor = [UIColor colorWithWhite:1.0 alpha:0.16].CGColor;
    self.heroIcon.backgroundColor = [UIColor colorWithRed:0.10 green:0.12 blue:0.18 alpha:1.0];
    self.heroIcon.tintColor = [UIColor colorWithRed:0.88 green:0.24 blue:0.22 alpha:1.0];
    self.heroIcon.image = [UIImage systemImageNamed:@"flame.circle.fill"];

    UILabel* titleLabel = [UILabel new];
    titleLabel.text = @"Bakugan: Battle Brawlers";
    titleLabel.font = [UIFont systemFontOfSize:21 weight:UIFontWeightBold];
    titleLabel.textColor = UIColor.whiteColor;
    titleLabel.textAlignment = NSTextAlignmentCenter;
    titleLabel.numberOfLines = 2;

    NSString* shortVer = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"] ?: @"1.0.0";
    NSString* buildNum = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleVersion"] ?: @"1";
    UILabel* versionLabel = [UILabel new];
    versionLabel.text = [NSString stringWithFormat:L(@"Version %@ (%@)", @"Versión %@ (%@)"), shortVer, buildNum];
    versionLabel.font = [UIFont systemFontOfSize:13 weight:UIFontWeightMedium];
    versionLabel.textColor = [UIColor colorWithWhite:0.55 alpha:1.0];
    versionLabel.textAlignment = NSTextAlignmentCenter;

    self.dataStatusLabel = [UILabel new];
    self.dataStatusLabel.font = [UIFont systemFontOfSize:12 weight:UIFontWeightRegular];
    self.dataStatusLabel.textColor = [UIColor colorWithWhite:0.65 alpha:1.0];
    self.dataStatusLabel.textAlignment = NSTextAlignmentCenter;
    self.dataStatusLabel.numberOfLines = 2;

    self.padStatusLabel = [UILabel new];
    self.padStatusLabel.font = [UIFont systemFontOfSize:12 weight:UIFontWeightMedium];
    self.padStatusLabel.textColor = [UIColor colorWithRed:0.42 green:0.78 blue:1.0 alpha:0.95];
    self.padStatusLabel.textAlignment = NSTextAlignmentCenter;
    self.padStatusLabel.numberOfLines = 2;
    self.padStatusLabel.text = L(@"Control: Touch", @"Control: táctil");

    self.primaryButton = [UIButton buttonWithType:UIButtonTypeSystem];
    UIButtonConfiguration* playCfg = [UIButtonConfiguration filledButtonConfiguration];
    playCfg.cornerStyle = UIButtonConfigurationCornerStyleCapsule;
    playCfg.baseBackgroundColor = [UIColor colorWithRed:0.04 green:0.52 blue:1.0 alpha:1.0];
    playCfg.baseForegroundColor = UIColor.whiteColor;
    playCfg.contentInsets = NSDirectionalEdgeInsetsMake(11, 32, 11, 32);
    NSMutableAttributedString* playTitle = [[NSMutableAttributedString alloc]
        initWithString:
#ifdef BAKUGAN_HAS_GUEST
            L(@"Play", @"Jugar")
#else
            L(@"Test Metal", @"Probar Metal")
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

    UIButton* shareLogBtn = [self makeSmallHeroButton:L(@"Share Log", @"Compartir log")
                                                color:[UIColor colorWithRed:0.35 green:0.70 blue:1.0 alpha:1.0]
                                               action:@selector(share_log:)];
    shareLogBtn.enabled = diagnostic_log_url != nil;

    UIButton* clearLogBtn = [self makeSmallHeroButton:L(@"Clear Log", @"Limpiar log")
                                                color:[UIColor colorWithWhite:0.60 alpha:1.0]
                                               action:@selector(clear_log)];
    clearLogBtn.enabled = diagnostic_log_url != nil;

    UIButton* resetBtn = [self makeSmallHeroButton:L(@"Reset", @"Restablecer")
                                             color:[UIColor colorWithWhite:0.60 alpha:1.0]
                                            action:@selector(reset_preferences)];

    UIStackView* utilityRow = [[UIStackView alloc] initWithArrangedSubviews:@[
        clearLogBtn, resetBtn
    ]];
    utilityRow.axis = UILayoutConstraintAxisHorizontal;
    utilityRow.spacing = 14;

    self.secondaryProbeButton = [self makeSmallHeroButton:L(@"Test Metal", @"Probar Metal")
                                                    color:[UIColor colorWithWhite:0.52 alpha:1.0]
                                                   action:@selector(test_metal)];
    self.secondaryProbeButton.hidden = YES;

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
        self.padStatusLabel,
        shareLogBtn,
        utilityRow,
        self.secondaryProbeButton,
        self.metalStatusLabel,
    ]];
    heroStack.axis = UILayoutConstraintAxisVertical;
    heroStack.alignment = UIStackViewAlignmentCenter;
    heroStack.spacing = 6;
    [heroStack setCustomSpacing:12 afterView:versionLabel];
    [heroStack setCustomSpacing:10 afterView:self.primaryButton];
    heroStack.translatesAutoresizingMaskIntoConstraints = NO;
    [heroColumn addSubview:heroStack];

    [NSLayoutConstraint activateConstraints:@[
        [self.heroIcon.widthAnchor constraintEqualToConstant:100],
        [self.heroIcon.heightAnchor constraintEqualToConstant:100],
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
    [self setupControllerMonitor];
    [self refresh_game_data:nil];
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(refresh_game_data:)
        name:UIApplicationDidBecomeActiveNotification object:nil];
}

- (UIButton*)makeSmallHeroButton:(NSString*)title color:(UIColor*)color action:(SEL)action
{
    UIButton* btn = [UIButton buttonWithType:UIButtonTypeSystem];
    [btn setTitle:title forState:UIControlStateNormal];
    btn.titleLabel.font = [UIFont systemFontOfSize:13 weight:UIFontWeightMedium];
    [btn setTitleColor:color forState:UIControlStateNormal];
    [btn addTarget:self action:action forControlEvents:UIControlEventTouchUpInside];
    return btn;
}

- (void)setupControllerMonitor
{
#ifdef BAKUGAN_HAS_GUEST
    __weak typeof(self) weakSelf = self;
    BakuganControllerMonitor* mon = [BakuganControllerMonitor new];
    mon.onChanged = ^(NSInteger count, NSString* name, int style) {
        typeof(self) s = weakSelf;
        if (!s)
            return;
        [s applyControllerStateCount:count name:name style:style];
    };
    self.controllerMonitor = mon;
    [mon start];
    [self applyControllerStateCount:mon.connectedCount name:mon.primaryName style:mon.detectedStyle];
#endif
}

#ifdef BAKUGAN_HAS_GUEST
- (void)applyControllerStateCount:(NSInteger)count name:(NSString*)name style:(int)style
{
    if (count > 0) {
        NSString* sname = (style == 1) ? @"Xbox" : (style == 2) ? @"Nintendo" : @"PlayStation";
        self.padStatusLabel.text = [NSString stringWithFormat:L(@"Controller: %@ (%@)", @"Mando: %@ (%@)"),
            name.length ? name : L(@"Connected", @"Conectado"), sname];
        self.padStatusLabel.textColor = [UIColor colorWithRed:0.35 green:0.88 blue:0.56 alpha:0.95];
    } else {
        self.padStatusLabel.text = L(@"Control: Touch", @"Control: táctil");
        self.padStatusLabel.textColor = [UIColor colorWithRed:0.42 green:0.78 blue:1.0 alpha:0.95];
    }

    if (self.guestStarted) {
        NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
        if (self.touchOverlay) {
            const BOOL autoHide = [d boolForKey:kPrefAutoHideTouch];
            self.touchOverlay.autoHiddenByController = (autoHide && count > 0);
        }
        if ([[d stringForKey:kPrefButtonPrompts] isEqualToString:@"auto"]) {
            bakugan_ios_set_button_prompts(count > 0 ? style : BAKUGAN_PROMPT_PLAYSTATION);
        }
        [self.sixaxis recalibrate];
    }
}
#endif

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
    // 1. Game & Graphics
    [stack addArrangedSubview:[self sectionHeader:L(@"Game & Graphics", @"Juego y Gráficos")]];

    self.resPickerButton = [self makeMenuButton];
    self.upscalePickerButton = [self makeMenuButton];
    self.fxaaSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    UISlider* shSl = nil;
    UILabel* shVal = nil;
    UIView* shRow = [self sliderRowWithTitle:L(@"Sharpness (CAS)", @"Nitidez (CAS)") min:0 max:100
                                   outSlider:&shSl outValue:&shVal action:@selector(onSettingChanged)];
    self.sharpenSlider = shSl;
    self.sharpenValueLabel = shVal;

    self.anisoPickerButton = [self makeMenuButton];
    self.gradePickerButton = [self makeMenuButton];
    self.hdTexturesSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    self.langPickerButton = [self makeMenuButton];
    self.muteSwitch = [self makeSwitchWithAction:@selector(onMuteSwitchChanged)];

    [stack addArrangedSubview:[self cardWithRows:@[
        [self rowWithTitle:L(@"Internal Resolution", @"Resolución interna") rightView:self.resPickerButton],
        [self rowWithTitle:L(@"Upscaling", @"Reescalado") rightView:self.upscalePickerButton],
        [self rowWithTitle:L(@"Anti-Aliasing (FXAA)", @"Suavizado (FXAA)") rightView:self.fxaaSwitch],
        shRow,
        [self rowWithTitle:L(@"Anisotropic Filtering", @"Filtrado anisotrópico") rightView:self.anisoPickerButton],
        [self rowWithTitle:L(@"Color Profile", @"Perfil de color") rightView:self.gradePickerButton],
        [self rowWithTitle:L(@"HD Textures", @"Texturas HD") rightView:self.hdTexturesSwitch],
        [self rowWithTitle:L(@"Game Language", @"Idioma del juego") rightView:self.langPickerButton],
        [self rowWithTitle:L(@"Mute Audio", @"Silenciar sonido") rightView:self.muteSwitch],
    ]]];

    // 2. Display & Performance
    [stack addArrangedSubview:[self sectionHeader:L(@"Display & Performance", @"Pantalla y Rendimiento")]];
    self.fillPickerButton = [self makeMenuButton];
    self.customViewportSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    UISlider *szSl = nil, *pxSl = nil, *pySl = nil;
    UILabel *szVal = nil, *pxVal = nil, *pyVal = nil;
    UIView* szRow = [self sliderRowWithTitle:L(@"Picture Size", @"Tamaño de imagen") min:50 max:100
                                   outSlider:&szSl outValue:&szVal action:@selector(onSettingChanged)];
    UIView* pxRow = [self sliderRowWithTitle:L(@"Horizontal Position", @"Posición horizontal") min:-20 max:20
                                   outSlider:&pxSl outValue:&pxVal action:@selector(onSettingChanged)];
    UIView* pyRow = [self sliderRowWithTitle:L(@"Vertical Position", @"Posición vertical") min:-20 max:20
                                   outSlider:&pySl outValue:&pyVal action:@selector(onSettingChanged)];
    self.sizeSlider = szSl; self.sizeValueLabel = szVal;
    self.posXSlider = pxSl; self.posXValueLabel = pxVal;
    self.posYSlider = pySl; self.posYValueLabel = pyVal;
    self.fpsCounterSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    self.metalHUDSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    self.advancedLogsSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];

    [stack addArrangedSubview:[self cardWithRows:@[
        [self rowWithTitle:L(@"Screen Fit", @"Ajuste de pantalla") rightView:self.fillPickerButton],
        [self rowWithTitle:L(@"Custom Viewport", @"Vista personalizada") rightView:self.customViewportSwitch],
        szRow,
        pxRow,
        pyRow,
        [self rowWithTitle:L(@"FPS Counter", @"Contador de FPS") rightView:self.fpsCounterSwitch],
        [self rowWithTitle:L(@"Metal Performance HUD", @"HUD de rendimiento Metal") rightView:self.metalHUDSwitch],
        [self rowWithTitle:L(@"Advanced Logs", @"Logs avanzados") rightView:self.advancedLogsSwitch],
    ]]];

    // 3. Controls & SIXAXIS
    [stack addArrangedSubview:[self sectionHeader:L(@"Controls & SIXAXIS", @"Controles y SIXAXIS")]];
    self.promptPickerButton = [self makeMenuButton];
    self.autoHideTouchSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    self.touchVisibleSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    UISlider *opSl = nil, *sxSl = nil;
    UILabel *opVal = nil, *sxVal = nil;
    UIView* opRow = [self sliderRowWithTitle:L(@"Touch Opacity", @"Opacidad táctil") min:25 max:100
                                   outSlider:&opSl outValue:&opVal action:@selector(onSettingChanged)];
    self.sixaxisModeButton = [self makeMenuButton];
    UIView* sxRow = [self sliderRowWithTitle:L(@"SIXAXIS Sensitivity", @"Sensibilidad SIXAXIS") min:50 max:200
                                   outSlider:&sxSl outValue:&sxVal action:@selector(onSettingChanged)];
    self.sixaxisInvertXSwitch = [self makeSwitchWithAction:@selector(onSettingChanged)];
    self.touchOpacitySlider = opSl; self.touchOpacityValueLabel = opVal;
    self.sixaxisSensSlider = sxSl; self.sixaxisSensValueLabel = sxVal;

    NSMutableArray<UIView*>* controlRows = [NSMutableArray arrayWithArray:@[
        [self rowWithTitle:L(@"Button Icons", @"Iconos de botones") rightView:self.promptPickerButton],
        [self rowWithTitle:L(@"Hide Touch with Controller", @"Ocultar táctil con mando") rightView:self.autoHideTouchSwitch],
        [self rowWithTitle:L(@"Touch Controls", @"Controles táctiles") rightView:self.touchVisibleSwitch],
        opRow,
#ifdef BAKUGAN_HAS_GUEST
        ({
            UIButton* editBtn = [UIButton buttonWithType:UIButtonTypeSystem];
            [editBtn setTitle:L(@"Customize", @"Personalizar") forState:UIControlStateNormal];
            editBtn.titleLabel.font = [UIFont systemFontOfSize:14 weight:UIFontWeightSemibold];
            [editBtn setTitleColor:[UIColor colorWithRed:0.35 green:0.70 blue:1.0 alpha:1.0] forState:UIControlStateNormal];
            [editBtn addTarget:self action:@selector(openTouchLayoutEditor) forControlEvents:UIControlEventTouchUpInside];
            [self rowWithTitle:L(@"Touch Layout", @"Disposición táctil") rightView:editBtn];
        }),
#endif
        [self rowWithTitle:L(@"SIXAXIS Mode", @"Modo SIXAXIS") rightView:self.sixaxisModeButton],
        sxRow,
        [self rowWithTitle:L(@"Invert X Axis (SIXAXIS)", @"Invertir eje X (SIXAXIS)") rightView:self.sixaxisInvertXSwitch],
    ]];
    [stack addArrangedSubview:[self cardWithRows:controlRows]];

    UILabel* footnote = [UILabel new];
    footnote.text = L(
        @"Copy romfs.img into the game folder.",
        @"Copia romfs.img en la carpeta del juego.");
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

    [self configureMenuButton:self.resPickerButton
                      options:@[
        @[@"720p", @"720p (1x)"],
        @[@"1080p", @"1080p (1.5x)"],
        @[@"1440p", @"1440p (2x)"],
    ]
                 currentValue:[d stringForKey:kPrefRenderResolution]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefRenderResolution];
        [weakSelf loadPreferencesIntoUI];
    }];

    [self configureMenuButton:self.upscalePickerButton
                      options:@[@[@"metalfx", @"MetalFX"], @[@"off", L(@"Off", @"Desactivado")]]
                 currentValue:[d stringForKey:kPrefUpscale]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefUpscale];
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

    [self configureMenuButton:self.gradePickerButton
                      options:@[@[@"off", @"Original"], @[@"vivid", L(@"Vivid", @"Vívido")], @[@"anime", @"Anime"]]
                 currentValue:[d stringForKey:kPrefGrade]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefGrade];
        [weakSelf loadPreferencesIntoUI];
    }];

    [self configureMenuButton:self.langPickerButton
                      options:@[
        @[@"auto", L(@"Auto", @"Automático")], @[@"es", @"Español"], @[@"en", @"English"],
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
        @[@"fit", L(@"Fit (16:9)", @"Ajustar (16:9)")],
        @[@"fill", L(@"Fill (Crop)", @"Llenar (recortar)")],
        @[@"stretch", L(@"Stretch", @"Estirar")],
    ]
                 currentValue:[d stringForKey:kPrefScreenFill]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefScreenFill];
        [weakSelf loadPreferencesIntoUI];
    }];

    [self configureMenuButton:self.promptPickerButton
                      options:@[
        @[@"auto", L(@"Auto", @"Automático")],
        @[@"playstation", @"PlayStation"],
        @[@"xbox", @"Xbox"],
        @[@"nintendo", @"Nintendo"],
    ]
                 currentValue:[d stringForKey:kPrefButtonPrompts]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefButtonPrompts];
        [weakSelf loadPreferencesIntoUI];
    }];

    [self configureMenuButton:self.sixaxisModeButton
                      options:@[
        @[@"hybrid", L(@"Hybrid (Gyro + R3)", @"Híbrido (Gyro + R3)")],
        @[@"sensors", L(@"Gyro Only", @"Solo giroscopio")],
        @[@"rstick", L(@"Right Stick Only", @"Solo stick derecho")],
    ]
                 currentValue:[d stringForKey:kPrefSixaxisMode]
                       onPick:^(NSString* val) {
        [NSUserDefaults.standardUserDefaults setObject:val forKey:kPrefSixaxisMode];
        [weakSelf loadPreferencesIntoUI];
    }];

    self.fxaaSwitch.on = [d boolForKey:kPrefFXAA];
    self.sharpenSlider.value = (float)[d doubleForKey:kPrefSharpen];
    self.hdTexturesSwitch.on = [d boolForKey:kPrefHDTextures];
    self.muteSwitch.on = [d boolForKey:kPrefMute];

    self.customViewportSwitch.on = [d boolForKey:kPrefCustomViewport];
    self.sizeSlider.value = (float)[d doubleForKey:kPrefPictureSize];
    self.posXSlider.value = (float)[d doubleForKey:kPrefPosX];
    self.posYSlider.value = (float)[d doubleForKey:kPrefPosY];
    self.fpsCounterSwitch.on = [d boolForKey:kPrefFPSCounter];
    self.metalHUDSwitch.on = [d boolForKey:kPrefMetalHUD];
    self.advancedLogsSwitch.on = [d boolForKey:kPrefAdvancedLogs];

    self.autoHideTouchSwitch.on = [d boolForKey:kPrefAutoHideTouch];
    self.touchVisibleSwitch.on = [d boolForKey:kPrefTouchVisible];
    self.touchOpacitySlider.value = (float)[d doubleForKey:kPrefTouchOpacity];
    self.sixaxisSensSlider.value = (float)[d doubleForKey:kPrefSixaxisSensitivity];
    self.sixaxisInvertXSwitch.on = [d boolForKey:kPrefSixaxisInvertX];

    [self syncValueLabels];
}

- (void)syncValueLabels
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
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

    NSString* smode = [d stringForKey:kPrefSixaxisMode] ?: @"hybrid";
    const BOOL usesGyro = ![smode isEqualToString:@"rstick"];
    self.sixaxisSensSlider.enabled = usesGyro;
    self.sixaxisInvertXSwitch.enabled = usesGyro;
    self.sixaxisSensSlider.alpha = usesGyro ? 1.0 : 0.4;
}

- (void)onSettingChanged
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    [d setBool:self.fxaaSwitch.on forKey:kPrefFXAA];
    [d setDouble:round(self.sharpenSlider.value) forKey:kPrefSharpen];
    [d setBool:self.hdTexturesSwitch.on forKey:kPrefHDTextures];
    [d setBool:self.customViewportSwitch.on forKey:kPrefCustomViewport];
    [d setDouble:round(self.sizeSlider.value) forKey:kPrefPictureSize];
    [d setDouble:round(self.posXSlider.value) forKey:kPrefPosX];
    [d setDouble:round(self.posYSlider.value) forKey:kPrefPosY];
    [d setBool:self.fpsCounterSwitch.on forKey:kPrefFPSCounter];
    [d setBool:self.metalHUDSwitch.on forKey:kPrefMetalHUD];
    [d setBool:self.advancedLogsSwitch.on forKey:kPrefAdvancedLogs];
    [d setBool:self.autoHideTouchSwitch.on forKey:kPrefAutoHideTouch];
    [d setBool:self.touchVisibleSwitch.on forKey:kPrefTouchVisible];
    [d setDouble:round(self.touchOpacitySlider.value) forKey:kPrefTouchOpacity];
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

- (void)clear_log
{
    if (!diagnostic_log_url)
        return;
    FILE* f = fopen(diagnostic_log_url.fileSystemRepresentation, "w");
    if (f) {
        fclose(f);
        fprintf(stderr, "[launcher] Log reiniciado manualmente\n");
        self.metalStatusLabel.text = L(@"Log cleared.", @"Log limpio.");
    }
}

- (void)reset_preferences
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    for (NSString* key in all_preference_keys())
        [d removeObjectForKey:key];
#ifdef BAKUGAN_HAS_GUEST
    [BakuganTouchOverlay resetSavedLayout];
#endif
    register_default_preferences();
    [self loadPreferencesIntoUI];
#ifdef BAKUGAN_HAS_GUEST
    bakugan_ios_set_mute(0);
    bakugan_ios_sync_movie_mute(0);
#endif
    self.metalStatusLabel.text = L(@"Settings reset.", @"Ajustes restablecidos.");
}

#ifdef BAKUGAN_HAS_GUEST
- (void)openTouchLayoutEditor
{
    UIView* host = [[UIView alloc] initWithFrame:self.view.bounds];
    host.backgroundColor = [UIColor colorWithRed:0.035 green:0.04 blue:0.06 alpha:1.0];
    host.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;

    UIView* frameGuide = [UIView new];
    frameGuide.backgroundColor = [UIColor colorWithRed:0.08 green:0.09 blue:0.13 alpha:0.9];
    frameGuide.layer.cornerRadius = 10.0;
    frameGuide.layer.borderWidth = 1.0;
    frameGuide.layer.borderColor = [UIColor colorWithWhite:1.0 alpha:0.12].CGColor;
    frameGuide.translatesAutoresizingMaskIntoConstraints = NO;
    [host addSubview:frameGuide];

    NSLayoutConstraint* wMatch = [frameGuide.widthAnchor constraintLessThanOrEqualToAnchor:host.widthAnchor multiplier:0.94];
    NSLayoutConstraint* hMatch = [frameGuide.heightAnchor constraintLessThanOrEqualToAnchor:host.heightAnchor multiplier:0.86];
    [NSLayoutConstraint activateConstraints:@[
        [frameGuide.centerXAnchor constraintEqualToAnchor:host.centerXAnchor],
        [frameGuide.centerYAnchor constraintEqualToAnchor:host.centerYAnchor],
        [frameGuide.widthAnchor constraintEqualToAnchor:frameGuide.heightAnchor multiplier:16.0 / 9.0],
        wMatch, hMatch,
        ({ NSLayoutConstraint* c = [frameGuide.widthAnchor constraintEqualToAnchor:host.widthAnchor multiplier:0.92]; c.priority = UILayoutPriorityDefaultHigh; c; }),
    ]];

    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    BakuganTouchOverlay* preview = [[BakuganTouchOverlay alloc] initWithFrame:host.bounds];
    preview.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    preview.controlsOpacity = MAX(0.25, MIN(1.0, [d doubleForKey:kPrefTouchOpacity] / 100.0));
    preview.fpsHidden = YES;
    preview.editMode = YES;
    __weak UIView* weakHost = host;
    preview.onEditFinished = ^{
        [weakHost removeFromSuperview];
    };
    [host addSubview:preview];
    [self.view addSubview:host];
}
#endif

static NSUInteger count_files_with_prefix(NSURL* dir)
{
    if (!dir)
        return 0;
    NSArray<NSURL*>* items = [NSFileManager.defaultManager
        contentsOfDirectoryAtURL:dir includingPropertiesForKeys:nil
                         options:NSDirectoryEnumerationSkipsHiddenFiles error:nil];
    return items.count;
}

- (void)refresh_game_data:(NSNotification*)notification
{
#ifdef BAKUGAN_HAS_GUEST
    [self.controllerMonitor refresh];
    if (self.guestStarted)
        return;
#endif
    self.gameELF = nil;
    self.romfsImageURL = nil;
#ifdef BAKUGAN_HAS_GUEST
    self.primaryButton.enabled = NO;
#endif
    NSFileManager* files = NSFileManager.defaultManager;
    fprintf(stderr, "[data] Scan (%s): romfs.img / game/PS3_GAME/USRDIR/EBOOT.elf\n",
            notification ? "foreground" : "startup");
    NSError* directory_error = nil;
    NSURL* documents = [files URLForDirectory:NSDocumentDirectory inDomain:NSUserDomainMask
                               appropriateForURL:nil create:YES error:&directory_error];
    NSURL* game = [documents URLByAppendingPathComponent:@"game" isDirectory:YES];
    if (!game || ![files createDirectoryAtURL:game withIntermediateDirectories:YES
                                    attributes:nil error:&directory_error]) {
        fprintf(stderr, "[data] Documents/game unavailable: %s\n",
                directory_error.description.UTF8String ?: "unknown error");
        self.dataStatusLabel.text = L(@"Could not open the game folder.", @"No se pudo abrir la carpeta game.");
        return;
    }

#ifdef BAKUGAN_HAS_GUEST
    NSURL* support = [files URLsForDirectory:NSApplicationSupportDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL* data = [support URLByAppendingPathComponent:@"Bakugan" isDirectory:YES];
    if (!data || !bakugan_ios_prepare_saves(data.fileSystemRepresentation, game.fileSystemRepresentation)) {
        self.dataStatusLabel.text = L(@"Could not prepare saves. Check free space and the game folder.",
                                      @"No se pudieron preparar las partidas. Revisa el espacio y la carpeta game.");
        return;
    }
#endif

    NSUInteger hdCount = count_files_with_prefix([documents URLByAppendingPathComponent:@"hd_textures"]);
    if (!hdCount)
        hdCount = count_files_with_prefix([documents URLByAppendingPathComponent:@"mods/hd_textures"]);
    if (!hdCount)
        hdCount = count_files_with_prefix([NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:@"hd_textures"]);
    NSUInteger promptCount = count_files_with_prefix([documents URLByAppendingPathComponent:@"button_prompts/xbox"]) +
                             count_files_with_prefix([documents URLByAppendingPathComponent:@"button_prompts/nintendo"]);
    if (!promptCount) {
        promptCount = count_files_with_prefix([NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:@"button_prompts/xbox"]) +
                      count_files_with_prefix([NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:@"button_prompts/nintendo"]);
    }

    UIImage* bundleIcon = [UIImage imageNamed:@"AppIcon.png"] ?: [UIImage imageNamed:@"AppIcon60x60@3x.png"];

#ifdef BAKUGAN_HAS_GUEST
    NSURL* romfs = [documents URLByAppendingPathComponent:@"romfs.img" isDirectory:NO];
    NSNumber* romfs_is_file = nil;
    if ([romfs getResourceValue:&romfs_is_file forKey:NSURLIsRegularFileKey error:nil] &&
        romfs_is_file.boolValue && [files isReadableFileAtPath:romfs.path] &&
        bakugan_ios_romfs_mount(romfs.fileSystemRepresentation) == 0) {
        int is_dir = 0;
        uint64_t elf_bytes = 0;
        if (bakugan_ios_romfs_lookup("PS3_GAME/USRDIR/EBOOT.elf", NULL, &is_dir, NULL, &elf_bytes) == 0 &&
            !is_dir && elf_bytes == 7144736u) {
            UIImage* discIcon = nil;
            uint8_t* iconBuf = NULL;
            size_t iconSize = 0;
            if (bakugan_ios_romfs_read_all("PS3_GAME/ICON0.PNG", &iconBuf, &iconSize) == 0 && iconBuf && iconSize) {
                NSData* iconData = [NSData dataWithBytesNoCopy:iconBuf length:iconSize freeWhenDone:YES];
                discIcon = [UIImage imageWithData:iconData];
            } else {
                free(iconBuf);
            }
            self.heroIcon.image = discIcon ?: (bundleIcon ?: [UIImage systemImageNamed:@"flame.circle.fill"]);
            self.romfsImageURL = romfs;
            self.primaryButton.enabled = YES;
            fprintf(stderr, "[data] romfs.img ready (%llu ELF bytes) hd=%lu prompts=%lu\n",
                    (unsigned long long)elf_bytes, (unsigned long)hdCount, (unsigned long)promptCount);
            if (hdCount || promptCount) {
                self.dataStatusLabel.text = [NSString stringWithFormat:
                    L(@"Ready (romfs.img) · HD: %lu · Icons: %lu", @"Listo (romfs.img) · HD: %lu · Iconos: %lu"),
                    (unsigned long)hdCount, (unsigned long)promptCount];
            } else {
                self.dataStatusLabel.text = L(@"Ready to play (romfs.img).", @"Datos listos para jugar (romfs.img).");
            }
            return;
        }
        bakugan_ios_romfs_unmount();
    }
#endif

    NSURL* title = [game URLByAppendingPathComponent:@"PS3_GAME" isDirectory:YES];
    NSURL* icon = [title URLByAppendingPathComponent:@"ICON0.PNG" isDirectory:NO];
    UIImage* discIcon = [UIImage imageWithContentsOfFile:icon.path];
    if (discIcon) {
        self.heroIcon.image = discIcon;
    } else if (bundleIcon) {
        self.heroIcon.image = bundleIcon;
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
        self.dataStatusLabel.text = L(
            @"Copy romfs.img into Files → Bakugan Battle Brawlers.",
            @"Copia romfs.img en Archivos → Bakugan Battle Brawlers.");
        return;
    }

    NSNumber* elf_size = nil;
    [elf getResourceValue:&elf_size forKey:NSURLFileSizeKey error:NULL];
    fprintf(stderr, "[data] ELF readable (%s bytes) hd=%lu prompts=%lu\n",
            elf_size.stringValue.UTF8String ?: "unknown",
            (unsigned long)hdCount, (unsigned long)promptCount);
    self.gameELF = elf;
#ifdef BAKUGAN_HAS_GUEST
    if (hdCount || promptCount) {
        self.dataStatusLabel.text = [NSString stringWithFormat:
            L(@"Ready · HD: %lu · Icons: %lu", @"Listo · HD: %lu · Iconos: %lu"),
            (unsigned long)hdCount, (unsigned long)promptCount];
    } else {
        self.dataStatusLabel.text = L(@"Ready to play.", @"Datos listos para jugar.");
    }
    self.primaryButton.enabled = YES;
#else
    self.dataStatusLabel.text = L(@"Game data detected. Run the Metal test.", @"Datos detectados. Ejecuta la prueba Metal.");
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
        L(@"RSX pixel verified. Metal active.", @"Píxel RSX verificado. Metal activo.");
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

    UIScreen* screen = self.view.window.windowScene.screen ?: UIScreen.mainScreen;
    const CGFloat scale = screen ? screen.nativeScale : 2.0;
    uint32_t pxW = (uint32_t)lround(self.surface.bounds.size.width * scale);
    uint32_t pxH = (uint32_t)lround(self.surface.bounds.size.height * scale);
    if (pxW > 2560u) {
        pxH = (uint32_t)((uint64_t)pxH * 2560u / pxW);
        pxW = 2560u;
    }
    if (pxH > 1440u) {
        pxW = (uint32_t)((uint64_t)pxW * 1440u / pxH);
        pxH = 1440u;
    }
    bakugan_metal_set_output_pixels(pxW, pxH);

    NSString* upscale = [d stringForKey:kPrefUpscale] ?: @"metalfx";
    uint32_t drawW = pxW, drawH = pxH;
    if (![upscale isEqualToString:@"metalfx"]) {
        NSString* res = [d stringForKey:kPrefRenderResolution] ?: @"1080p";
        if ([res isEqualToString:@"1440p"]) { drawW = 2560u; drawH = 1440u; }
        else if ([res isEqualToString:@"1080p"]) { drawW = 1920u; drawH = 1080u; }
        else { drawW = 1280u; drawH = 720u; }
    }
    if (drawW && drawH) {
        CAMetalLayer* ml = (CAMetalLayer*)self.surface.layer;
        if ((uint32_t)ml.drawableSize.width != drawW || (uint32_t)ml.drawableSize.height != drawH)
            ml.drawableSize = CGSizeMake((CGFloat)drawW, (CGFloat)drawH);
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

static int resolve_prompt_style_code(NSString* pref, int detected, NSInteger count)
{
    if ([pref isEqualToString:@"xbox"])
        return BAKUGAN_PROMPT_XBOX;
    if ([pref isEqualToString:@"nintendo"])
        return BAKUGAN_PROMPT_NINTENDO;
    if ([pref isEqualToString:@"playstation"])
        return BAKUGAN_PROMPT_PLAYSTATION;
    return count > 0 ? detected : BAKUGAN_PROMPT_PLAYSTATION;
}

static int sixaxis_mode_code(NSString* pref)
{
    if ([pref isEqualToString:@"sensors"])
        return 1;
    if ([pref isEqualToString:@"rstick"])
        return 2;
    return 0;
}

- (void)applyRuntimeEnvironment
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;

    NSString* res = [d stringForKey:kPrefRenderResolution] ?: @"1080p";
    setenv("PS3_RENDER_RESOLUTION", res.UTF8String, 1);

    NSString* upscale = [d stringForKey:kPrefUpscale] ?: @"metalfx";
    setenv("PS3_UPSCALE", upscale.UTF8String, 1);

    setenv("PS3_FPS_CAP", "30", 1);

    setenv("PS3_AA", [d boolForKey:kPrefFXAA] ? "fxaa" : "off", 1);

    const double sharpen = MAX(0.0, MIN(100.0, [d doubleForKey:kPrefSharpen])) / 100.0;
    char sharpBuf[16];
    snprintf(sharpBuf, sizeof sharpBuf, "%.2f", sharpen);
    setenv("PS3_SHARPEN", sharpBuf, 1);

    const long aniso = MAX(1, [d integerForKey:kPrefAniso]);
    char anisoBuf[16];
    snprintf(anisoBuf, sizeof anisoBuf, "%ld", aniso);
    setenv("PS3_ANISO", anisoBuf, 1);

    NSString* grade = [d stringForKey:kPrefGrade] ?: @"off";
    setenv("PS3_GRADE", grade.UTF8String, 1);

    const BOOL hdOn = [d boolForKey:kPrefHDTextures];
    setenv("PS3_HD_TEX", hdOn ? "1" : "0", 1);
    const unsigned long long physMB = NSProcessInfo.processInfo.physicalMemory >> 20;
    setenv("PS3_HD_TEX_BUDGET_MB", (physMB >= 8000ull) ? "768" : "512", 1);

    NSString* lang = resolved_language_code([d stringForKey:kPrefLanguage]);
    setenv("PS3_LANG", lang.UTF8String, 1);

    const BOOL muted = [d boolForKey:kPrefMute];
    if (muted)
        setenv("PS3_MUTE", "1", 1);
    else
        unsetenv("PS3_MUTE");
    bakugan_ios_set_mute(muted ? 1 : 0);

    NSString* promptPref = [d stringForKey:kPrefButtonPrompts] ?: @"auto";
    const int pstyle = resolve_prompt_style_code(
        promptPref, self.controllerMonitor.detectedStyle, self.controllerMonitor.connectedCount);
    NSURL* docs = [NSFileManager.defaultManager URLForDirectory:NSDocumentDirectory
        inDomain:NSUserDomainMask appropriateForURL:nil create:YES error:nil];
    const char* bundleDir = NSBundle.mainBundle.resourcePath.fileSystemRepresentation;
    bakugan_ios_tex_override_init(docs ? docs.fileSystemRepresentation : NULL, bundleDir,
                                  hdOn ? 1 : 0, pstyle);

    fprintf(stderr,
            "[settings] res=%s upscale=%s fps=30 aa=%s sharpen=%s aniso=%s grade=%s hd=%d lang=%s mute=%d prompts=%s\n",
            res.UTF8String, upscale.UTF8String,
            [d boolForKey:kPrefFXAA] ? "fxaa" : "off",
            sharpBuf, anisoBuf, grade.UTF8String, hdOn ? 1 : 0,
            lang.UTF8String, muted ? 1 : 0, promptPref.UTF8String);

    if ([d boolForKey:kPrefAdvancedLogs]) {
        id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
        BOOL mfxSupported = NO;
        if (@available(iOS 16.0, *))
            mfxSupported = dev && [MTLFXSpatialScalerDescriptor supportsDevice:dev];
        UIScreen* screen = self.view.window.windowScene.screen ?: UIScreen.mainScreen;
        unsigned hdf = 0, xf = 0, nf = 0, hdh = 0, ph = 0;
        bakugan_ios_tex_override_stats(&hdf, &xf, &nf, &hdh, &ph);
        fprintf(stderr,
                "[DIAG] gpu='%s' screen=%.0fx%.0f@%.1fx metalfx=%d hd_files=%u prompt_packs=(xbox=%u,switch=%u) pad=%ld('%s')\n",
                dev ? dev.name.UTF8String : "none",
                screen.bounds.size.width, screen.bounds.size.height, screen.nativeScale,
                mfxSupported ? 1 : 0, hdf, xf, nf,
                (long)self.controllerMonitor.connectedCount,
                self.controllerMonitor.primaryName.UTF8String ?: "none");
    }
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
        if (!s)
            return;
        if (s.sixaxis)
            s.sixaxis.landscapeLeft = [s isLandscapeLeftOrientation];
        if (s.guestStarted)
            [s updateGameSurfaceFrame];
    }];
}

- (void)openInGameQuickMenuFromView:(UIView*)source
{
    NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
    UIAlertController* menu = [UIAlertController alertControllerWithTitle:L(@"Quick Options", @"Opciones rápidas")
                                                                  message:nil
                                                           preferredStyle:UIAlertControllerStyleActionSheet];

    __weak typeof(self) weakSelf = self;
    [menu addAction:[UIAlertAction actionWithTitle:L(@"Recalibrate SIXAXIS Gyro", @"Recalibrar giroscopio SIXAXIS")
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        [weakSelf.sixaxis recalibrate];
    }]];

    NSString* curSixaxis = [d stringForKey:kPrefSixaxisMode] ?: @"hybrid";
    NSString* curSixaxisTitle = [curSixaxis isEqualToString:@"sensors"] ? L(@"SIXAXIS Mode: Gyro Only", @"Modo SIXAXIS: Solo giroscopio")
                              : [curSixaxis isEqualToString:@"rstick"]  ? L(@"SIXAXIS Mode: Right Stick Only", @"Modo SIXAXIS: Solo stick derecho")
                                                                        : L(@"SIXAXIS Mode: Hybrid", @"Modo SIXAXIS: Híbrido");
    [menu addAction:[UIAlertAction actionWithTitle:curSixaxisTitle
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        NSString* now = [d stringForKey:kPrefSixaxisMode] ?: @"hybrid";
        NSString* next = [now isEqualToString:@"hybrid"]  ? @"sensors"
                       : [now isEqualToString:@"sensors"] ? @"rstick" : @"hybrid";
        [d setObject:next forKey:kPrefSixaxisMode];
        const int mcode = sixaxis_mode_code(next);
        bakugan_ios_set_sixaxis_mode(mcode);
        weakSelf.sixaxis.enabled = (mcode != 2);
        [weakSelf loadPreferencesIntoUI];
    }]];

    NSString* curPrompt = [d stringForKey:kPrefButtonPrompts] ?: @"auto";
    NSString* curPromptTitle = [NSString stringWithFormat:L(@"Icons: %@", @"Iconos: %@"),
        [curPrompt isEqualToString:@"xbox"] ? @"Xbox" :
        [curPrompt isEqualToString:@"nintendo"] ? @"Nintendo" :
        [curPrompt isEqualToString:@"playstation"] ? @"PlayStation" : L(@"Auto", @"Automático")];
    [menu addAction:[UIAlertAction actionWithTitle:curPromptTitle
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        NSString* now = [d stringForKey:kPrefButtonPrompts] ?: @"auto";
        NSString* next = [now isEqualToString:@"auto"]        ? @"playstation"
                       : [now isEqualToString:@"playstation"] ? @"xbox"
                       : [now isEqualToString:@"xbox"]        ? @"nintendo" : @"auto";
        [d setObject:next forKey:kPrefButtonPrompts];
        const int ps = resolve_prompt_style_code(
            next, weakSelf.controllerMonitor.detectedStyle, weakSelf.controllerMonitor.connectedCount);
        bakugan_ios_set_button_prompts(ps);
        [weakSelf loadPreferencesIntoUI];
    }]];

    const BOOL touchOn = self.touchOverlay.controlsVisible;
    [menu addAction:[UIAlertAction actionWithTitle:touchOn ? L(@"Touch Controls: Visible", @"Controles táctiles: Visibles")
                                                           : L(@"Touch Controls: Hidden", @"Controles táctiles: Ocultos")
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        const BOOL next = !weakSelf.touchOverlay.controlsVisible;
        weakSelf.touchOverlay.controlsVisible = next;
        [d setBool:next forKey:kPrefTouchVisible];
        weakSelf.touchVisibleSwitch.on = next;
    }]];

    [menu addAction:[UIAlertAction actionWithTitle:L(@"Edit Touch Layout", @"Editar controles táctiles")
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        weakSelf.touchOverlay.editMode = YES;
    }]];

    const BOOL muted = bakugan_ios_is_muted() != 0;
    [menu addAction:[UIAlertAction actionWithTitle:muted ? L(@"Sound: Muted (Enable)", @"Sonido: Silenciado (activar)")
                                                         : L(@"Sound: Active (Mute)", @"Sonido: Activo (silenciar)")
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        const BOOL next = (bakugan_ios_is_muted() == 0);
        bakugan_ios_set_mute(next ? 1 : 0);
        bakugan_ios_sync_movie_mute(next ? 1 : 0);
        [d setBool:next forKey:kPrefMute];
        weakSelf.muteSwitch.on = next;
    }]];

    [menu addAction:[UIAlertAction actionWithTitle:L(@"Touch Opacity: 45%", @"Opacidad táctil: 45 %")
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        weakSelf.touchOverlay.controlsOpacity = 0.45;
        [d setDouble:45.0 forKey:kPrefTouchOpacity];
        weakSelf.touchOpacitySlider.value = 45.0f;
        [weakSelf syncValueLabels];
    }]];

    [menu addAction:[UIAlertAction actionWithTitle:L(@"Touch Opacity: 85%", @"Opacidad táctil: 85 %")
                                             style:UIAlertActionStyleDefault
                                           handler:^(UIAlertAction* action) {
        (void)action;
        weakSelf.touchOverlay.controlsOpacity = 0.85;
        [d setDouble:85.0 forKey:kPrefTouchOpacity];
        weakSelf.touchOpacitySlider.value = 85.0f;
        [weakSelf syncValueLabels];
    }]];

    [menu addAction:[UIAlertAction actionWithTitle:L(@"Close", @"Cerrar") style:UIAlertActionStyleCancel handler:nil]];
    menu.popoverPresentationController.sourceView = source;
    menu.popoverPresentationController.sourceRect = source.bounds;
    [self presentViewController:menu animated:YES completion:nil];
}

static void ios_memory_mb(double* phys_mb, double* avail_mb)
{
    task_vm_info_data_t info;
    mach_msg_type_number_t count = TASK_VM_INFO_COUNT;
    if (task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&info, &count) == KERN_SUCCESS)
        *phys_mb = (double)info.phys_footprint / (1024.0 * 1024.0);
    else
        *phys_mb = 0.0;
    *avail_mb = (double)os_proc_available_memory() / (1024.0 * 1024.0);
}

// Advanced logs only. One fully occupied core counts as 100% process CPU.
static void ios_log_power(double now)
{
    static double prev_cpu, prev_time;
    struct rusage usage;
    if (getrusage(RUSAGE_SELF, &usage) != 0) return;
    const double cpu = usage.ru_utime.tv_sec + usage.ru_stime.tv_sec +
        (usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) * 1e-6;
    const double elapsed = now - prev_time;
    const double load = elapsed > 0 ? 100.0 * (cpu - prev_cpu) / elapsed : 0;
    prev_time = now;
    prev_cpu = cpu;
    if (elapsed <= 0 || elapsed > 8) return;

    // IDs match the runtime's PORTTID and hosttid entries. Mach reports a
    // recent per-thread estimate separately from the interval average above.
    thread_act_array_t threads = NULL;
    mach_msg_type_number_t count = 0;
    struct { uint64_t tid; int load; } top[4] = {0};
    if (task_threads(mach_task_self(), &threads, &count) == KERN_SUCCESS) {
        for (mach_msg_type_number_t i = 0; i < count; ++i) {
            thread_basic_info_data_t basic;
            thread_identifier_info_data_t ident;
            mach_msg_type_number_t n = THREAD_BASIC_INFO_COUNT;
            if (thread_info(threads[i], THREAD_BASIC_INFO, (thread_info_t)&basic, &n) == KERN_SUCCESS &&
                !(basic.flags & TH_FLAGS_IDLE) && basic.cpu_usage > top[3].load) {
                n = THREAD_IDENTIFIER_INFO_COUNT;
                if (thread_info(threads[i], THREAD_IDENTIFIER_INFO, (thread_info_t)&ident, &n) == KERN_SUCCESS) {
                    int j = 3;
                    while (j && top[j - 1].load < basic.cpu_usage) {
                        top[j] = top[j - 1];
                        --j;
                    }
                    top[j].tid = ident.thread_id;
                    top[j].load = basic.cpu_usage;
                }
            }
            mach_port_deallocate(mach_task_self(), threads[i]);
        }
        vm_deallocate(mach_task_self(), (vm_address_t)threads, count * sizeof(*threads));
    }
    const char* thermal = "unknown";
    switch (NSProcessInfo.processInfo.thermalState) {
        case NSProcessInfoThermalStateNominal: thermal = "nominal"; break;
        case NSProcessInfoThermalStateFair: thermal = "fair"; break;
        case NSProcessInfoThermalStateSerious: thermal = "serious"; break;
        case NSProcessInfoThermalStateCritical: thermal = "critical"; break;
        default: break;
    }
    fprintf(stderr, "[POWER] cpu_pct=%.1f thermal=%s hot_tid_pct=%llu/%.0f,%llu/%.0f,%llu/%.0f,%llu/%.0f\n",
            load, thermal, top[0].tid, top[0].load * 100.0 / TH_USAGE_SCALE,
            top[1].tid, top[1].load * 100.0 / TH_USAGE_SCALE,
            top[2].tid, top[2].load * 100.0 / TH_USAGE_SCALE,
            top[3].tid, top[3].load * 100.0 / TH_USAGE_SCALE);
}

- (void)startFPSTimerIfNeeded
{
    [self.fpsTimer invalidate];
    self.fpsTimer = nil;
    const BOOL advLogs = [NSUserDefaults.standardUserDefaults boolForKey:kPrefAdvancedLogs];
    if (self.touchOverlay.fpsHidden && !advLogs)
        return;
    self.lastPresentFrames = bakugan_ios_present_frame_count();
    self.lastFPSTimestamp = CACurrentMediaTime();
    self.perfLogTicks = 0;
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
            if (!s.touchOverlay.fpsHidden)
                [s.touchOverlay updateFPS:fps];
            s.lastPresentFrames = cur;
            s.lastFPSTimestamp = now;
        }
        s.perfLogTicks++;
        if (advLogs && (s.perfLogTicks % 10u) == 0u) {
            double avg = 0, p95 = 0, mx = 0, ram = 0, avail = 0;
            const double pfps = bakugan_ios_perf_sample(&avg, &p95, &mx);
            unsigned hdf = 0, xf = 0, nf = 0, hdh = 0, ph = 0;
            bakugan_ios_tex_override_stats(&hdf, &xf, &nf, &hdh, &ph);
            ios_memory_mb(&ram, &avail);
            ios_log_power(now);
            fprintf(stderr,
                    "[PERF] gpu='%s' fps=%.1f avg=%.2fms p95=%.2fms max=%.2fms ram=%.1fMB avail=%.1fMB hd_hits=%u prompt_hits=%u\n",
                    bakugan_ios_gpu_name(), pfps, avg, p95, mx, ram, avail, hdh, ph);
        }
    }];
}

- (void)start_game
{
    NSURL* support = [NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory
                                                           inDomains:NSUserDomainMask].firstObject;
    NSURL* data = [support URLByAppendingPathComponent:@"Bakugan" isDirectory:YES];
    NSURL* elf = self.gameELF;

    if (self.romfsImageURL) {
        if (!bakugan_ios_romfs_is_mounted() &&
            bakugan_ios_romfs_mount(self.romfsImageURL.fileSystemRepresentation) != 0) {
            self.dataStatusLabel.text = L(@"Failed to mount romfs.img.", @"No se pudo montar romfs.img.");
            return;
        }
        int is_dir = 0;
        uint64_t elf_bytes = 0;
        if (bakugan_ios_romfs_lookup("PS3_GAME/USRDIR/EBOOT.elf", NULL, &is_dir, NULL, &elf_bytes) != 0 ||
            is_dir || elf_bytes == 0) {
            self.dataStatusLabel.text = L(@"EBOOT.elf not found inside romfs.img.", @"No se encontró EBOOT.elf en romfs.img.");
            return;
        }
        NSURL* cachedElf = [data URLByAppendingPathComponent:@"cache/PS3_GAME/USRDIR/EBOOT.elf" isDirectory:NO];
        NSNumber* existingSize = nil;
        [cachedElf getResourceValue:&existingSize forKey:NSURLFileSizeKey error:nil];
        if (!existingSize || existingSize.unsignedLongLongValue != elf_bytes || !matches_pal_elf(cachedElf)) {
            if (bakugan_ios_romfs_extract("PS3_GAME/USRDIR/EBOOT.elf", cachedElf.fileSystemRepresentation) != 0) {
                self.dataStatusLabel.text = L(@"Could not extract EBOOT.elf from romfs.img.", @"No se pudo extraer EBOOT.elf de romfs.img.");
                return;
            }
        }
        elf = cachedElf;
    }

    if (!matches_pal_elf(elf)) {
        fprintf(stderr, "[launcher] ELF validation failed for BLES00758\n");
        self.dataStatusLabel.text = L(@"Decrypted ELF does not match BLES00758.", @"El ELF descifrado no coincide con BLES00758.");
        return;
    }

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
    CAMetalLayer* layer = (CAMetalLayer*)self.surface.layer;
    if ([d boolForKey:kPrefMetalHUD])
        layer.developerHUDProperties = @{@"mode" : @"default"};
    else
        layer.developerHUDProperties = @{@"mode" : @"disabled"};

    BakuganTouchOverlay* overlay = [[BakuganTouchOverlay alloc] initWithFrame:self.view.bounds];
    overlay.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    overlay.controlsVisible = [d boolForKey:kPrefTouchVisible];
    overlay.autoHiddenByController = ([d boolForKey:kPrefAutoHideTouch] &&
                                      self.controllerMonitor.connectedCount > 0);
    overlay.controlsOpacity = MAX(0.25, MIN(1.0, [d doubleForKey:kPrefTouchOpacity] / 100.0));
    overlay.fpsHidden = ![d boolForKey:kPrefFPSCounter];
    __weak typeof(self) weakSelf = self;
    overlay.onGearTapped = ^(UIView* source) {
        [weakSelf openInGameQuickMenuFromView:source];
    };
    [self.view addSubview:overlay];
    self.touchOverlay = overlay;

    const int smode = sixaxis_mode_code([d stringForKey:kPrefSixaxisMode]);
    bakugan_ios_set_sixaxis_mode(smode);
    BakuganSixaxisMotion* sixaxis = [BakuganSixaxisMotion new];
    sixaxis.enabled = (smode != 2);
    sixaxis.sensitivity = (float)MAX(0.5, MIN(2.0, [d doubleForKey:kPrefSixaxisSensitivity] / 100.0));
    sixaxis.invertX = [d boolForKey:kPrefSixaxisInvertX];
    sixaxis.landscapeLeft = [self isLandscapeLeftOrientation];
    [sixaxis start];
    self.sixaxis = sixaxis;

    [self updateGameSurfaceFrame];
    [self startFPSTimerIfNeeded];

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
                    L(@"Session ended (%d). Restart app before playing again.",
                      @"Sesión terminada (%d). Reinicia antes de volver a jugar."), status];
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
    fprintf(stderr, "\n[launcher] %s | Bakugan Battle Brawlers %s (%s) | %s | %s %s\n",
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

static void crash_signal_handler(int sig)
{
    void* bt[64];
    const int n = backtrace(bt, 64);
    dprintf(STDERR_FILENO, "\n[CRASH] signal=%d\n", sig);
    backtrace_symbols_fd(bt, n, STDERR_FILENO);
    signal(sig, SIG_DFL);
    raise(sig);
}

static void uncaught_exception_handler(NSException* ex)
{
    fprintf(stderr, "\n[CRASH] NSException %s: %s\n%s\n",
            ex.name.UTF8String ?: "", ex.reason.UTF8String ?: "",
            ex.callStackSymbols.description.UTF8String ?: "");
    fflush(stderr);
}

static void install_crash_handlers(void)
{
    NSSetUncaughtExceptionHandler(&uncaught_exception_handler);
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = crash_signal_handler;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = (int)SA_RESETHAND;
    const int sigs[] = {SIGSEGV, SIGBUS, SIGABRT, SIGILL, SIGTRAP, SIGFPE};
    for (size_t i = 0; i < sizeof sigs / sizeof sigs[0]; i++)
        sigaction(sigs[i], &sa, NULL);
}

int main(int argc, char* argv[])
{
    @autoreleasepool {
        start_diagnostics();
        install_crash_handlers();
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(LauncherDelegate.class));
    }
}
