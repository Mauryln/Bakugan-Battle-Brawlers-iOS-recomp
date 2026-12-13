#ifndef BAKUGAN_IOS_SIXAXIS_MOTION_H
#define BAKUGAN_IOS_SIXAXIS_MOTION_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int valid;
    float ref_g[3];
    float right_axis[3];
    float away_axis[3];
} BakuganSixaxisCalibration;

typedef struct {
    uint16_t sx;
    uint16_t sy;
    uint16_t sz;
    uint16_t sg;
} BakuganSixaxisSample;

void bakugan_sixaxis_calibrate(BakuganSixaxisCalibration* cal,
                               float gx, float gy, float gz,
                               int landscape_left);

void bakugan_sixaxis_calibrate_vec(BakuganSixaxisCalibration* cal,
                                   float gx, float gy, float gz);

BakuganSixaxisSample bakugan_sixaxis_compute(const BakuganSixaxisCalibration* cal,
                                             float gx, float gy, float gz,
                                             float ux, float uy, float uz,
                                             float rx, float ry, float rz,
                                             float sensitivity,
                                             int invert_x,
                                             int landscape_left);

BakuganSixaxisSample bakugan_sixaxis_compute_vec(const BakuganSixaxisCalibration* cal,
                                                 float gx, float gy, float gz,
                                                 float ux, float uy, float uz,
                                                 float rx, float ry, float rz,
                                                 float sensitivity,
                                                 int invert_x,
                                                 int forward_assist);

#ifdef __cplusplus
}
#endif

#ifdef __OBJC__
#import <Foundation/Foundation.h>

@interface BakuganSixaxisMotion : NSObject
@property(nonatomic) BOOL enabled;
@property(nonatomic) float sensitivity;
@property(nonatomic) BOOL invertX;
@property(nonatomic) BOOL landscapeLeft;

- (void)start;
- (void)stop;
- (void)recalibrate;
@end
#endif

#endif
