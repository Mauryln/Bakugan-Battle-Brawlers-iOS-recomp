#import "sixaxis_motion.h"
#import <CoreMotion/CoreMotion.h>

#include <math.h>
#include <stdatomic.h>

#include "guest_port.h"

static void to_screen_space(float x, float y, float z, int landscape_left, float out[3])
{
    const float s = landscape_left ? 1.0f : -1.0f;
    out[0] = s * y;
    out[1] = s * -x;
    out[2] = z;
}

static float dot3(const float a[3], const float b[3])
{
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

static int normalize3(float v[3])
{
    const float len = sqrtf(dot3(v, v));
    if (len < 1e-4f || !isfinite(len))
        return 0;
    const float inv = 1.0f / len;
    v[0] *= inv;
    v[1] *= inv;
    v[2] *= inv;
    return 1;
}

static void cross3(const float a[3], const float b[3], float out[3])
{
    out[0] = a[1] * b[2] - a[2] * b[1];
    out[1] = a[2] * b[0] - a[0] * b[2];
    out[2] = a[0] * b[1] - a[1] * b[0];
}

static uint16_t clamp_sensor(float value)
{
    if (!isfinite(value))
        return 512;
    const long r = lroundf(value);
    if (r < 0)
        return 0;
    if (r > 1023)
        return 1023;
    return (uint16_t)r;
}

void bakugan_sixaxis_calibrate(BakuganSixaxisCalibration* cal,
                               float gx, float gy, float gz,
                               int landscape_left)
{
    if (!cal)
        return;
    float g[3];
    to_screen_space(gx, gy, gz, landscape_left, g);
    if (!normalize3(g)) {
        g[0] = 0.0f;
        g[1] = 0.0f;
        g[2] = -1.0f;
    }

    // Project screen-right (1,0,0) onto the plane orthogonal to resting gravity
    // so steering stays relative to the user's comfortable holding angle.
    float right[3] = {1.0f - g[0] * g[0], -g[1] * g[0], -g[2] * g[0]};
    if (!normalize3(right)) {
        right[0] = 0.0f;
        right[1] = 1.0f;
        right[2] = 0.0f;
        const float d = dot3(right, g);
        right[0] -= d * g[0];
        right[1] -= d * g[1];
        right[2] -= d * g[2];
        normalize3(right);
    }

    float away[3];
    cross3(right, g, away);
    normalize3(away);

    for (int i = 0; i < 3; ++i) {
        cal->ref_g[i] = g[i];
        cal->right_axis[i] = right[i];
        cal->away_axis[i] = away[i];
    }
    cal->valid = 1;
}

BakuganSixaxisSample bakugan_sixaxis_compute(const BakuganSixaxisCalibration* cal,
                                             float gx, float gy, float gz,
                                             float ux, float uy, float uz,
                                             float rx, float ry, float rz,
                                             float sensitivity,
                                             int invert_x,
                                             int landscape_left)
{
    BakuganSixaxisSample out = {512, 399, 512, 512};
    if (!cal || !cal->valid)
        return out;

    float g[3], u[3], rot[3];
    to_screen_space(gx, gy, gz, landscape_left, g);
    to_screen_space(ux, uy, uz, landscape_left, u);
    to_screen_space(rx, ry, rz, landscape_left, rot);

    float tilt_x = dot3(g, cal->right_axis);
    float tilt_z = dot3(g, cal->away_axis);
    const float dz = 0.03f;
    tilt_x = fabsf(tilt_x) <= dz ? 0.0f : tilt_x - copysignf(dz, tilt_x);
    tilt_z = fabsf(tilt_z) <= dz ? 0.0f : tilt_z - copysignf(dz, tilt_z);

    const float user_x = dot3(u, cal->right_axis);
    const float user_up = -dot3(u, cal->ref_g);
    const float user_z = dot3(u, cal->away_axis);
    const float yaw_dps = dot3(rot, cal->ref_g) * (180.0f / (float)M_PI);

    const float sens = sensitivity < 0.5f ? 0.5f : (sensitivity > 2.0f ? 2.0f : sensitivity);
    const float inv_x = invert_x ? -1.0f : 1.0f;

    out.sx = clamp_sensor(512.0f + (tilt_x + user_x) * sens * inv_x * 113.0f);
    out.sy = clamp_sensor(399.0f + user_up * sens * 180.0f);
    out.sz = clamp_sensor(512.0f - (tilt_z + user_z) * sens * 113.0f);
    out.sg = clamp_sensor(512.0f + yaw_dps * (123.0f / 90.0f) * sens * inv_x);
    return out;
}

@interface BakuganSixaxisMotion () {
    CMMotionManager* _manager;
    NSOperationQueue* _queue;
    BakuganSixaxisCalibration _cal;
    BOOL _needsCalibrate;
    BOOL _hasMotion;
}
@end

@implementation BakuganSixaxisMotion

- (instancetype)init
{
    if ((self = [super init])) {
        _enabled = YES;
        _sensitivity = 1.0f;
        _invertX = NO;
        _landscapeLeft = YES;
        _needsCalibrate = YES;
        _manager = [CMMotionManager new];
        _queue = [NSOperationQueue new];
        _queue.name = @"BakuganSixaxisMotion";
        _queue.maxConcurrentOperationCount = 1;
    }
    return self;
}

- (void)dealloc
{
    [self stop];
}

- (void)setEnabled:(BOOL)enabled
{
    @synchronized (self) {
        _enabled = enabled;
        if (enabled)
            _needsCalibrate = YES;
        else
            bakugan_ios_touch_set_sensors(0, 512, 399, 512, 512);
    }
}

- (void)recalibrate
{
    @synchronized (self) {
        _needsCalibrate = YES;
    }
}

- (void)start
{
    if (!_manager.isDeviceMotionAvailable)
        return;
    _manager.deviceMotionUpdateInterval = 1.0 / 60.0;
    @synchronized (self) {
        _needsCalibrate = YES;
    }
    __weak typeof(self) weakSelf = self;
    [_manager startDeviceMotionUpdatesUsingReferenceFrame:CMAttitudeReferenceFrameXArbitraryZVertical
                                                  toQueue:_queue
                                              withHandler:^(CMDeviceMotion* motion, NSError* error) {
        (void)error;
        if (!motion)
            return;
        typeof(self) strongSelf = weakSelf;
        if (!strongSelf)
            return;
        [strongSelf handleMotion:motion];
    }];
}

- (void)stop
{
    if (_manager.isDeviceMotionActive)
        [_manager stopDeviceMotionUpdates];
    bakugan_ios_touch_set_sensors(0, 512, 399, 512, 512);
}

- (void)handleMotion:(CMDeviceMotion*)motion
{
    const CMAcceleration g = motion.gravity;
    const CMAcceleration u = motion.userAcceleration;
    const CMRotationRate r = motion.rotationRate;

    BakuganSixaxisSample sample;
    BOOL active;
    @synchronized (self) {
        active = _enabled;
        if (!active) {
            bakugan_ios_touch_set_sensors(0, 512, 399, 512, 512);
            return;
        }
        const int ll = _landscapeLeft ? 1 : 0;
        if (_needsCalibrate || !_cal.valid) {
            bakugan_sixaxis_calibrate(&_cal, (float)g.x, (float)g.y, (float)g.z, ll);
            _needsCalibrate = NO;
        }
        sample = bakugan_sixaxis_compute(&_cal,
                                         (float)g.x, (float)g.y, (float)g.z,
                                         (float)u.x, (float)u.y, (float)u.z,
                                         (float)r.x, (float)r.y, (float)r.z,
                                         _sensitivity, _invertX ? 1 : 0, ll);
    }
    bakugan_ios_touch_set_sensors(1, sample.sx, sample.sy, sample.sz, sample.sg);
}

@end
