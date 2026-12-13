#import "controller_monitor.h"
#import <CoreHaptics/CoreHaptics.h>
#import <GameController/GameController.h>
#include <math.h>
#include <os/lock.h>

#define GC_MAX_PORTS 4

static os_unfair_lock s_gc_lock = OS_UNFAIR_LOCK_INIT;
static GCController* s_gc_ports[GC_MAX_PORTS];
static float s_gc_lp_g[GC_MAX_PORTS][3];
static int s_gc_lp_init[GC_MAX_PORTS];
static int s_gc_motion_logged[GC_MAX_PORTS];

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
    if (classify_controller(ctrl) == 2) {
        /* Nintendo labels face buttons by Switch layout (A=East, B=South, X=North, Y=West). */
        if (gp.buttonX.pressed)         b |= 0x1000u; /* TRIANGLE (North) */
        if (gp.buttonA.pressed)         b |= 0x2000u; /* CIRCLE (East) */
        if (gp.buttonB.pressed)         b |= 0x4000u; /* CROSS (South) */
        if (gp.buttonY.pressed)         b |= 0x8000u; /* SQUARE (West) */
    } else {
        if (gp.buttonY.pressed)         b |= 0x1000u; /* TRIANGLE */
        if (gp.buttonB.pressed)         b |= 0x2000u; /* CIRCLE */
        if (gp.buttonA.pressed)         b |= 0x4000u; /* CROSS */
        if (gp.buttonX.pressed)         b |= 0x8000u; /* SQUARE */
    }

    if (buttons) *buttons = b;
    if (lx) *lx = axis_to_u8(gp.leftThumbstick.xAxis.value, NO);
    if (ly) *ly = axis_to_u8(gp.leftThumbstick.yAxis.value, YES);
    if (rx) *rx = axis_to_u8(gp.rightThumbstick.xAxis.value, NO);
    if (ry) *ry = axis_to_u8(gp.rightThumbstick.yAxis.value, YES);
    if (l2) *l2 = trig_to_u8(gp.leftTrigger.value);
    if (r2) *r2 = trig_to_u8(gp.rightTrigger.value);
    return 1;
}

int bakugan_ios_gc_poll_motion(uint32_t port_no, float g[3], float u[3], float rot[3])
{
    if (port_no >= GC_MAX_PORTS)
        return 0;
    GCController* ctrl = nil;
    os_unfair_lock_lock(&s_gc_lock);
    ctrl = s_gc_ports[port_no];
    os_unfair_lock_unlock(&s_gc_lock);

    GCMotion* m = ctrl ? ctrl.motion : nil;
    if (!m)
        return 0;
    if (m.sensorsRequireManualActivation && !m.sensorsActive)
        m.sensorsActive = YES;

    float gx = 0.0f, gy = 0.0f, gz = -1.0f;
    float ux = 0.0f, uy = 0.0f, uz = 0.0f;
    int valid = 0;
    if (m.hasGravityAndUserAcceleration) {
        const GCAcceleration grav = m.gravity;
        const GCAcceleration usr = m.userAcceleration;
        gx = (float)grav.x; gy = (float)grav.y; gz = (float)grav.z;
        ux = (float)usr.x;  uy = (float)usr.y;  uz = (float)usr.z;
        valid = (gx * gx + gy * gy + gz * gz) > 0.01f;
    } else {
        const GCAcceleration acc = m.acceleration;
        const float ax = (float)acc.x, ay = (float)acc.y, az = (float)acc.z;
        if ((ax * ax + ay * ay + az * az) > 0.0025f) {
            if (!s_gc_lp_init[port_no]) {
                s_gc_lp_g[port_no][0] = ax;
                s_gc_lp_g[port_no][1] = ay;
                s_gc_lp_g[port_no][2] = az;
                s_gc_lp_init[port_no] = 1;
            } else {
                s_gc_lp_g[port_no][0] = 0.9f * s_gc_lp_g[port_no][0] + 0.1f * ax;
                s_gc_lp_g[port_no][1] = 0.9f * s_gc_lp_g[port_no][1] + 0.1f * ay;
                s_gc_lp_g[port_no][2] = 0.9f * s_gc_lp_g[port_no][2] + 0.1f * az;
            }
            gx = s_gc_lp_g[port_no][0];
            gy = s_gc_lp_g[port_no][1];
            gz = s_gc_lp_g[port_no][2];
            ux = ax - gx; uy = ay - gy; uz = az - gz;
            valid = 1;
        }
    }
    if (!valid)
        return 0;

    float rx = 0.0f, ry = 0.0f, rz = 0.0f;
    if (m.hasRotationRate) {
        const GCRotationRate rr = m.rotationRate;
        rx = (float)rr.x; ry = (float)rr.y; rz = (float)rr.z;
    }
    if (g)   { g[0] = gx; g[1] = gy; g[2] = gz; }
    if (u)   { u[0] = ux; u[1] = uy; u[2] = uz; }
    if (rot) { rot[0] = rx; rot[1] = ry; rot[2] = rz; }

    if (!s_gc_motion_logged[port_no]) {
        s_gc_motion_logged[port_no] = 1;
        fprintf(stderr, "[pad] GCMotion active port=%u hasGravUser=%d hasRot=%d g=(%.2f,%.2f,%.2f)\n",
                port_no, m.hasGravityAndUserAcceleration ? 1 : 0, m.hasRotationRate ? 1 : 0,
                (double)gx, (double)gy, (double)gz);
    }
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

static GCController* s_rumble_ctrl[4];
static CHHapticEngine* s_rumble_engine[4];
static id<CHHapticPatternPlayer> s_rumble_player[4];
static uint16_t s_rumble_lo[4];
static uint16_t s_rumble_hi[4];
static uint8_t s_rumble_active[4];
static uint8_t s_rumble_restart[4];
static os_unfair_lock s_rumble_lock = OS_UNFAIR_LOCK_INIT;

static void gc_rumble_clear_slot(uint32_t i) {
    if (s_rumble_player[i]) {
        [s_rumble_player[i] stopAtTime:CHHapticTimeImmediate error:nil];
        s_rumble_player[i] = nil;
    }
    if (s_rumble_engine[i]) {
        [s_rumble_engine[i] stopWithCompletionHandler:nil];
        s_rumble_engine[i] = nil;
    }
    s_rumble_ctrl[i] = nil;
    s_rumble_lo[i] = 0;
    s_rumble_hi[i] = 0;
    s_rumble_active[i] = 0;
    s_rumble_restart[i] = 0;
}

void bakugan_ios_gc_stop_all_rumble(void) {
    os_unfair_lock_lock(&s_rumble_lock);
    for (uint32_t i = 0; i < 4; i++) {
        gc_rumble_clear_slot(i);
    }
    os_unfair_lock_unlock(&s_rumble_lock);
}

int bakugan_ios_gc_set_rumble(uint32_t port_no, uint16_t lo, uint16_t hi, void* userdata) {
    (void)userdata;
    if (port_no >= 4) return 0;

    os_unfair_lock_lock(&s_gc_lock);
    GCController* ctrl = s_gc_ports[port_no];
    os_unfair_lock_unlock(&s_gc_lock);

    if (!ctrl) {
        os_unfair_lock_lock(&s_rumble_lock);
        if (s_rumble_ctrl[port_no] || s_rumble_engine[port_no]) {
            gc_rumble_clear_slot(port_no);
        }
        os_unfair_lock_unlock(&s_rumble_lock);
        return 0;
    }
    if (!ctrl.haptics) {
        os_unfair_lock_lock(&s_rumble_lock);
        if (s_rumble_ctrl[port_no] || s_rumble_engine[port_no]) {
            gc_rumble_clear_slot(port_no);
        }
        os_unfair_lock_unlock(&s_rumble_lock);
        return 1;
    }

    os_unfair_lock_lock(&s_rumble_lock);
    if (s_rumble_ctrl[port_no] == ctrl &&
        s_rumble_lo[port_no] == lo &&
        s_rumble_hi[port_no] == hi &&
        !s_rumble_restart[port_no]) {
        os_unfair_lock_unlock(&s_rumble_lock);
        return 1;
    }
    @autoreleasepool {
        if (s_rumble_ctrl[port_no] != ctrl) {
            gc_rumble_clear_slot(port_no);
            s_rumble_ctrl[port_no] = ctrl;
        }
        const float lo_f = (float)lo / 65535.0f;
        const float hi_f = (float)hi / 65535.0f;
        const float intensity = (lo_f > hi_f) ? lo_f : hi_f;
        if (intensity <= 0.001f) {
            if (s_rumble_player[port_no] && s_rumble_active[port_no]) {
                [s_rumble_player[port_no] stopAtTime:CHHapticTimeImmediate error:nil];
            }
            s_rumble_active[port_no] = 0;
            s_rumble_lo[port_no] = 0;
            s_rumble_hi[port_no] = 0;
            os_unfair_lock_unlock(&s_rumble_lock);
            return 1;
        }
        if (!s_rumble_engine[port_no]) {
            CHHapticEngine* eng = [ctrl.haptics createEngineWithLocality:GCHapticsLocalityDefault];
            if (!eng) {
                os_unfair_lock_unlock(&s_rumble_lock);
                return 1;
            }
            eng.playsHapticsOnly = YES;
            eng.resetHandler = ^{
                os_unfair_lock_lock(&s_rumble_lock);
                s_rumble_restart[port_no] = 1;
                os_unfair_lock_unlock(&s_rumble_lock);
            };
            eng.stoppedHandler = ^(CHHapticEngineStoppedReason reason) {
                (void)reason;
                os_unfair_lock_lock(&s_rumble_lock);
                s_rumble_restart[port_no] = 1;
                os_unfair_lock_unlock(&s_rumble_lock);
            };
            s_rumble_engine[port_no] = eng;
            s_rumble_restart[port_no] = 1;
        }
        if (s_rumble_restart[port_no]) {
            NSError* err = nil;
            if (![s_rumble_engine[port_no] startAndReturnError:&err]) {
                os_unfair_lock_unlock(&s_rumble_lock);
                return 1;
            }
            s_rumble_restart[port_no] = 0;
            s_rumble_active[port_no] = 0;
        }
        if (!s_rumble_player[port_no]) {
            CHHapticEventParameter* p_int = [[CHHapticEventParameter alloc]
                initWithParameterID:CHHapticEventParameterIDHapticIntensity value:1.0f];
            CHHapticEventParameter* p_shp = [[CHHapticEventParameter alloc]
                initWithParameterID:CHHapticEventParameterIDHapticSharpness value:0.4f];
            CHHapticEvent* ev = [[CHHapticEvent alloc]
                initWithEventType:CHHapticEventTypeHapticContinuous
                       parameters:@[p_int, p_shp]
                     relativeTime:0
                         duration:GCHapticDurationInfinite];
            CHHapticPattern* pat = [[CHHapticPattern alloc]
                initWithEvents:@[ev] parameters:@[] error:nil];
            s_rumble_player[port_no] = pat
                ? [s_rumble_engine[port_no] createPlayerWithPattern:pat error:nil]
                : nil;
        }
        if (s_rumble_player[port_no]) {
            if (!s_rumble_active[port_no]) {
                if ([s_rumble_player[port_no] startAtTime:CHHapticTimeImmediate error:nil]) {
                    s_rumble_active[port_no] = 1;
                }
            }
            const float sharp = (hi_f > lo_f) ? 0.85f : 0.25f;
            CHHapticDynamicParameter* dp_int = [[CHHapticDynamicParameter alloc]
                initWithParameterID:CHHapticDynamicParameterIDHapticIntensityControl
                              value:intensity relativeTime:0];
            CHHapticDynamicParameter* dp_shp = [[CHHapticDynamicParameter alloc]
                initWithParameterID:CHHapticDynamicParameterIDHapticSharpnessControl
                              value:sharp relativeTime:0];
            [s_rumble_player[port_no] sendParameters:@[dp_int, dp_shp]
                                              atTime:CHHapticTimeImmediate error:nil];
            s_rumble_lo[port_no] = lo;
            s_rumble_hi[port_no] = hi;
        }
    }
    os_unfair_lock_unlock(&s_rumble_lock);
    return 1;
}

- (void)refresh
{
    NSArray<GCController*>* list = GCController.controllers;
    NSInteger count = 0;
    GCController* primary = nil;

    bakugan_ios_gc_stop_all_rumble();
    os_unfair_lock_lock(&s_gc_lock);
    for (uint32_t i = 0; i < GC_MAX_PORTS; i++) {
        s_gc_ports[i] = nil;
        s_gc_lp_init[i] = 0;
        s_gc_motion_logged[i] = 0;
    }
    for (GCController* c in list) {
        if (c.extendedGamepad == nil)
            continue;
        if (!primary)
            primary = c;
        if (count < GC_MAX_PORTS) {
            s_gc_ports[count] = c;
            if (c.motion && c.motion.sensorsRequireManualActivation)
                c.motion.sensorsActive = YES;
        }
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
        fprintf(stderr, "[pad] controllers=%ld primary='%s' prompt_style=%s motion=%d (assigned J1=port0)\n",
                (long)count, name.UTF8String ?: "", sname, (primary && primary.motion) ? 1 : 0);
        if (self.onChanged)
            self.onChanged(count, name, style);
    }
}

@end