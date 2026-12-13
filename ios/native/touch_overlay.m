#import "touch_overlay.h"

#include <math.h>
#include "cellPad.h"
#include "guest_port.h"

static UIColor* neon_stroke(CGFloat alpha)
{
    return [UIColor colorWithRed:0.36 green:0.78 blue:0.98 alpha:alpha];
}

static UIColor* glass_fill(BOOL pressed)
{
    return pressed ? [UIColor colorWithRed:0.14 green:0.34 blue:0.52 alpha:0.72]
                   : [UIColor colorWithRed:0.05 green:0.08 blue:0.13 alpha:0.46];
}

static UIImpactFeedbackGenerator* shared_haptic(void)
{
    static UIImpactFeedbackGenerator* gen;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        gen = [[UIImpactFeedbackGenerator alloc] initWithStyle:UIImpactFeedbackStyleLight];
    });
    return gen;
}

typedef NS_ENUM(NSInteger, BakuganGlyphKind) {
    BakuganGlyphNone = 0,
    BakuganGlyphTriangle,
    BakuganGlyphSquare,
    BakuganGlyphCircle,
    BakuganGlyphCross,
};

@interface BakuganPadButton : UIView
@property(nonatomic) uint16_t mask;
@property(nonatomic, copy) NSString* labelText;
@property(nonatomic) BakuganGlyphKind glyph;
@property(nonatomic) BOOL pillShape;
@property(nonatomic) NSInteger cornerVariant; // 0=normal/circle, 1=top-left shoulder, 2=top-right shoulder
@property(nonatomic) BOOL gearStyle;
@property(nonatomic, copy) void (^tapBlock)(UIView* sender);
@property(nonatomic) BOOL pressed;
@end

@implementation BakuganPadButton {
    CAShapeLayer* _shape;
    CAShapeLayer* _glyphLayer;
    UILabel* _label;
    UIImageView* _iconView;
    UITouch* _activeTouch;
}

- (instancetype)initWithFrame:(CGRect)frame
{
    if ((self = [super initWithFrame:frame])) {
        self.backgroundColor = UIColor.clearColor;
        self.exclusiveTouch = NO;
        _shape = [CAShapeLayer layer];
        _shape.lineWidth = 1.5;
        [self.layer addSublayer:_shape];

        _glyphLayer = [CAShapeLayer layer];
        _glyphLayer.lineWidth = 2.0;
        _glyphLayer.lineCap = kCALineCapRound;
        _glyphLayer.lineJoin = kCALineJoinRound;
        _glyphLayer.fillColor = UIColor.clearColor.CGColor;
        [self.layer addSublayer:_glyphLayer];

        _label = [UILabel new];
        _label.textAlignment = NSTextAlignmentCenter;
        _label.font = [UIFont systemFontOfSize:13 weight:UIFontWeightSemibold];
        _label.textColor = [UIColor colorWithWhite:0.94 alpha:0.95];
        _label.adjustsFontSizeToFitWidth = YES;
        _label.minimumScaleFactor = 0.7;
        [self addSubview:_label];

        _iconView = [UIImageView new];
        _iconView.contentMode = UIViewContentModeScaleAspectFit;
        _iconView.hidden = YES;
        [self addSubview:_iconView];
        [self updateVisualState];
    }
    return self;
}

- (void)setLabelText:(NSString*)labelText
{
    _labelText = [labelText copy];
    _label.text = _labelText;
}

- (void)setGearStyle:(BOOL)gearStyle
{
    _gearStyle = gearStyle;
    if (gearStyle) {
        UIImageSymbolConfiguration* cfg =
            [UIImageSymbolConfiguration configurationWithPointSize:14 weight:UIImageSymbolWeightMedium];
        _iconView.image = [UIImage systemImageNamed:@"gearshape.fill" withConfiguration:cfg];
        _iconView.tintColor = [UIColor colorWithWhite:0.86 alpha:0.85];
        _iconView.hidden = NO;
        _label.hidden = YES;
    } else {
        _iconView.hidden = YES;
        _label.hidden = NO;
    }
    [self updateVisualState];
}

- (void)updateVisualState
{
    _shape.fillColor = glass_fill(_pressed).CGColor;
    if (_gearStyle) {
        _shape.strokeColor = [UIColor colorWithWhite:0.65 alpha:_pressed ? 0.85 : 0.38].CGColor;
    } else {
        _shape.strokeColor = neon_stroke(_pressed ? 1.0 : 0.78).CGColor;
    }
    _shape.shadowColor = neon_stroke(1.0).CGColor;
    _shape.shadowOffset = CGSizeZero;
    _shape.shadowRadius = _pressed ? 7.0 : 2.5;
    _shape.shadowOpacity = _pressed ? 0.75f : (_gearStyle ? 0.0f : 0.25f);
    _label.transform = _pressed ? CGAffineTransformMakeScale(0.94, 0.94) : CGAffineTransformIdentity;
}

- (void)layoutSubviews
{
    [super layoutSubviews];
    const CGRect b = self.bounds;
    if (b.size.width <= 0 || b.size.height <= 0)
        return;

    _shape.frame = b;
    _glyphLayer.frame = b;
    _label.frame = CGRectInset(b, 4, 2);
    _iconView.frame = CGRectInset(b, 7, 7);

    UIBezierPath* path = nil;
    if (_cornerVariant == 1) {
        path = [UIBezierPath bezierPathWithRoundedRect:b
                                    byRoundingCorners:UIRectCornerTopLeft | UIRectCornerBottomRight | UIRectCornerTopRight | UIRectCornerBottomLeft
                                          cornerRadii:CGSizeMake(14, 14)];
        UIBezierPath* shoulder = [UIBezierPath bezierPath];
        const CGFloat w = b.size.width, h = b.size.height;
        [shoulder moveToPoint:CGPointMake(w * 0.34, 0)];
        [shoulder addLineToPoint:CGPointMake(w - 10, 0)];
        [shoulder addQuadCurveToPoint:CGPointMake(w, 10) controlPoint:CGPointMake(w, 0)];
        [shoulder addLineToPoint:CGPointMake(w, h - 10)];
        [shoulder addQuadCurveToPoint:CGPointMake(w - 10, h) controlPoint:CGPointMake(w, h)];
        [shoulder addLineToPoint:CGPointMake(12, h)];
        [shoulder addQuadCurveToPoint:CGPointMake(0, h - 12) controlPoint:CGPointMake(0, h)];
        [shoulder addLineToPoint:CGPointMake(0, h * 0.44)];
        [shoulder addQuadCurveToPoint:CGPointMake(w * 0.34, 0) controlPoint:CGPointMake(0, 0)];
        [shoulder closePath];
        path = shoulder;
    } else if (_cornerVariant == 2) {
        UIBezierPath* shoulder = [UIBezierPath bezierPath];
        const CGFloat w = b.size.width, h = b.size.height;
        [shoulder moveToPoint:CGPointMake(10, 0)];
        [shoulder addLineToPoint:CGPointMake(w * 0.66, 0)];
        [shoulder addQuadCurveToPoint:CGPointMake(w, h * 0.44) controlPoint:CGPointMake(w, 0)];
        [shoulder addLineToPoint:CGPointMake(w, h - 12)];
        [shoulder addQuadCurveToPoint:CGPointMake(w - 12, h) controlPoint:CGPointMake(w, h)];
        [shoulder addLineToPoint:CGPointMake(10, h)];
        [shoulder addQuadCurveToPoint:CGPointMake(0, h - 10) controlPoint:CGPointMake(0, h)];
        [shoulder addLineToPoint:CGPointMake(0, 10)];
        [shoulder addQuadCurveToPoint:CGPointMake(10, 0) controlPoint:CGPointMake(0, 0)];
        [shoulder closePath];
        path = shoulder;
    } else if (_pillShape) {
        path = [UIBezierPath bezierPathWithRoundedRect:b cornerRadius:b.size.height * 0.5];
    } else {
        path = [UIBezierPath bezierPathWithOvalInRect:b];
    }
    _shape.path = path.CGPath;

    if (_glyph != BakuganGlyphNone) {
        const CGFloat cx = b.size.width * 0.5;
        const CGFloat cy = b.size.height * 0.5;
        const CGFloat r = MIN(b.size.width, b.size.height) * 0.24;
        UIBezierPath* gp = [UIBezierPath bezierPath];
        switch (_glyph) {
        case BakuganGlyphTriangle:
            _glyphLayer.strokeColor = [UIColor colorWithRed:0.35 green:0.90 blue:0.58 alpha:0.95].CGColor;
            [gp moveToPoint:CGPointMake(cx, cy - r)];
            [gp addLineToPoint:CGPointMake(cx + r * 0.92, cy + r * 0.72)];
            [gp addLineToPoint:CGPointMake(cx - r * 0.92, cy + r * 0.72)];
            [gp closePath];
            break;
        case BakuganGlyphSquare:
            _glyphLayer.strokeColor = [UIColor colorWithRed:0.95 green:0.50 blue:0.78 alpha:0.95].CGColor;
            gp = [UIBezierPath bezierPathWithRect:CGRectMake(cx - r * 0.78, cy - r * 0.78, r * 1.56, r * 1.56)];
            break;
        case BakuganGlyphCircle:
            _glyphLayer.strokeColor = [UIColor colorWithRed:0.98 green:0.46 blue:0.46 alpha:0.95].CGColor;
            gp = [UIBezierPath bezierPathWithOvalInRect:CGRectMake(cx - r * 0.84, cy - r * 0.84, r * 1.68, r * 1.68)];
            break;
        case BakuganGlyphCross:
            _glyphLayer.strokeColor = [UIColor colorWithRed:0.45 green:0.82 blue:1.00 alpha:0.98].CGColor;
            [gp moveToPoint:CGPointMake(cx - r * 0.74, cy - r * 0.74)];
            [gp addLineToPoint:CGPointMake(cx + r * 0.74, cy + r * 0.74)];
            [gp moveToPoint:CGPointMake(cx + r * 0.74, cy - r * 0.74)];
            [gp addLineToPoint:CGPointMake(cx - r * 0.74, cy + r * 0.74)];
            break;
        case BakuganGlyphNone:
            break;
        }
        _glyphLayer.path = gp.CGPath;
    } else {
        _glyphLayer.path = NULL;
    }
}

- (void)setPressedState:(BOOL)pressed
{
    if (_pressed == pressed)
        return;
    _pressed = pressed;
    [self updateVisualState];
    if (_mask)
        bakugan_ios_touch_button(_mask, pressed ? 1 : 0);
    if (pressed)
        [shared_haptic() impactOccurred];
}

- (void)touchesBegan:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (!_activeTouch) {
        _activeTouch = touches.anyObject;
        [self setPressedState:YES];
    }
}

- (void)touchesEnded:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (_activeTouch && [touches containsObject:_activeTouch]) {
        UITouch* t = _activeTouch;
        _activeTouch = nil;
        const BOOL inside = CGRectContainsPoint(CGRectInset(self.bounds, -10, -10),
                                                [t locationInView:self]);
        [self setPressedState:NO];
        if (inside && _tapBlock)
            _tapBlock(self);
    }
}

- (void)touchesCancelled:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (_activeTouch && [touches containsObject:_activeTouch]) {
        _activeTouch = nil;
        [self setPressedState:NO];
    }
}

@end

@interface BakuganDPadView : UIView
@end

@implementation BakuganDPadView {
    CAShapeLayer* _petals[4]; // up, right, down, left
    UITouch* _activeTouch;
    uint16_t _activeMask;
}

static const uint16_t kDPadMasks[4] = {
    CELL_PAD_CTRL_UP, CELL_PAD_CTRL_RIGHT, CELL_PAD_CTRL_DOWN, CELL_PAD_CTRL_LEFT
};

- (instancetype)initWithFrame:(CGRect)frame
{
    if ((self = [super initWithFrame:frame])) {
        self.backgroundColor = UIColor.clearColor;
        for (int i = 0; i < 4; ++i) {
            _petals[i] = [CAShapeLayer layer];
            _petals[i].lineWidth = 1.4;
            [self.layer addSublayer:_petals[i]];
        }
        [self updatePetals];
    }
    return self;
}

- (UIBezierPath*)petalPathForIndex:(int)idx inBounds:(CGRect)b
{
    const CGFloat w = b.size.width;
    const CGFloat h = b.size.height;
    const CGFloat cx = w * 0.5;
    const CGFloat cy = h * 0.5;
    const CGFloat inner = w * 0.12;
    const CGFloat outer = w * 0.48;
    const CGFloat halfW = w * 0.16;
    const CGFloat shoulder = w * 0.30;

    UIBezierPath* p = [UIBezierPath bezierPath];
    // Canonical up-pointing chevron/petal around center, rotated by idx * 90 deg.
    const CGPoint pts[5] = {
        CGPointMake(0, -inner),
        CGPointMake(-halfW, -shoulder),
        CGPointMake(-halfW, -outer),
        CGPointMake(halfW, -outer),
        CGPointMake(halfW, -shoulder),
    };
    const CGFloat ang = (CGFloat)idx * (CGFloat)M_PI_2;
    const CGFloat cs = cos(ang), sn = sin(ang);
    for (int k = 0; k < 5; ++k) {
        const CGFloat rx = cx + pts[k].x * cs - pts[k].y * sn;
        const CGFloat ry = cy + pts[k].x * sn + pts[k].y * cs;
        if (k == 0)
            [p moveToPoint:CGPointMake(rx, ry)];
        else
            [p addLineToPoint:CGPointMake(rx, ry)];
    }
    [p closePath];
    return p;
}

- (void)layoutSubviews
{
    [super layoutSubviews];
    const CGRect b = self.bounds;
    if (b.size.width <= 0 || b.size.height <= 0)
        return;
    for (int i = 0; i < 4; ++i) {
        _petals[i].frame = b;
        _petals[i].path = [self petalPathForIndex:i inBounds:b].CGPath;
    }
}

- (void)updatePetals
{
    for (int i = 0; i < 4; ++i) {
        const BOOL on = (_activeMask & kDPadMasks[i]) != 0;
        _petals[i].fillColor = glass_fill(on).CGColor;
        _petals[i].strokeColor = neon_stroke(on ? 1.0 : 0.78).CGColor;
        _petals[i].shadowColor = neon_stroke(1.0).CGColor;
        _petals[i].shadowRadius = on ? 6.0 : 2.0;
        _petals[i].shadowOpacity = on ? 0.7f : 0.2f;
    }
}

- (void)applyPoint:(CGPoint)pt
{
    const CGFloat cx = self.bounds.size.width * 0.5;
    const CGFloat cy = self.bounds.size.height * 0.5;
    const CGFloat dx = pt.x - cx;
    const CGFloat dy = pt.y - cy;
    const CGFloat dist = hypot(dx, dy);

    uint16_t nextMask = 0;
    if (dist > self.bounds.size.width * 0.08) {
        if (fabs(dx) > fabs(dy) * 0.45)
            nextMask |= dx > 0 ? CELL_PAD_CTRL_RIGHT : CELL_PAD_CTRL_LEFT;
        if (fabs(dy) > fabs(dx) * 0.45)
            nextMask |= dy > 0 ? CELL_PAD_CTRL_DOWN : CELL_PAD_CTRL_UP;
    }

    if (nextMask != _activeMask) {
        const BOOL hadAny = (_activeMask != 0);
        for (int i = 0; i < 4; ++i) {
            const BOOL was = (_activeMask & kDPadMasks[i]) != 0;
            const BOOL now = (nextMask & kDPadMasks[i]) != 0;
            if (was != now)
                bakugan_ios_touch_button(kDPadMasks[i], now ? 1 : 0);
        }
        _activeMask = nextMask;
        [self updatePetals];
        if (!hadAny && nextMask)
            [shared_haptic() impactOccurred];
    }
}

- (void)resetInput
{
    _activeTouch = nil;
    if (_activeMask) {
        for (int i = 0; i < 4; ++i)
            bakugan_ios_touch_button(kDPadMasks[i], 0);
        _activeMask = 0;
        [self updatePetals];
    }
}

- (void)touchesBegan:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (!_activeTouch) {
        _activeTouch = touches.anyObject;
        [self applyPoint:[_activeTouch locationInView:self]];
    }
}

- (void)touchesMoved:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (_activeTouch && [touches containsObject:_activeTouch])
        [self applyPoint:[_activeTouch locationInView:self]];
}

- (void)touchesEnded:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (_activeTouch && [touches containsObject:_activeTouch])
        [self resetInput];
}

- (void)touchesCancelled:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (_activeTouch && [touches containsObject:_activeTouch])
        [self resetInput];
}

@end

@interface BakuganAnalogStickView : UIView
@property(nonatomic, copy) void (^onStickChanged)(uint8_t x, uint8_t y);
@property(nonatomic) uint8_t axisX;
@property(nonatomic) uint8_t axisY;
@end

@implementation BakuganAnalogStickView {
    CAShapeLayer* _outerRing;
    CAGradientLayer* _glow;
    CAShapeLayer* _knobOuter;
    CAShapeLayer* _knobInner;
    UITouch* _activeTouch;
}

- (instancetype)initWithFrame:(CGRect)frame
{
    if ((self = [super initWithFrame:frame])) {
        self.backgroundColor = UIColor.clearColor;
        _axisX = 128;
        _axisY = 128;

        _glow = [CAGradientLayer layer];
        _glow.type = kCAGradientLayerRadial;
        _glow.colors = @[
            (id)[UIColor colorWithRed:0.15 green:0.35 blue:0.55 alpha:0.36].CGColor,
            (id)[UIColor colorWithRed:0.06 green:0.10 blue:0.16 alpha:0.28].CGColor,
            (id)[UIColor colorWithRed:0.03 green:0.05 blue:0.08 alpha:0.0].CGColor,
        ];
        _glow.startPoint = CGPointMake(0.5, 0.5);
        _glow.endPoint = CGPointMake(1.0, 1.0);
        [self.layer addSublayer:_glow];

        _outerRing = [CAShapeLayer layer];
        _outerRing.fillColor = [UIColor colorWithRed:0.05 green:0.09 blue:0.15 alpha:0.35].CGColor;
        _outerRing.strokeColor = neon_stroke(0.75).CGColor;
        _outerRing.lineWidth = 1.5;
        [self.layer addSublayer:_outerRing];

        _knobOuter = [CAShapeLayer layer];
        _knobOuter.fillColor = [UIColor colorWithRed:0.09 green:0.17 blue:0.27 alpha:0.65].CGColor;
        _knobOuter.strokeColor = neon_stroke(0.92).CGColor;
        _knobOuter.lineWidth = 1.6;
        [self.layer addSublayer:_knobOuter];

        _knobInner = [CAShapeLayer layer];
        _knobInner.fillColor = UIColor.clearColor.CGColor;
        _knobInner.strokeColor = neon_stroke(0.65).CGColor;
        _knobInner.lineWidth = 1.2;
        [self.layer addSublayer:_knobInner];
    }
    return self;
}

- (void)layoutSubviews
{
    [super layoutSubviews];
    const CGRect b = self.bounds;
    if (b.size.width <= 0 || b.size.height <= 0)
        return;
    _glow.frame = b;
    _glow.cornerRadius = b.size.width * 0.5;
    _outerRing.frame = b;
    _outerRing.path = [UIBezierPath bezierPathWithOvalInRect:b].CGPath;
    [self positionKnobWithNormX:((CGFloat)_axisX - 128.0) / 127.0
                          normY:((CGFloat)_axisY - 128.0) / 127.0];
}

- (void)positionKnobWithNormX:(CGFloat)nx normY:(CGFloat)ny
{
    const CGFloat w = self.bounds.size.width;
    const CGFloat kr = w * 0.22;
    const CGFloat ir = w * 0.125;
    const CGFloat travel = w * 0.5 - kr;
    const CGFloat cx = w * 0.5 + nx * travel;
    const CGFloat cy = w * 0.5 + ny * travel;

    [CATransaction begin];
    [CATransaction setDisableActions:YES];
    _knobOuter.path = [UIBezierPath bezierPathWithOvalInRect:CGRectMake(cx - kr, cy - kr, kr * 2, kr * 2)].CGPath;
    _knobInner.path = [UIBezierPath bezierPathWithOvalInRect:CGRectMake(cx - ir, cy - ir, ir * 2, ir * 2)].CGPath;
    [CATransaction commit];
}

- (void)applyPoint:(CGPoint)pt
{
    const CGFloat w = self.bounds.size.width;
    const CGFloat kr = w * 0.22;
    const CGFloat maxR = MAX(1.0, w * 0.5 - kr);
    CGFloat dx = pt.x - w * 0.5;
    CGFloat dy = pt.y - w * 0.5;
    const CGFloat len = hypot(dx, dy);
    if (len > maxR) {
        dx = dx * (maxR / len);
        dy = dy * (maxR / len);
    }
    CGFloat nx = dx / maxR;
    CGFloat ny = dy / maxR;
    if (hypot(nx, ny) < 0.08) {
        nx = 0.0;
        ny = 0.0;
    }

    const long ix = lround(128.0 + nx * 127.0);
    const long iy = lround(128.0 + ny * 127.0);
    _axisX = (uint8_t)(ix < 0 ? 0 : (ix > 255 ? 255 : ix));
    _axisY = (uint8_t)(iy < 0 ? 0 : (iy > 255 ? 255 : iy));
    [self positionKnobWithNormX:nx normY:ny];
    if (_onStickChanged)
        _onStickChanged(_axisX, _axisY);
}

- (void)resetStick
{
    _activeTouch = nil;
    if (_axisX != 128 || _axisY != 128) {
        _axisX = 128;
        _axisY = 128;
        [self positionKnobWithNormX:0 normY:0];
        if (_onStickChanged)
            _onStickChanged(128, 128);
    }
}

- (void)touchesBegan:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (!_activeTouch) {
        _activeTouch = touches.anyObject;
        [shared_haptic() impactOccurred];
        [self applyPoint:[_activeTouch locationInView:self]];
    }
}

- (void)touchesMoved:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (_activeTouch && [touches containsObject:_activeTouch])
        [self applyPoint:[_activeTouch locationInView:self]];
}

- (void)touchesEnded:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (_activeTouch && [touches containsObject:_activeTouch])
        [self resetStick];
}

- (void)touchesCancelled:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    (void)event;
    if (_activeTouch && [touches containsObject:_activeTouch])
        [self resetStick];
}

@end

@implementation BakuganTouchOverlay {
    UIView* _gamepadContainer;
    UILabel* _fpsLabel;
    BakuganPadButton* _l2Button;
    BakuganPadButton* _l1Button;
    BakuganPadButton* _l3Button;
    BakuganPadButton* _r2Button;
    BakuganPadButton* _r1Button;
    BakuganPadButton* _r3Button;
    BakuganPadButton* _selectButton;
    BakuganPadButton* _gearButton;
    BakuganPadButton* _startButton;
    BakuganAnalogStickView* _leftStick;
    BakuganAnalogStickView* _rightStick;
    BakuganDPadView* _dpad;
    BakuganPadButton* _triButton;
    BakuganPadButton* _sqButton;
    BakuganPadButton* _cirButton;
    BakuganPadButton* _crossButton;
}

- (instancetype)initWithFrame:(CGRect)frame
{
    if ((self = [super initWithFrame:frame])) {
        self.backgroundColor = UIColor.clearColor;
        self.multipleTouchEnabled = YES;
        _controlsVisible = YES;
        _controlsOpacity = 0.85;
        _fpsHidden = YES;

        _gamepadContainer = [[UIView alloc] initWithFrame:self.bounds];
        _gamepadContainer.backgroundColor = UIColor.clearColor;
        _gamepadContainer.multipleTouchEnabled = YES;
        _gamepadContainer.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
        [self addSubview:_gamepadContainer];

        __weak typeof(self) weakSelf = self;
        void (^publishSticks)(uint8_t, uint8_t) = ^(uint8_t x, uint8_t y) {
            (void)x;
            (void)y;
            typeof(self) s = weakSelf;
            if (!s)
                return;
            bakugan_ios_touch_set_sticks(s->_leftStick.axisX, s->_leftStick.axisY,
                                         s->_rightStick.axisX, s->_rightStick.axisY);
        };

        _l2Button = [self makeButtonWithTitle:@"L2" mask:CELL_PAD_CTRL_L2 pill:NO corner:1 glyph:BakuganGlyphNone];
        _l1Button = [self makeButtonWithTitle:@"L1" mask:CELL_PAD_CTRL_L1 pill:YES corner:0 glyph:BakuganGlyphNone];
        _l3Button = [self makeButtonWithTitle:@"L3" mask:CELL_PAD_CTRL_L3 pill:NO corner:0 glyph:BakuganGlyphNone];
        _r2Button = [self makeButtonWithTitle:@"R2" mask:CELL_PAD_CTRL_R2 pill:NO corner:2 glyph:BakuganGlyphNone];
        _r1Button = [self makeButtonWithTitle:@"R1" mask:CELL_PAD_CTRL_R1 pill:YES corner:0 glyph:BakuganGlyphNone];
        _r3Button = [self makeButtonWithTitle:@"R3" mask:CELL_PAD_CTRL_R3 pill:NO corner:0 glyph:BakuganGlyphNone];
        _selectButton = [self makeButtonWithTitle:@"−" mask:CELL_PAD_CTRL_SELECT pill:YES corner:0 glyph:BakuganGlyphNone];
        _startButton = [self makeButtonWithTitle:@"+" mask:CELL_PAD_CTRL_START pill:YES corner:0 glyph:BakuganGlyphNone];

        _gearButton = [BakuganPadButton new];
        _gearButton.gearStyle = YES;
        _gearButton.tapBlock = ^(UIView* sender) {
            typeof(self) s = weakSelf;
            if (s && s.onGearTapped)
                s.onGearTapped(sender);
        };
        [self addSubview:_gearButton];

        _fpsLabel = [UILabel new];
        _fpsLabel.font = [UIFont monospacedDigitSystemFontOfSize:13 weight:UIFontWeightSemibold];
        _fpsLabel.textColor = [UIColor colorWithWhite:0.98 alpha:0.95];
        _fpsLabel.text = @"0 fps";
        _fpsLabel.layer.shadowColor = UIColor.blackColor.CGColor;
        _fpsLabel.layer.shadowRadius = 2.5;
        _fpsLabel.layer.shadowOpacity = 0.85f;
        _fpsLabel.layer.shadowOffset = CGSizeMake(0, 1);
        _fpsLabel.hidden = YES;
        [self addSubview:_fpsLabel];

        _leftStick = [BakuganAnalogStickView new];
        _leftStick.onStickChanged = publishSticks;
        [_gamepadContainer addSubview:_leftStick];

        _rightStick = [BakuganAnalogStickView new];
        _rightStick.onStickChanged = publishSticks;
        [_gamepadContainer addSubview:_rightStick];

        _dpad = [BakuganDPadView new];
        [_gamepadContainer addSubview:_dpad];

        _triButton = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_TRIANGLE pill:NO corner:0 glyph:BakuganGlyphTriangle];
        _sqButton = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_SQUARE pill:NO corner:0 glyph:BakuganGlyphSquare];
        _cirButton = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_CIRCLE pill:NO corner:0 glyph:BakuganGlyphCircle];
        _crossButton = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_CROSS pill:NO corner:0 glyph:BakuganGlyphCross];

        _gamepadContainer.alpha = _controlsOpacity;
    }
    return self;
}

- (BakuganPadButton*)makeButtonWithTitle:(NSString*)title
                                    mask:(uint16_t)mask
                                    pill:(BOOL)pill
                                  corner:(NSInteger)corner
                                   glyph:(BakuganGlyphKind)glyph
{
    BakuganPadButton* b = [BakuganPadButton new];
    b.mask = mask;
    b.labelText = title;
    b.pillShape = pill;
    b.cornerVariant = corner;
    b.glyph = glyph;
    [_gamepadContainer addSubview:b];
    return b;
}

- (UIView*)hitTest:(CGPoint)point withEvent:(UIEvent*)event
{
    UIView* hit = [super hitTest:point withEvent:event];
    if (hit == self || hit == _gamepadContainer)
        return nil;
    return hit;
}

- (void)syncContainerVisibility
{
    const BOOL show = _controlsVisible && !_autoHiddenByController;
    _gamepadContainer.hidden = !show;
    if (!show)
        [self resetAllInputs];
}

- (void)setControlsVisible:(BOOL)controlsVisible
{
    _controlsVisible = controlsVisible;
    [self syncContainerVisibility];
}

- (void)setAutoHiddenByController:(BOOL)autoHiddenByController
{
    _autoHiddenByController = autoHiddenByController;
    [self syncContainerVisibility];
}

- (void)setControlsOpacity:(CGFloat)controlsOpacity
{
    _controlsOpacity = MAX(0.2, MIN(1.0, controlsOpacity));
    _gamepadContainer.alpha = _controlsOpacity;
}

- (void)setFpsHidden:(BOOL)fpsHidden
{
    _fpsHidden = fpsHidden;
    _fpsLabel.hidden = fpsHidden;
}

- (void)updateFPS:(double)fps
{
    _fpsLabel.text = [NSString stringWithFormat:@"%ld fps", lround(fps)];
}

- (void)resetAllInputs
{
    [_leftStick resetStick];
    [_rightStick resetStick];
    [_dpad resetInput];
    for (UIView* v in _gamepadContainer.subviews) {
        if ([v isKindOfClass:BakuganPadButton.class]) {
            BakuganPadButton* b = (BakuganPadButton*)v;
            if (b.pressed) {
                b.pressed = NO;
                [b updateVisualState];
            }
        }
    }
    bakugan_ios_touch_reset();
}

- (void)layoutSubviews
{
    [super layoutSubviews];
    const CGRect b = self.bounds;
    if (b.size.width <= 0 || b.size.height <= 0)
        return;

    const UIEdgeInsets safe = self.safeAreaInsets;
    const CGFloat leftX = MAX(14.0, safe.left + 8.0);
    const CGFloat rightX = b.size.width - MAX(14.0, safe.right + 8.0);
    const CGFloat topY = MAX(10.0, safe.top + 8.0);
    const CGFloat botY = b.size.height - MAX(14.0, safe.bottom + 8.0);

    const CGFloat minDim = MIN(b.size.width, b.size.height);
    const CGFloat s = MAX(0.68, MIN(1.06, minDim / 760.0));

    // Top shoulders + L3/R3 + FPS label
    const CGFloat shW = 54.0 * s;
    const CGFloat shH = 42.0 * s;
    const CGFloat l1H = 38.0 * s;
    const CGFloat r3Sz = 38.0 * s;
    const CGFloat gap = 10.0 * s;

    _l2Button.frame = CGRectMake(leftX, topY, shW, shH);
    _l1Button.frame = CGRectMake(leftX, topY + shH + gap, shW, l1H);
    _l3Button.frame = CGRectMake(leftX + shW + gap, topY + (shH - r3Sz) * 0.5, r3Sz, r3Sz);
    _fpsLabel.frame = CGRectMake(CGRectGetMaxX(_l3Button.frame) + 12.0, topY + 6.0, 96.0, 22.0);

    _r2Button.frame = CGRectMake(rightX - shW, topY, shW, shH);
    _r1Button.frame = CGRectMake(rightX - shW, topY + shH + gap, shW, l1H);
    _r3Button.frame = CGRectMake(_r2Button.frame.origin.x - gap - r3Sz, topY + (shH - r3Sz) * 0.5, r3Sz, r3Sz);

    // Top center: Select / Gear / Start
    const CGFloat cx = b.size.width * 0.5;
    const CGFloat pillW = 48.0 * s;
    const CGFloat pillH = 28.0 * s;
    const CGFloat gearSz = 30.0 * s;
    _gearButton.frame = CGRectMake(cx - gearSz * 0.5, topY + (shH - gearSz) * 0.25, gearSz, gearSz);
    _selectButton.frame = CGRectMake(_gearButton.frame.origin.x - gap - pillW,
                                     CGRectGetMidY(_gearButton.frame) - pillH * 0.5, pillW, pillH);
    _startButton.frame = CGRectMake(CGRectGetMaxX(_gearButton.frame) + gap,
                                    CGRectGetMidY(_gearButton.frame) - pillH * 0.5, pillW, pillH);

    // Bottom left: Left analog stick + D-pad
    const CGFloat stickSz = 132.0 * s;
    const CGFloat dpadSz = 110.0 * s;
    const CGFloat stickY = botY - stickSz;
    _leftStick.frame = CGRectMake(leftX, stickY, stickSz, stickSz);
    _dpad.frame = CGRectMake(CGRectGetMaxX(_leftStick.frame) + 18.0 * s,
                             CGRectGetMidY(_leftStick.frame) - dpadSz * 0.5, dpadSz, dpadSz);

    // Bottom right: PlayStation face diamond + Right analog stick inside
    const CGFloat faceSz = 48.0 * s;
    const CGFloat step = 44.0 * s;
    const CGFloat dCenterX = rightX - step - faceSz * 0.5;
    const CGFloat dCenterY = botY - step - faceSz * 0.5;
    _triButton.frame = CGRectMake(dCenterX - faceSz * 0.5, dCenterY - step - faceSz * 0.5, faceSz, faceSz);
    _crossButton.frame = CGRectMake(dCenterX - faceSz * 0.5, dCenterY + step - faceSz * 0.5, faceSz, faceSz);
    _sqButton.frame = CGRectMake(dCenterX - step - faceSz * 0.5, dCenterY - faceSz * 0.5, faceSz, faceSz);
    _cirButton.frame = CGRectMake(dCenterX + step - faceSz * 0.5, dCenterY - faceSz * 0.5, faceSz, faceSz);

    const CGFloat rightStickX = _sqButton.frame.origin.x - 18.0 * s - stickSz * 0.88;
    const CGFloat rightStickSz = stickSz * 0.88;
    _rightStick.frame = CGRectMake(rightStickX, botY - rightStickSz - 4.0 * s, rightStickSz, rightStickSz);
}

@end
