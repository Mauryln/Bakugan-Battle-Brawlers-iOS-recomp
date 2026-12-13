#import <QuartzCore/CAMetalLayer.h>
#import <UIKit/UIKit.h>

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "metal_probe.h"
#ifdef BAKUGAN_HAS_GUEST
#import <AVFoundation/AVFoundation.h>
#import <CommonCrypto/CommonDigest.h>
#include "cellPad.h"
#include "guest_port.h"
extern void SDL_SetMainReady(void);
extern void bakugan_ios_set_movie_layer(void* layer);
extern void bakugan_ios_set_save_picker(UIViewController* controller);
#endif

static NSURL* diagnostic_log_url;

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
@property(nonatomic) UILabel* data_status;
@property(nonatomic) UILabel* metal_status;
@property(nonatomic) MetalSurface* surface;
@property(nonatomic) UIButton* metal_button;
@property(nonatomic) NSURL* game_elf;
#ifdef BAKUGAN_HAS_GUEST
@property(nonatomic) UIButton* play_button;
@property(nonatomic) BOOL guest_started;
@property(nonatomic) UIStackView* controls;
@property(nonatomic) UIStackView* touch_controls;
@property(nonatomic) NSArray<NSLayoutConstraint*>* preview_layout;
@property(nonatomic) NSArray<NSLayoutConstraint*>* game_layout;
#endif
@end

@implementation LauncherController
- (void)viewDidLoad
{
    [super viewDidLoad];
    self.view.backgroundColor = UIColor.systemBackgroundColor;

    UILabel* title = [UILabel new];
    title.text = @"Bakugan Metal";
    title.font = [UIFont preferredFontForTextStyle:UIFontTextStyleLargeTitle];
    self.data_status = [UILabel new];
    self.data_status.numberOfLines = 0;
    self.data_status.font = [UIFont preferredFontForTextStyle:UIFontTextStyleSubheadline];

    self.metal_status = [UILabel new];
    self.metal_status.numberOfLines = 0;
    self.metal_status.font = [UIFont preferredFontForTextStyle:UIFontTextStyleSubheadline];
    self.metal_button = [UIButton buttonWithType:UIButtonTypeSystem];
    [self.metal_button setTitle:@"Probar Metal" forState:UIControlStateNormal];
    [self.metal_button addTarget:self action:@selector(test_metal) forControlEvents:UIControlEventTouchUpInside];

    UIButton* share = [UIButton buttonWithType:UIButtonTypeSystem];
    [share setTitle:diagnostic_log_url ? @"Compartir log" : @"Log no disponible"
           forState:UIControlStateNormal];
    share.enabled = diagnostic_log_url != nil;
    [share addTarget:self action:@selector(share_log:) forControlEvents:UIControlEventTouchUpInside];

    UIStackView* controls = [[UIStackView alloc] initWithArrangedSubviews:
        @[title, self.data_status, self.metal_status, self.metal_button, share]];
    controls.axis = UILayoutConstraintAxisVertical;
    controls.alignment = UIStackViewAlignmentLeading;
    controls.spacing = 10;
    controls.translatesAutoresizingMaskIntoConstraints = NO;
#ifdef BAKUGAN_HAS_GUEST
    self.controls = controls;
    self.play_button = [UIButton buttonWithType:UIButtonTypeSystem];
    [self.play_button setTitle:@"Abrir Bakugan" forState:UIControlStateNormal];
    [self.play_button addTarget:self action:@selector(start_game) forControlEvents:UIControlEventTouchUpInside];
    self.play_button.enabled = NO;
    [controls addArrangedSubview:self.play_button];
#endif

    self.surface = [MetalSurface new];
    self.surface.backgroundColor = UIColor.blackColor;
    self.surface.translatesAutoresizingMaskIntoConstraints = NO;
    self.surface.accessibilityLabel = @"Salida de prueba Metal";
    [self.view addSubview:controls];
    [self.view addSubview:self.surface];

    UILayoutGuide* safe = self.view.safeAreaLayoutGuide;
    NSArray<NSLayoutConstraint*>* preview = @[
        [controls.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:16],
        [controls.centerYAnchor constraintEqualToAnchor:safe.centerYAnchor],
        [controls.topAnchor constraintGreaterThanOrEqualToAnchor:safe.topAnchor constant:8],
        [controls.widthAnchor constraintEqualToAnchor:safe.widthAnchor multiplier:0.36],
        [self.surface.leadingAnchor constraintEqualToAnchor:controls.trailingAnchor constant:12],
        [self.surface.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-16],
        [self.surface.centerYAnchor constraintEqualToAnchor:safe.centerYAnchor],
        [self.surface.heightAnchor constraintEqualToAnchor:self.surface.widthAnchor multiplier:9.0/16.0],
    ];
    [NSLayoutConstraint activateConstraints:preview];
#ifdef BAKUGAN_HAS_GUEST
    self.preview_layout = preview;
    self.game_layout = @[
        [self.surface.centerXAnchor constraintEqualToAnchor:safe.centerXAnchor],
        [self.surface.centerYAnchor constraintEqualToAnchor:safe.centerYAnchor],
        [self.surface.widthAnchor constraintLessThanOrEqualToAnchor:safe.widthAnchor],
        [self.surface.heightAnchor constraintEqualToAnchor:self.surface.widthAnchor multiplier:9.0/16.0],
        [self.surface.heightAnchor constraintLessThanOrEqualToAnchor:safe.heightAnchor],
    ];
#endif
    self.metal_status.text = @"Prueba de RSX disponible.";
    [self refresh_game_data:nil];
    // Files can finish copying while the launcher is in the background.
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(refresh_game_data:)
        name:UIApplicationDidBecomeActiveNotification object:nil];
}

- (void)refresh_game_data:(NSNotification*)notification
{
#ifdef BAKUGAN_HAS_GUEST
    if (self.guest_started)
        return;
#endif
    self.game_elf = nil;
#ifdef BAKUGAN_HAS_GUEST
    self.play_button.enabled = NO;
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
        self.data_status.text = @"No se pudo abrir la carpeta game de Bakugan Metal.";
        return;
    }
    NSURL* title = [game URLByAppendingPathComponent:@"PS3_GAME" isDirectory:YES];
    NSURL* usrdir = [title URLByAppendingPathComponent:@"USRDIR" isDirectory:YES];
    NSURL* elf = [usrdir URLByAppendingPathComponent:@"EBOOT.elf" isDirectory:NO];
    NSNumber* is_file = nil;
    NSError* file_error = nil;
    if (![elf getResourceValue:&is_file forKey:NSURLIsRegularFileKey error:&file_error] ||
        !is_file.boolValue || ![files isReadableFileAtPath:elf.path]) {
        fprintf(stderr, "[data] ELF unavailable: PS3_GAME=%d USRDIR=%d regular=%d error=%s\n",
                [files fileExistsAtPath:title.path], [files fileExistsAtPath:usrdir.path],
                is_file.boolValue, file_error.description.UTF8String ?: "none");
        self.data_status.text = @"Copia PS3_GAME a Archivos → Bakugan Metal → game.";
        return;
    }
    NSNumber* elf_size = nil;
    [elf getResourceValue:&elf_size forKey:NSURLFileSizeKey error:NULL];
    fprintf(stderr, "[data] ELF readable, size=%s bytes\n", elf_size.stringValue.UTF8String ?: "unknown");
    self.game_elf = elf;
#ifdef BAKUGAN_HAS_GUEST
    self.data_status.text = @"Datos del juego detectados.";
    self.play_button.enabled = YES;
#else
    self.data_status.text = @"Datos detectados. Puedes ejecutar la prueba Metal.";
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
    const char* error = bakugan_metal_probe((__bridge void*)self.surface.layer);
    self.metal_status.text = error ? [NSString stringWithUTF8String:error] :
        @"Píxel RSX verificado. Presentación Metal enviada.";
    fprintf(stderr, "[launcher] Metal probe: %s\n", self.metal_status.text.UTF8String);
}

#ifdef BAKUGAN_HAS_GUEST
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

- (void)touch_pressed:(UIButton*)button
{
    bakugan_ios_touch_button((uint16_t)button.tag, 1);
}

- (void)touch_released:(UIButton*)button
{
    bakugan_ios_touch_button((uint16_t)button.tag, 0);
}

- (UIButton*)touch_button:(NSString*)title mask:(uint16_t)mask
{
    UIButton* button = [UIButton buttonWithType:UIButtonTypeSystem];
    UIButtonConfiguration* config = [UIButtonConfiguration filledButtonConfiguration];
    config.title = title;
    config.baseBackgroundColor = [UIColor colorWithWhite:0.14 alpha:0.85];
    config.baseForegroundColor = UIColor.whiteColor;
    button.configuration = config;
    button.tag = mask;
    [button.widthAnchor constraintGreaterThanOrEqualToConstant:44].active = YES;
    [button.heightAnchor constraintGreaterThanOrEqualToConstant:44].active = YES;
    [button addTarget:self action:@selector(touch_pressed:) forControlEvents:UIControlEventTouchDown];
    [button addTarget:self action:@selector(touch_released:)
       forControlEvents:UIControlEventTouchUpInside | UIControlEventTouchUpOutside |
                        UIControlEventTouchCancel | UIControlEventTouchDragExit];
    return button;
}

- (void)show_touch_controls
{
    UIStackView* bar = [[UIStackView alloc] initWithArrangedSubviews:@[
        [self touch_button:@"←" mask:CELL_PAD_CTRL_LEFT],
        [self touch_button:@"↑" mask:CELL_PAD_CTRL_UP],
        [self touch_button:@"↓" mask:CELL_PAD_CTRL_DOWN],
        [self touch_button:@"→" mask:CELL_PAD_CTRL_RIGHT],
        [self touch_button:@"Volver" mask:CELL_PAD_CTRL_CIRCLE],
        [self touch_button:@"Start" mask:CELL_PAD_CTRL_START],
        [self touch_button:@"Confirmar ×" mask:CELL_PAD_CTRL_CROSS],
    ]];
    bar.spacing = 4;
    bar.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:bar];
    UILayoutGuide* safe = self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [bar.centerXAnchor constraintEqualToAnchor:safe.centerXAnchor],
        [bar.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor constant:-4],
        [bar.leadingAnchor constraintGreaterThanOrEqualToAnchor:safe.leadingAnchor],
        [bar.trailingAnchor constraintLessThanOrEqualToAnchor:safe.trailingAnchor],
    ]];
    self.touch_controls = bar;
}

- (void)start_game
{
    NSURL* elf = self.game_elf;
    if (!matches_pal_elf(elf)) {
        fprintf(stderr, "[launcher] ELF validation failed for BLES00758\n");
        self.data_status.text = @"El ELF descifrado no coincide con BLES00758.";
        return;
    }
    NSURL* support = [NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory
                                                           inDomains:NSUserDomainMask].firstObject;
    NSURL* data = [support URLByAppendingPathComponent:@"Bakugan" isDirectory:YES];
    self.guest_started = YES;
    fprintf(stderr, "[launcher] Boot requested for BLES00758\n");
    self.play_button.enabled = NO;
    bakugan_metal_close_probe();
    self.metal_button.enabled = NO;
    self.controls.hidden = YES;
    [self show_touch_controls];
    [NSLayoutConstraint deactivateConstraints:self.preview_layout];
    [NSLayoutConstraint activateConstraints:self.game_layout];
    NSLayoutConstraint* preferred_width = [self.surface.widthAnchor
        constraintEqualToAnchor:self.view.safeAreaLayoutGuide.widthAnchor];
    preferred_width.priority = UILayoutPriorityDefaultHigh;
    preferred_width.active = YES;
    [self.view layoutIfNeeded];
    CAMetalLayer* layer = (CAMetalLayer*)self.surface.layer;
    AVPlayerLayer* movie_layer = [AVPlayerLayer layer];
    movie_layer.frame = self.surface.bounds;
    movie_layer.videoGravity = AVLayerVideoGravityResizeAspect;
    movie_layer.hidden = YES;
    [layer addSublayer:movie_layer];
    self.surface.movie_layer = movie_layer;
    bakugan_ios_set_movie_layer((__bridge void*)movie_layer);
    bakugan_ios_set_save_picker(self);

    NSURL* capture = [diagnostic_log_url.URLByDeletingLastPathComponent
        URLByAppendingPathComponent:@"RSX-Startup" isDirectory:YES];
    if (capture && [NSFileManager.defaultManager createDirectoryAtURL:capture
                               withIntermediateDirectories:YES attributes:nil error:nil]) {
        setenv("RSX_ENGINE_PASS_DUMP", capture.fileSystemRepresentation, 1);
        setenv("RSX_ENGINE_PASS_DUMP_MINDRAWS", "18", 1);
        setenv("RSX_ENGINE_PASS_DUMP_MAX", "6", 1);
        setenv("RSX_ENGINE_PASS_DUMP_DRAWS", "1", 1);
    }

    NSThread* worker = [[NSThread alloc] initWithBlock:^{
        @autoreleasepool {
            int status = bakugan_ios_start_guest((__bridge void*)layer, elf.fileSystemRepresentation,
                                                data.fileSystemRepresentation);
            fprintf(stderr, "[launcher] Guest returned %d\n", status);
            dispatch_async(dispatch_get_main_queue(), ^{
                bakugan_ios_set_save_picker(nil);
                bakugan_ios_set_movie_layer(NULL);
                bakugan_ios_touch_reset();
                [self.touch_controls removeFromSuperview];
                self.touch_controls = nil;
                [movie_layer removeFromSuperlayer];
                preferred_width.active = NO;
                [NSLayoutConstraint deactivateConstraints:self.game_layout];
                [NSLayoutConstraint activateConstraints:self.preview_layout];
                self.controls.hidden = NO;
                self.metal_status.text = [NSString stringWithFormat:
                    @"La sesión terminó (%d). Reinicia la app antes de volver a abrir el juego.", status];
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
    self.window.rootViewController = [LauncherController new];
    [self.window makeKeyAndVisible];
    return YES;
}

#ifdef BAKUGAN_HAS_GUEST
- (void)applicationWillResignActive:(UIApplication*)application
{
    bakugan_ios_touch_reset();
    bakugan_ios_set_foreground(0);
}

- (void)applicationDidBecomeActive:(UIApplication*)application
{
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
