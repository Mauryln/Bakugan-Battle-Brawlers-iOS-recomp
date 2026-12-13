#import "controller_monitor.h"
#import <GameController/GameController.h>
#include <math.h>
#include <os/lock.h>

#define GC_MAX_PORTS 4

static os_unfair_lock s_gc_lock = OS_UNFAIR_LOCK_INIT;
static GCController* s_gc_ports[GC_MAX_PORTS];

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

static uint8_t axis_to_u8(float v, BOOL invert)
{
    if (invert)
        v = -v;
    long val = lroundf(128.0f + v * 127.0f);
    if (val < 0) val = 0;
    if (val > 255) val = 255;
    return (uint8_t)val;
}

static uint8_t trig_to_u8(float v)
{
    long val = lroundf(v * 255.0f);
    if (val < 0) val = 0;
    if (val > 255) val = 255;
    return (uint8_t)val;
}

int bakugan_ios_gc_poll(uint32_t port_no, uint16_t* buttons,
                        uint8_t* lx, uint8_t* ly, uint8_t* rx, uint8_t* ry,
                        uint8_t* l2, uint8_t* r2)
{
    if (port_no >= GC_MAX_PORTS)
        return 0;
    GCController* ctrl = nil;
    os_unfair_lock_lock(&s_gc_lock);
    ctrl = s_gc_ports[port_no];
    os_unfair_lock_unlock(&s_gc_lock);

    GCExtendedGamepad* gp = ctrl ? ctrl.extendedGamepad : nil;
    if (!gp)
        return 0;

    uint16_t b = 0;
    if (gp.buttonOptions.pressed)       b |= 0x0001u; /* SELECT */
    if (gp.leftThumbstickButton.pressed)  b |= 0x0002u; /* L3 */
    if (gp.rightThumbstickButton.pressed) b |= 0x0004u; /* R3 */
    if (gp.buttonMenu.pressed)          b |= 0x0008u; /* START */
    if (gp.dpad.up.pressed)             b |= 0x0010u; /* UP */
    if (gp.dpad.right.pressed)          b |= 0x0020u; /* RIGHT */
    if (gp.dpad.down.pressed)           b |= 0x0040u; /* DOWN */
    if (gp.dpad.left.pressed)           b |= 0x0080u; /* LEFT */
    if (gp.leftTrigger.value > 0.1f)    b |= 0x0100u; /* L2 */
    if (gp.rightTrigger.value > 0.1f)   b |= 0x0200u; /* R2 */
    if (gp.leftShoulder.pressed)        b |= 0x0400u; /* L1 */
    if (gp.rightShoulder.pressed)       b |= 0x0800u; /* R1 */
    if (gp.buttonY.pressed)             b |= 0x1000u; /* TRIANGLE */
    if (gp.buttonB.pressed)             b |= 0x2000u; /* CIRCLE */
    if (gp.buttonA.pressed)             b |= 0x4000u; /* CROSS */
    if (gp.buttonX.pressed)             b |= 0x8000u; /* SQUARE */

    if (buttons) *buttons = b;
    if (lx) *lx = axis_to_u8(gp.leftThumbstick.xAxis.value, NO);
    if (ly) *ly = axis_to_u8(gp.leftThumbstick.yAxis.value, YES);
    if (rx) *rx = axis_to_u8(gp.rightThumbstick.xAxis.value, NO);
    if (ry) *ry = axis_to_u8(gp.rightThumbstick.yAxis.value, YES);
    if (l2) *l2 = trig_to_u8(gp.leftTrigger.value);
    if (r2) *r2 = trig_to_u8(gp.rightTrigger.value);
    return 1;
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

    os_unfair_lock_lock(&s_gc_lock);
    for (uint32_t i = 0; i < GC_MAX_PORTS; i++)
        s_gc_ports[i] = nil;
    for (GCController* c in list) {
        if (c.extendedGamepad == nil)
            continue;
        if (!primary)
            primary = c;
        if (count < GC_MAX_PORTS)
            s_gc_ports[count] = c;
        count++;
    }
    os_unfair_lock_unlock(&s_gc_lock);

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
        fprintf(stderr, "[pad] controllers=%ld primary='%s' prompt_style=%s (assigned J1=port0)\n",
                (long)count, name.UTF8String ?: "", sname);
        if (self.onChanged)
            self.onChanged(count, name, style);
    }
}

@end