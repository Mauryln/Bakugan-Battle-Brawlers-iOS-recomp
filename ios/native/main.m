#import <QuartzCore/CAMetalLayer.h>
#import <UIKit/UIKit.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

#include "metal_probe.h"

@interface MetalSurface : UIView
@end

@implementation MetalSurface
+ (Class)layerClass
{
    return CAMetalLayer.class;
}
@end

@interface LauncherController : UIViewController <UIDocumentPickerDelegate>
@property(nonatomic) UILabel* data_status;
@property(nonatomic) UILabel* metal_status;
@property(nonatomic) MetalSurface* surface;
@property(nonatomic) UIButton* metal_button;
@property(nonatomic) NSURL* game_root;
@property(nonatomic) BOOL has_security_scope;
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

    UIButton* choose = [UIButton buttonWithType:UIButtonTypeSystem];
    [choose setTitle:@"Seleccionar carpeta del juego" forState:UIControlStateNormal];
    [choose addTarget:self action:@selector(select_game) forControlEvents:UIControlEventTouchUpInside];

    self.metal_status = [UILabel new];
    self.metal_status.numberOfLines = 0;
    self.metal_status.font = [UIFont preferredFontForTextStyle:UIFontTextStyleSubheadline];
    self.metal_button = [UIButton buttonWithType:UIButtonTypeSystem];
    [self.metal_button setTitle:@"Probar Metal" forState:UIControlStateNormal];
    [self.metal_button addTarget:self action:@selector(test_metal) forControlEvents:UIControlEventTouchUpInside];

    UIStackView* controls = [[UIStackView alloc] initWithArrangedSubviews:
        @[title, self.data_status, choose, self.metal_status, self.metal_button]];
    controls.axis = UILayoutConstraintAxisVertical;
    controls.alignment = UIStackViewAlignmentLeading;
    controls.spacing = 10;
    controls.translatesAutoresizingMaskIntoConstraints = NO;

    self.surface = [MetalSurface new];
    self.surface.backgroundColor = UIColor.blackColor;
    self.surface.translatesAutoresizingMaskIntoConstraints = NO;
    self.surface.accessibilityLabel = @"Salida de prueba Metal";
    [self.view addSubview:controls];
    [self.view addSubview:self.surface];

    UILayoutGuide* safe = self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [controls.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:16],
        [controls.centerYAnchor constraintEqualToAnchor:safe.centerYAnchor],
        [controls.topAnchor constraintGreaterThanOrEqualToAnchor:safe.topAnchor constant:8],
        [controls.widthAnchor constraintEqualToAnchor:safe.widthAnchor multiplier:0.36],
        [self.surface.leadingAnchor constraintEqualToAnchor:controls.trailingAnchor constant:12],
        [self.surface.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-16],
        [self.surface.centerYAnchor constraintEqualToAnchor:safe.centerYAnchor],
        [self.surface.heightAnchor constraintEqualToAnchor:self.surface.widthAnchor multiplier:9.0/16.0],
    ]];
    self.data_status.text = @"Selecciona la carpeta que contiene PS3_GAME o copia PS3_GAME a Archivos.";
    self.metal_status.text = @"Prueba de RSX disponible.";
}

- (void)viewWillAppear:(BOOL)animated
{
    [super viewWillAppear:animated];
    if (self.game_root == nil) {
        NSURL* documents = [NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory
                                                                inDomains:NSUserDomainMask].firstObject;
        [self set_game_root_if_valid:documents];
    }
}

- (BOOL)set_game_root_if_valid:(NSURL*)root
{
    NSString* path = [root.path stringByAppendingPathComponent:@"PS3_GAME/USRDIR/EBOOT.elf"];
    BOOL directory = NO;
    if (![NSFileManager.defaultManager fileExistsAtPath:path isDirectory:&directory] || directory)
        return NO;
    if (self.has_security_scope)
        [self.game_root stopAccessingSecurityScopedResource];
    self.game_root = root;
    self.has_security_scope = NO;
    self.data_status.text = @"Dump localizado. Esta build pública abre la prueba Metal.";
    return YES;
}

- (void)select_game
{
    UIDocumentPickerViewController* picker =
        [[UIDocumentPickerViewController alloc] initForOpeningContentTypes:@[UTTypeFolder] asCopy:NO];
    picker.delegate = self;
    [self presentViewController:picker animated:YES completion:nil];
}

- (void)documentPicker:(UIDocumentPickerViewController*)picker
didPickDocumentsAtURLs:(NSArray<NSURL*>*)urls
{
    NSURL* url = urls.firstObject;
    if (!url)
        return;
    BOOL scoped = [url startAccessingSecurityScopedResource];
    if ([self set_game_root_if_valid:url]) {
        self.has_security_scope = scoped;
    } else {
        if (scoped)
            [url stopAccessingSecurityScopedResource];
        UIAlertController* alert = [UIAlertController alertControllerWithTitle:@"Falta EBOOT.elf"
            message:@"Abre la carpeta que contiene PS3_GAME/USRDIR/EBOOT.elf."
            preferredStyle:UIAlertControllerStyleAlert];
        [alert addAction:[UIAlertAction actionWithTitle:@"Aceptar" style:UIAlertActionStyleDefault handler:nil]];
        [self presentViewController:alert animated:YES completion:nil];
    }
}

- (void)test_metal
{
    bakugan_metal_close_probe();
    const char* error = bakugan_metal_probe((__bridge void*)self.surface.layer);
    self.metal_status.text = error ? [NSString stringWithUTF8String:error] :
        @"Píxel RSX verificado. Presentación Metal enviada.";
}

- (void)dealloc
{
    if (self.has_security_scope)
        [self.game_root stopAccessingSecurityScopedResource];
}
@end

@interface LauncherDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic) UIWindow* window;
@end

@implementation LauncherDelegate
- (BOOL)application:(UIApplication*)application didFinishLaunchingWithOptions:(NSDictionary*)options
{
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    self.window.rootViewController = [LauncherController new];
    [self.window makeKeyAndVisible];
    return YES;
}
@end

int main(int argc, char* argv[])
{
    @autoreleasepool {
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(LauncherDelegate.class));
    }
}
