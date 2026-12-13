#import "controller_monitor.h"
#import <GameController/GameController.h>

@interface BakuganControllerMonitor ()
@property(nonatomic, readwrite) NSInteger connectedCount;
@property(nonatomic, readwrite, copy) NSString* primaryName;
@property(nonatomic, readwrite) int detectedStyle;
@end

@implementation BakuganControllerMonitor {
    BOOL _started;
}

static int classify_controller(GCController* c)
{
    if (!c)
        return 0;
    if ([c.extendedGamepad isKindOfClass:GCDualSenseGamepad.class] ||
        [c.extendedGamepad isKindOfClass:GCDualShockGamepad.class])
        return 0;

    NSString* cat = (c.productCategory ?: @"").lowercaseString;
    NSString* vendor = (c.vendorName ?: @"").lowercaseString;
    if ([cat containsString:@"switch"] || [cat containsString:@"joy-con"] ||
        [vendor containsString:@"nintendo"])
        return 2;
    if ([cat containsString:@"xbox"] || [vendor containsString:@"xbox"] ||
        [vendor containsString:@"microsoft"])
        return 1;
    if ([cat containsString:@"dualshock"] || [cat containsString:@"dualsense"] ||
        [cat containsString:@"playstation"] || [vendor containsString:@"sony"])
        return 0;
    return 0;
}

- (void)dealloc
{
    [NSNotificationCenter.defaultCenter removeObserver:self];
}

- (void)start
{
    if (_started)
        return;
    _started = YES;
    NSNotificationCenter* nc = NSNotificationCenter.defaultCenter;
    [nc addObserver:self selector:@selector(controllersChanged:)
               name:GCControllerDidConnectNotification object:nil];
    [nc addObserver:self selector:@selector(controllersChanged:)
               name:GCControllerDidDisconnectNotification object:nil];
    [self refresh];
}

- (void)controllersChanged:(NSNotification*)note
{
    (void)note;
    dispatch_async(dispatch_get_main_queue(), ^{
        [self refresh];
    });
}

- (void)refresh
{
    NSArray<GCController*>* list = GCController.controllers;
    NSInteger count = 0;
    GCController* primary = nil;
    for (GCController* c in list) {
        if (c.extendedGamepad != nil) {
            if (!primary)
                primary = c;
            count++;
        }
    }

    const int style = primary ? classify_controller(primary) : 0;
    NSString* name = primary ? (primary.vendorName.length ? primary.vendorName : primary.productCategory) : @"";
    if (!name.length && primary)
        name = @"Mando conectado";

    const BOOL changed = (self.connectedCount != count) ||
                         (self.detectedStyle != style) ||
                         ![(self.primaryName ?: @"") isEqualToString:name];
    self.connectedCount = count;
    self.detectedStyle = style;
    self.primaryName = name;

    if (changed) {
        const char* sname = (style == 1) ? "Xbox" : (style == 2) ? "Nintendo" : "PlayStation";
        fprintf(stderr, "[pad] controllers=%ld primary='%s' prompt_style=%s\n",
                (long)count, name.UTF8String ?: "", sname);
        if (self.onChanged)
            self.onChanged(count, name, style);
    }
}

@end
