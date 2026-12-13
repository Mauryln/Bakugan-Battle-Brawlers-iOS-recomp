#import "touch_overlay.h"

#include <math.h>
#include "cellPad.h"
#include "guest_port.h"

static NSString* const kTouchLayoutPrefKey = @"bakugan.touchLayout";

static BOOL touch_ui_is_spanish(void)
{
    NSString* lang = NSLocale.preferredLanguages.firstObject.lowercaseString ?: @"en";
    return [lang hasPrefix:@"es"];
}

static UIColor* gold_rim(CGFloat alpha)
{
    return [UIColor colorWithRed:0.85 green:0.60 blue:0.24 alpha:alpha];
}

static UIColor* crimson_rim(CGFloat alpha)
{
    return [UIColor colorWithRed:0.88 green:0.23 blue:0.18 alpha:alpha];
}

static UIColor* obsidian_fill(BOOL pressed)
{
    return pressed ? [UIColor colorWithRed:0.28 green:0.09 blue:0.08 alpha:0.84]
                   : [UIColor colorWithRed:0.055 green:0.063 blue:0.095 alpha:0.68];
}

static UIColor* inner_bevel_color(BOOL pressed)
{
    return pressed ? [UIColor colorWithRed:0.98 green:0.78 blue:0.35 alpha:0.55]
                   : [UIColor colorWithRed:0.92 green:0.68 blue:0.32 alpha:0.26];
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
    BakuganGlyphBakugan,
    BakuganGlyphReticle,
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
    CAShapeLayer* _innerBevel;
    CAShapeLayer* _glyphLayer;
    CAShapeLayer* _accentLayer;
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
        _shape.lineWidth = 1.6;
        [self.layer addSublayer:_shape];

        _innerBevel = [CAShapeLayer layer];
        _innerBevel.fillColor = UIColor.clearColor.CGColor;
        _innerBevel.lineWidth = 0.9;
        [self.layer addSublayer:_innerBevel];

        _glyphLayer = [CAShapeLayer layer];
        _glyphLayer.lineWidth = 2.2;
        _glyphLayer.lineCap = kCALineCapRound;
        _glyphLayer.lineJoin = kCALineJoinRound;
        _glyphLayer.fillColor = UIColor.clearColor.CGColor;
        [self.layer addSublayer:_glyphLayer];

        _accentLayer = [CAShapeLayer layer];
        _accentLayer.lineWidth = 1.4;
        _accentLayer.lineCap = kCALineCapRound;
        _accentLayer.lineJoin = kCALineJoinRound;
        _accentLayer.fillColor = UIColor.clearColor.CGColor;
        [self.layer addSublayer:_accentLayer];

        _label = [UILabel new];
        _label.textAlignment = NSTextAlignmentCenter;
        _label.font = [UIFont systemFontOfSize:13 weight:UIFontWeightBold];
        _label.textColor = [UIColor colorWithRed:0.96 green:0.91 blue:0.80 alpha:0.96];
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
        _iconView.tintColor = gold_rim(0.92);
        _iconView.hidden = NO;
        _label.hidden = YES;
    } else {
        _iconView.hidden = YES;
        _label.hidden = NO;
    }
    [self updateVisualState];
}

- (UIColor*)attributeAccentColor
{
    switch (_glyph) {
    case BakuganGlyphTriangle: return [UIColor colorWithRed:0.21 green:0.83 blue:0.54 alpha:1.0]; // Ventus emerald
    case BakuganGlyphCircle:   return [UIColor colorWithRed:1.00 green:0.29 blue:0.24 alpha:1.0]; // Pyrus crimson
    case BakuganGlyphCross:    return [UIColor colorWithRed:0.23 green:0.64 blue:1.00 alpha:1.0]; // Aquos sapphire
    case BakuganGlyphSquare:   return [UIColor colorWithRed:0.77 green:0.42 blue:1.00 alpha:1.0]; // Darkus violet
    case BakuganGlyphBakugan:  return [UIColor colorWithRed:1.00 green:0.42 blue:0.24 alpha:1.0]; // Pyrus core flame
    case BakuganGlyphReticle:  return gold_rim(1.0);
    case BakuganGlyphNone:     return crimson_rim(1.0);
    }
}

- (void)updateVisualState
{
    _shape.fillColor = obsidian_fill(_pressed).CGColor;
    _innerBevel.strokeColor = inner_bevel_color(_pressed).CGColor;
    if (_gearStyle) {
        _shape.strokeColor = gold_rim(_pressed ? 0.95 : 0.48).CGColor;
        _shape.shadowColor = gold_rim(1.0).CGColor;
        _shape.shadowRadius = _pressed ? 6.0 : 2.0;
        _shape.shadowOpacity = _pressed ? 0.65f : 0.15f;
    } else if (_glyph == BakuganGlyphTriangle || _glyph == BakuganGlyphCircle ||
               _glyph == BakuganGlyphCross || _glyph == BakuganGlyphSquare) {
        UIColor* attr = [self attributeAccentColor];
        _shape.strokeColor = [attr colorWithAlphaComponent:(_pressed ? 1.0 : 0.72)].CGColor;
        _shape.shadowColor = attr.CGColor;
        _shape.shadowRadius = _pressed ? 8.0 : 3.0;
        _shape.shadowOpacity = _pressed ? 0.85f : 0.32f;
    } else if (_glyph == BakuganGlyphBakugan) {
        _shape.strokeColor = crimson_rim(_pressed ? 1.0 : 0.88).CGColor;
        _shape.shadowColor = [UIColor colorWithRed:1.0 green:0.35 blue:0.20 alpha:1.0].CGColor;
        _shape.shadowRadius = _pressed ? 9.0 : 4.0;
        _shape.shadowOpacity = _pressed ? 0.90f : 0.42f;
    } else {
        _shape.strokeColor = gold_rim(_pressed ? 1.0 : 0.78).CGColor;
        _shape.shadowColor = crimson_rim(1.0).CGColor;
        _shape.shadowRadius = _pressed ? 7.0 : 2.5;
        _shape.shadowOpacity = _pressed ? 0.75f : 0.25f;
    }
    _shape.shadowOffset = CGSizeZero;
    _label.transform = _pressed ? CGAffineTransformMakeScale(0.93, 0.93) : CGAffineTransformIdentity;
}

- (UIBezierPath*)shapePathForRect:(CGRect)b
{
    if (_cornerVariant == 1) {
        UIBezierPath* shoulder = [UIBezierPath bezierPath];
        const CGFloat x0 = b.origin.x, y0 = b.origin.y;
        const CGFloat w = b.size.width, h = b.size.height;
        [shoulder moveToPoint:CGPointMake(x0 + w * 0.34, y0)];
        [shoulder addLineToPoint:CGPointMake(x0 + w - 10, y0)];
        [shoulder addQuadCurveToPoint:CGPointMake(x0 + w, y0 + 10) controlPoint:CGPointMake(x0 + w, y0)];
        [shoulder addLineToPoint:CGPointMake(x0 + w, y0 + h - 10)];
        [shoulder addQuadCurveToPoint:CGPointMake(x0 + w - 10, y0 + h) controlPoint:CGPointMake(x0 + w, y0 + h)];
        [shoulder addLineToPoint:CGPointMake(x0 + 12, y0 + h)];
        [shoulder addQuadCurveToPoint:CGPointMake(x0, y0 + h - 12) controlPoint:CGPointMake(x0, y0 + h)];
        [shoulder addLineToPoint:CGPointMake(x0, y0 + h * 0.44)];
        [shoulder addQuadCurveToPoint:CGPointMake(x0 + w * 0.34, y0) controlPoint:CGPointMake(x0, y0)];
        [shoulder closePath];
        return shoulder;
    }
    if (_cornerVariant == 2) {
        UIBezierPath* shoulder = [UIBezierPath bezierPath];
        const CGFloat x0 = b.origin.x, y0 = b.origin.y;
        const CGFloat w = b.size.width, h = b.size.height;
        [shoulder moveToPoint:CGPointMake(x0 + 10, y0)];
        [shoulder addLineToPoint:CGPointMake(x0 + w * 0.66, y0)];
        [shoulder addQuadCurveToPoint:CGPointMake(x0 + w, y0 + h * 0.44) controlPoint:CGPointMake(x0 + w, y0)];
        [shoulder addLineToPoint:CGPointMake(x0 + w, y0 + h - 12)];
        [shoulder addQuadCurveToPoint:CGPointMake(x0 + w - 12, y0 + h) controlPoint:CGPointMake(x0 + w, y0 + h)];
        [shoulder addLineToPoint:CGPointMake(x0 + 10, y0 + h)];
        [shoulder addQuadCurveToPoint:CGPointMake(x0, y0 + h - 10) controlPoint:CGPointMake(x0, y0 + h)];
        [shoulder addLineToPoint:CGPointMake(x0, y0 + 10)];
        [shoulder addQuadCurveToPoint:CGPointMake(x0 + 10, y0) controlPoint:CGPointMake(x0, y0)];
        [shoulder closePath];
        return shoulder;
    }
    if (_pillShape)
        return [UIBezierPath bezierPathWithRoundedRect:b cornerRadius:b.size.height * 0.5];
    return [UIBezierPath bezierPathWithOvalInRect:b];
}

- (void)layoutSubviews
{
    [super layoutSubviews];
    const CGRect b = self.bounds;
    if (b.size.width <= 0 || b.size.height <= 0)
        return;

    _shape.frame = b;
    _innerBevel.frame = b;
    _glyphLayer.frame = b;
    _accentLayer.frame = b;
    _label.frame = CGRectInset(b, 4, 2);
    _iconView.frame = CGRectInset(b, 7, 7);

    _shape.path = [self shapePathForRect:b].CGPath;
    _innerBevel.path = (_gearStyle || MIN(b.size.width, b.size.height) < 22.0)
        ? NULL : [self shapePathForRect:CGRectInset(b, 3.0, 3.0)].CGPath;

    _accentLayer.path = NULL;
    if (_glyph != BakuganGlyphNone) {
        const CGFloat cx = b.size.width * 0.5;
        const CGFloat cy = b.size.height * 0.5;
        const CGFloat r = MIN(b.size.width, b.size.height) * 0.25;
        UIBezierPath* gp = [UIBezierPath bezierPath];
        UIColor* attr = [self attributeAccentColor];
        _glyphLayer.strokeColor = [attr colorWithAlphaComponent:0.96].CGColor;
        _glyphLayer.fillColor = UIColor.clearColor.CGColor;
        _glyphLayer.lineWidth = 2.2;

        switch (_glyph) {
        case BakuganGlyphTriangle:
            [gp moveToPoint:CGPointMake(cx, cy - r)];
            [gp addLineToPoint:CGPointMake(cx + r * 0.90, cy + r * 0.72)];
            [gp addLineToPoint:CGPointMake(cx - r * 0.90, cy + r * 0.72)];
            [gp closePath];
            break;
        case BakuganGlyphSquare:
            gp = [UIBezierPath bezierPathWithRoundedRect:CGRectMake(cx - r * 0.76, cy - r * 0.76, r * 1.52, r * 1.52)
                                            cornerRadius:2.0];
            break;
        case BakuganGlyphCircle:
            gp = [UIBezierPath bezierPathWithOvalInRect:CGRectMake(cx - r * 0.82, cy - r * 0.82, r * 1.64, r * 1.64)];
            break;
        case BakuganGlyphCross:
            [gp moveToPoint:CGPointMake(cx - r * 0.72, cy - r * 0.72)];
            [gp addLineToPoint:CGPointMake(cx + r * 0.72, cy + r * 0.72)];
            [gp moveToPoint:CGPointMake(cx + r * 0.72, cy - r * 0.72)];
            [gp addLineToPoint:CGPointMake(cx - r * 0.72, cy + r * 0.72)];
            break;
        case BakuganGlyphBakugan: {
            // Custom Bakugan Sphere Orb emblem: outer shell + equatorial clasp + energy wings + core dot.
            const CGFloat sr = MIN(b.size.width, b.size.height) * 0.30;
            gp = [UIBezierPath bezierPathWithOvalInRect:CGRectMake(cx - sr, cy - sr, sr * 2.0, sr * 2.0)];
            [gp moveToPoint:CGPointMake(cx - sr * 0.96, cy)];
            [gp addQuadCurveToPoint:CGPointMake(cx + sr * 0.96, cy)
                       controlPoint:CGPointMake(cx, cy - sr * 0.36)];
            [gp moveToPoint:CGPointMake(cx - sr * 0.62, cy + sr * 0.45)];
            [gp addLineToPoint:CGPointMake(cx - sr * 0.25, cy - sr * 0.35)];
            [gp moveToPoint:CGPointMake(cx + sr * 0.62, cy + sr * 0.45)];
            [gp addLineToPoint:CGPointMake(cx + sr * 0.25, cy - sr * 0.35)];

            const CGFloat cr = sr * 0.26;
            UIBezierPath* core = [UIBezierPath bezierPath];
            [core moveToPoint:CGPointMake(cx, cy - cr)];
            [core addLineToPoint:CGPointMake(cx + cr, cy)];
            [core addLineToPoint:CGPointMake(cx, cy + cr)];
            [core addLineToPoint:CGPointMake(cx - cr, cy)];
            [core closePath];
            _accentLayer.strokeColor = gold_rim(1.0).CGColor;
            _accentLayer.fillColor = [UIColor colorWithRed:1.0 green:0.78 blue:0.26 alpha:0.9].CGColor;
            _accentLayer.path = core.CGPath;
            _glyphLayer.lineWidth = 1.9;
            break;
        }
        case BakuganGlyphReticle: {
            const CGFloat rr = MIN(b.size.width, b.size.height) * 0.36;
            const CGFloat tick = rr * 0.24;
            _glyphLayer.lineWidth = 1.4;
            _glyphLayer.strokeColor = gold_rim(0.75).CGColor;
            [gp moveToPoint:CGPointMake(cx, cy - rr)];
            [gp addLineToPoint:CGPointMake(cx, cy - rr + tick)];
            [gp moveToPoint:CGPointMake(cx, cy + rr)];
            [gp addLineToPoint:CGPointMake(cx, cy + rr - tick)];
            [gp moveToPoint:CGPointMake(cx - rr, cy)];
            [gp addLineToPoint:CGPointMake(cx - rr + tick, cy)];
            [gp moveToPoint:CGPointMake(cx + rr, cy)];
            [gp addLineToPoint:CGPointMake(cx + rr - tick, cy)];
            break;
        }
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
    CAShapeLayer* _chevrons[4];
    CAShapeLayer* _centerEmblem;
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
            _petals[i].lineWidth = 1.5;
            [self.layer addSublayer:_petals[i]];

            _chevrons[i] = [CAShapeLayer layer];
            _chevrons[i].lineWidth = 1.8;
            _chevrons[i].lineCap = kCALineCapRound;
            _chevrons[i].lineJoin = kCALineJoinRound;
            _chevrons[i].fillColor = UIColor.clearColor.CGColor;
            [self.layer addSublayer:_chevrons[i]];
        }
        _centerEmblem = [CAShapeLayer layer];
        _centerEmblem.fillColor = crimson_rim(0.45).CGColor;
        _centerEmblem.strokeColor = gold_rim(0.75).CGColor;
        _centerEmblem.lineWidth = 1.2;
        [self.layer addSublayer:_centerEmblem];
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

- (UIBezierPath*)chevronPathForIndex:(int)idx inBounds:(CGRect)b
{
    const CGFloat w = b.size.width;
    const CGFloat cx = w * 0.5;
    const CGFloat cy = b.size.height * 0.5;
    const CGFloat tip = w * 0.39;
    const CGFloat base = w * 0.31;
    const CGFloat span = w * 0.08;
    const CGPoint pts[3] = {
        CGPointMake(-span, -base),
        CGPointMake(0, -tip),
        CGPointMake(span, -base),
    };
    const CGFloat ang = (CGFloat)idx * (CGFloat)M_PI_2;
    const CGFloat cs = cos(ang), sn = sin(ang);
    UIBezierPath* p = [UIBezierPath bezierPath];
    for (int k = 0; k < 3; ++k) {
        const CGFloat rx = cx + pts[k].x * cs - pts[k].y * sn;
        const CGFloat ry = cy + pts[k].x * sn + pts[k].y * cs;
        if (k == 0) [p moveToPoint:CGPointMake(rx, ry)];
        else        [p addLineToPoint:CGPointMake(rx, ry)];
    }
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
        _chevrons[i].frame = b;
        _chevrons[i].path = [self chevronPathForIndex:i inBounds:b].CGPath;
    }
    const CGFloat cx = b.size.width * 0.5, cy = b.size.height * 0.5, d = b.size.width * 0.085;
    UIBezierPath* dia = [UIBezierPath bezierPath];
    [dia moveToPoint:CGPointMake(cx, cy - d)];
    [dia addLineToPoint:CGPointMake(cx + d, cy)];
    [dia addLineToPoint:CGPointMake(cx, cy + d)];
    [dia addLineToPoint:CGPointMake(cx - d, cy)];
    [dia closePath];
    _centerEmblem.frame = b;
    _centerEmblem.path = dia.CGPath;
}

- (void)updatePetals
{
    for (int i = 0; i < 4; ++i) {
        const BOOL on = (_activeMask & kDPadMasks[i]) != 0;
        _petals[i].fillColor = obsidian_fill(on).CGColor;
        _petals[i].strokeColor = gold_rim(on ? 1.0 : 0.72).CGColor;
        _petals[i].shadowColor = crimson_rim(1.0).CGColor;
        _petals[i].shadowRadius = on ? 6.0 : 2.0;
        _petals[i].shadowOpacity = on ? 0.75f : 0.2f;
        _chevrons[i].strokeColor = (on ? [UIColor colorWithRed:1.0 green:0.84 blue:0.42 alpha:1.0]
                                       : gold_rim(0.88)).CGColor;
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
    CAShapeLayer* _tickRing;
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
            (id)[UIColor colorWithRed:0.65 green:0.20 blue:0.14 alpha:0.32].CGColor,
            (id)[UIColor colorWithRed:0.14 green:0.09 blue:0.06 alpha:0.26].CGColor,
            (id)[UIColor colorWithRed:0.03 green:0.04 blue:0.06 alpha:0.0].CGColor,
        ];
        _glow.startPoint = CGPointMake(0.5, 0.5);
        _glow.endPoint = CGPointMake(1.0, 1.0);
        [self.layer addSublayer:_glow];

        _outerRing = [CAShapeLayer layer];
        _outerRing.fillColor = [UIColor colorWithRed:0.055 green:0.063 blue:0.095 alpha:0.46].CGColor;
        _outerRing.strokeColor = gold_rim(0.75).CGColor;
        _outerRing.lineWidth = 1.6;
        [self.layer addSublayer:_outerRing];

        _tickRing = [CAShapeLayer layer];
        _tickRing.fillColor = UIColor.clearColor.CGColor;
        _tickRing.strokeColor = crimson_rim(0.65).CGColor;
        _tickRing.lineWidth = 1.3;
        [self.layer addSublayer:_tickRing];

        _knobOuter = [CAShapeLayer layer];
        _knobOuter.fillColor = [UIColor colorWithRed:0.12 green:0.07 blue:0.08 alpha:0.78].CGColor;
        _knobOuter.strokeColor = gold_rim(0.95).CGColor;
        _knobOuter.lineWidth = 1.8;
        [self.layer addSublayer:_knobOuter];

        _knobInner = [CAShapeLayer layer];
        _knobInner.fillColor = [UIColor colorWithRed:0.88 green:0.23 blue:0.18 alpha:0.22].CGColor;
        _knobInner.strokeColor = crimson_rim(0.88).CGColor;
        _knobInner.lineWidth = 1.3;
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

    const CGFloat cx = b.size.width * 0.5, cy = b.size.height * 0.5;
    const CGFloat rOuter = MIN(cx, cy) - 2.0, rInner = rOuter - 6.0;
    UIBezierPath* ticks = [UIBezierPath bezierPath];
    for (int k = 0; k < 8; ++k) {
        const CGFloat ang = (CGFloat)k * (CGFloat)M_PI_4;
        const CGFloat cs = cos(ang), sn = sin(ang);
        [ticks moveToPoint:CGPointMake(cx + rInner * cs, cy + rInner * sn)];
        [ticks addLineToPoint:CGPointMake(cx + rOuter * cs, cy + rOuter * sn)];
    }
    _tickRing.frame = b;
    _tickRing.path = ticks.CGPath;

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

enum { kTouchGroupCount = 12 };

static NSArray<NSString*>* touch_group_keys(void)
{
    static NSArray<NSString*>* keys;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        keys = @[
            @"leftStick", @"dpad", @"rightStick", @"faceCluster",
            @"l2", @"l1", @"l3", @"r2", @"r1", @"r3", @"select", @"start"
        ];
    });
    return keys;
}

@implementation BakuganTouchOverlay {
    UIView* _gamepadContainer;
    UIView* _faceCluster;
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

    UIView* _editShield;
    CAShapeLayer* _selectionLayer;
    UIView* _editToolbar;
    UILabel* _editScaleLabel;
    UITouch* _dragTouch;
    CGPoint _dragLastPt;
    CGPoint _pinchBaseScale;
    NSInteger _selectedGroup;
    CGFloat _groupDx[kTouchGroupCount];
    CGFloat _groupDy[kTouchGroupCount];
    CGFloat _groupScale[kTouchGroupCount];
}

+ (void)resetSavedLayout
{
    [NSUserDefaults.standardUserDefaults removeObjectForKey:kTouchLayoutPrefKey];
}

- (void)reloadSavedLayout
{
    for (int i = 0; i < kTouchGroupCount; ++i) {
        _groupDx[i] = 0.0;
        _groupDy[i] = 0.0;
        _groupScale[i] = 1.0;
    }
    NSDictionary* saved = [NSUserDefaults.standardUserDefaults dictionaryForKey:kTouchLayoutPrefKey];
    if ([saved isKindOfClass:NSDictionary.class]) {
        NSArray<NSString*>* keys = touch_group_keys();
        for (NSUInteger i = 0; i < kTouchGroupCount; ++i) {
            NSDictionary* entry = saved[keys[i]];
            if (![entry isKindOfClass:NSDictionary.class])
                continue;
            id dx = entry[@"dx"], dy = entry[@"dy"], sc = entry[@"scale"];
            if ([dx respondsToSelector:@selector(doubleValue)])
                _groupDx[i] = MAX(-0.85, MIN(0.85, [dx doubleValue]));
            if ([dy respondsToSelector:@selector(doubleValue)])
                _groupDy[i] = MAX(-0.85, MIN(0.85, [dy doubleValue]));
            if ([sc respondsToSelector:@selector(doubleValue)])
                _groupScale[i] = MAX(0.65, MIN(1.65, [sc doubleValue]));
        }
    }
    [self setNeedsLayout];
    [self layoutIfNeeded];
}

- (void)persistLayout
{
    NSArray<NSString*>* keys = touch_group_keys();
    NSMutableDictionary* out = [NSMutableDictionary dictionaryWithCapacity:kTouchGroupCount];
    for (int i = 0; i < kTouchGroupCount; ++i) {
        if (fabs(_groupDx[i]) < 0.001 && fabs(_groupDy[i]) < 0.001 && fabs(_groupScale[i] - 1.0) < 0.01)
            continue;
        out[keys[i]] = @{
            @"dx" : @(_groupDx[i]),
            @"dy" : @(_groupDy[i]),
            @"scale" : @(_groupScale[i]),
        };
    }
    if (out.count)
        [NSUserDefaults.standardUserDefaults setObject:out forKey:kTouchLayoutPrefKey];
    else
        [NSUserDefaults.standardUserDefaults removeObjectForKey:kTouchLayoutPrefKey];
}

- (NSArray<UIView*>*)groupViews
{
    return @[
        _leftStick, _dpad, _rightStick, _faceCluster,
        _l2Button, _l1Button, _l3Button, _r2Button, _r1Button, _r3Button, _selectButton, _startButton
    ];
}

- (instancetype)initWithFrame:(CGRect)frame
{
    if ((self = [super initWithFrame:frame])) {
        self.backgroundColor = UIColor.clearColor;
        self.multipleTouchEnabled = YES;
        _controlsVisible = YES;
        _controlsOpacity = 0.85;
        _fpsHidden = YES;
        _selectedGroup = 3; // faceCluster by default when editing starts
        for (int i = 0; i < kTouchGroupCount; ++i)
            _groupScale[i] = 1.0;

        _gamepadContainer = [[UIView alloc] initWithFrame:self.bounds];
        _gamepadContainer.backgroundColor = UIColor.clearColor;
        _gamepadContainer.multipleTouchEnabled = YES;
        _gamepadContainer.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
        [self addSubview:_gamepadContainer];

        _faceCluster = [UIView new];
        _faceCluster.backgroundColor = UIColor.clearColor;
        _faceCluster.multipleTouchEnabled = YES;
        [_gamepadContainer addSubview:_faceCluster];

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

        _l2Button = [self makeButtonWithTitle:@"L2" mask:CELL_PAD_CTRL_L2 pill:NO corner:1 glyph:BakuganGlyphNone inParent:_gamepadContainer];
        _l1Button = [self makeButtonWithTitle:@"L1" mask:CELL_PAD_CTRL_L1 pill:YES corner:0 glyph:BakuganGlyphNone inParent:_gamepadContainer];
        _l3Button = [self makeButtonWithTitle:@"L3" mask:CELL_PAD_CTRL_L3 pill:NO corner:0 glyph:BakuganGlyphReticle inParent:_gamepadContainer];
        _r2Button = [self makeButtonWithTitle:@"R2" mask:CELL_PAD_CTRL_R2 pill:NO corner:2 glyph:BakuganGlyphNone inParent:_gamepadContainer];
        _r1Button = [self makeButtonWithTitle:@"R1" mask:CELL_PAD_CTRL_R1 pill:YES corner:0 glyph:BakuganGlyphNone inParent:_gamepadContainer];
        _r3Button = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_R3 pill:NO corner:0 glyph:BakuganGlyphBakugan inParent:_gamepadContainer];
        _selectButton = [self makeButtonWithTitle:@"−" mask:CELL_PAD_CTRL_SELECT pill:YES corner:0 glyph:BakuganGlyphNone inParent:_gamepadContainer];
        _startButton = [self makeButtonWithTitle:@"+" mask:CELL_PAD_CTRL_START pill:YES corner:0 glyph:BakuganGlyphNone inParent:_gamepadContainer];

        _gearButton = [BakuganPadButton new];
        _gearButton.gearStyle = YES;
        _gearButton.tapBlock = ^(UIView* sender) {
            typeof(self) s = weakSelf;
            if (s && s.onGearTapped)
                s.onGearTapped(sender);
        };
        [self addSubview:_gearButton];

        _fpsLabel = [UILabel new];
        _fpsLabel.font = [UIFont monospacedDigitSystemFontOfSize:12 weight:UIFontWeightBold];
        _fpsLabel.textAlignment = NSTextAlignmentCenter;
        _fpsLabel.textColor = [UIColor colorWithRed:0.98 green:0.93 blue:0.80 alpha:0.98];
        _fpsLabel.backgroundColor = [UIColor colorWithRed:0.06 green:0.07 blue:0.11 alpha:0.74];
        _fpsLabel.layer.cornerRadius = 11.0;
        _fpsLabel.layer.masksToBounds = YES;
        _fpsLabel.layer.borderWidth = 1.0;
        _fpsLabel.layer.borderColor = gold_rim(0.55).CGColor;
        _fpsLabel.text = @"0 fps";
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

        _triButton = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_TRIANGLE pill:NO corner:0 glyph:BakuganGlyphTriangle inParent:_faceCluster];
        _sqButton = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_SQUARE pill:NO corner:0 glyph:BakuganGlyphSquare inParent:_faceCluster];
        _cirButton = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_CIRCLE pill:NO corner:0 glyph:BakuganGlyphCircle inParent:_faceCluster];
        _crossButton = [self makeButtonWithTitle:nil mask:CELL_PAD_CTRL_CROSS pill:NO corner:0 glyph:BakuganGlyphCross inParent:_faceCluster];

        [self buildEditOverlay];
        [self reloadSavedLayout];
        _gamepadContainer.alpha = _controlsOpacity;
    }
    return self;
}

- (UIButton*)makeToolbarButton:(NSString*)title accent:(BOOL)accent action:(SEL)sel
{
    UIButton* b = [UIButton buttonWithType:UIButtonTypeSystem];
    [b setTitle:title forState:UIControlStateNormal];
    b.titleLabel.font = [UIFont systemFontOfSize:13 weight:UIFontWeightSemibold];
    [b setTitleColor:UIColor.whiteColor forState:UIControlStateNormal];
    b.backgroundColor = accent ? crimson_rim(0.92) : [UIColor colorWithWhite:0.18 alpha:0.95];
    b.layer.cornerRadius = 8.0;
    b.layer.borderWidth = 1.0;
    b.layer.borderColor = gold_rim(accent ? 0.9 : 0.45).CGColor;
    b.contentEdgeInsets = UIEdgeInsetsMake(6, 10, 6, 10);
    [b addTarget:self action:sel forControlEvents:UIControlEventTouchUpInside];
    return b;
}

- (void)buildEditOverlay
{
    const BOOL es = touch_ui_is_spanish();
    _editShield = [[UIView alloc] initWithFrame:self.bounds];
    _editShield.backgroundColor = [UIColor colorWithWhite:0.0 alpha:0.22];
    _editShield.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    _editShield.hidden = YES;

    UIPinchGestureRecognizer* pinch = [[UIPinchGestureRecognizer alloc]
        initWithTarget:self action:@selector(onEditPinch:)];
    pinch.cancelsTouchesInView = NO;
    [_editShield addGestureRecognizer:pinch];

    _selectionLayer = [CAShapeLayer layer];
    _selectionLayer.fillColor = [gold_rim(0.10) CGColor];
    _selectionLayer.strokeColor = gold_rim(0.95).CGColor;
    _selectionLayer.lineWidth = 2.0;
    _selectionLayer.lineDashPattern = @[@6, @4];
    [_editShield.layer addSublayer:_selectionLayer];
    [self addSubview:_editShield];

    _editToolbar = [UIView new];
    _editToolbar.backgroundColor = [UIColor colorWithRed:0.07 green:0.08 blue:0.12 alpha:0.94];
    _editToolbar.layer.cornerRadius = 14.0;
    _editToolbar.layer.borderWidth = 1.2;
    _editToolbar.layer.borderColor = gold_rim(0.8).CGColor;
    _editToolbar.hidden = YES;

    UIButton* minusBtn = [self makeToolbarButton:@"−" accent:NO action:@selector(onShrinkTapped)];
    UIButton* plusBtn = [self makeToolbarButton:@"+" accent:NO action:@selector(onGrowTapped)];
    _editScaleLabel = [UILabel new];
    _editScaleLabel.font = [UIFont monospacedDigitSystemFontOfSize:13 weight:UIFontWeightBold];
    _editScaleLabel.textColor = [UIColor colorWithRed:0.98 green:0.92 blue:0.78 alpha:1.0];
    _editScaleLabel.textAlignment = NSTextAlignmentCenter;
    _editScaleLabel.text = @"100%";
    [_editScaleLabel setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];

    UIButton* resetBtn = [self makeToolbarButton:(es ? @"Restablecer" : @"Reset Default")
                                          accent:NO action:@selector(onResetLayoutTapped)];
    UIButton* doneBtn = [self makeToolbarButton:(es ? @"Listo" : @"Done")
                                         accent:YES action:@selector(onDoneLayoutTapped)];

    UIStackView* row = [[UIStackView alloc] initWithArrangedSubviews:@[
        minusBtn, _editScaleLabel, plusBtn, resetBtn, doneBtn
    ]];
    row.axis = UILayoutConstraintAxisHorizontal;
    row.alignment = UIStackViewAlignmentCenter;
    row.spacing = 8;
    row.translatesAutoresizingMaskIntoConstraints = NO;
    [_editToolbar addSubview:row];
    [NSLayoutConstraint activateConstraints:@[
        [row.topAnchor constraintEqualToAnchor:_editToolbar.topAnchor constant:8],
        [row.bottomAnchor constraintEqualToAnchor:_editToolbar.bottomAnchor constant:-8],
        [row.leadingAnchor constraintEqualToAnchor:_editToolbar.leadingAnchor constant:10],
        [row.trailingAnchor constraintEqualToAnchor:_editToolbar.trailingAnchor constant:-10],
    ]];
    [self addSubview:_editToolbar];
}

- (void)updateSelectionVisual
{
    if (!_editMode || _selectedGroup < 0 || _selectedGroup >= kTouchGroupCount) {
        _selectionLayer.path = NULL;
        return;
    }
    NSArray<UIView*>* views = [self groupViews];
    UIView* v = views[_selectedGroup];
    CGRect r = [_editShield convertRect:v.bounds fromView:v];
    _selectionLayer.frame = _editShield.bounds;
    _selectionLayer.path = [UIBezierPath bezierPathWithRoundedRect:CGRectInset(r, -5, -5)
                                                      cornerRadius:12.0].CGPath;
    _editScaleLabel.text = [NSString stringWithFormat:@"%ld%%", lround(_groupScale[_selectedGroup] * 100.0)];
}

- (void)onShrinkTapped
{
    if (_selectedGroup < 0 || _selectedGroup >= kTouchGroupCount)
        return;
    _groupScale[_selectedGroup] = MAX(0.65, _groupScale[_selectedGroup] - 0.10);
    [self setNeedsLayout];
    [self layoutIfNeeded];
}

- (void)onGrowTapped
{
    if (_selectedGroup < 0 || _selectedGroup >= kTouchGroupCount)
        return;
    _groupScale[_selectedGroup] = MIN(1.65, _groupScale[_selectedGroup] + 0.10);
    [self setNeedsLayout];
    [self layoutIfNeeded];
}

- (void)onResetLayoutTapped
{
    [BakuganTouchOverlay resetSavedLayout];
    [self reloadSavedLayout];
}

- (void)onDoneLayoutTapped
{
    [self persistLayout];
    self.editMode = NO;
    if (self.onEditFinished)
        self.onEditFinished();
}

- (void)onEditPinch:(UIPinchGestureRecognizer*)gr
{
    if (!_editMode || _selectedGroup < 0 || _selectedGroup >= kTouchGroupCount)
        return;
    if (gr.state == UIGestureRecognizerStateBegan) {
        _pinchBaseScale.x = _groupScale[_selectedGroup];
    } else if (gr.state == UIGestureRecognizerStateChanged) {
        _groupScale[_selectedGroup] = MAX(0.65, MIN(1.65, _pinchBaseScale.x * gr.scale));
        [self setNeedsLayout];
        [self layoutIfNeeded];
    }
}

- (BakuganPadButton*)makeButtonWithTitle:(NSString*)title
                                    mask:(uint16_t)mask
                                    pill:(BOOL)pill
                                  corner:(NSInteger)corner
                                   glyph:(BakuganGlyphKind)glyph
                                inParent:(UIView*)parent
{
    BakuganPadButton* b = [BakuganPadButton new];
    b.mask = mask;
    b.labelText = title;
    b.pillShape = pill;
    b.cornerVariant = corner;
    b.glyph = glyph;
    [parent addSubview:b];
    return b;
}

- (NSInteger)groupIndexAtEditPoint:(CGPoint)pt
{
    NSArray<UIView*>* views = [self groupViews];
    NSInteger best = -1;
    CGFloat bestDist = 1e9;
    for (NSInteger i = 0; i < kTouchGroupCount; ++i) {
        UIView* v = views[i];
        CGPoint local = [v convertPoint:pt fromView:_editShield];
        if (CGRectContainsPoint(CGRectInset(v.bounds, -12, -12), local)) {
            CGFloat d = hypot(local.x - CGRectGetMidX(v.bounds), local.y - CGRectGetMidY(v.bounds));
            if (d < bestDist) {
                bestDist = d;
                best = i;
            }
        }
    }
    return best;
}

- (void)touchesBegan:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    if (!_editMode) {
        [super touchesBegan:touches withEvent:event];
        return;
    }
    (void)event;
    if (touches.count > 1 || _dragTouch)
        return;
    UITouch* t = touches.anyObject;
    CGPoint pt = [t locationInView:_editShield];
    if (CGRectContainsPoint(_editToolbar.frame, [t locationInView:self]))
        return;
    NSInteger hit = [self groupIndexAtEditPoint:pt];
    if (hit >= 0) {
        _selectedGroup = hit;
        _dragTouch = t;
        _dragLastPt = pt;
        [self updateSelectionVisual];
    }
}

- (void)touchesMoved:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    if (!_editMode) {
        [super touchesMoved:touches withEvent:event];
        return;
    }
    (void)event;
    if (_dragTouch && [touches containsObject:_dragTouch] &&
        _selectedGroup >= 0 && _selectedGroup < kTouchGroupCount) {
        CGPoint pt = [_dragTouch locationInView:_editShield];
        const CGSize sz = self.bounds.size;
        if (sz.width > 1.0 && sz.height > 1.0) {
            _groupDx[_selectedGroup] = MAX(-0.85, MIN(0.85,
                _groupDx[_selectedGroup] + (pt.x - _dragLastPt.x) / sz.width));
            _groupDy[_selectedGroup] = MAX(-0.85, MIN(0.85,
                _groupDy[_selectedGroup] + (pt.y - _dragLastPt.y) / sz.height));
        }
        _dragLastPt = pt;
        [self setNeedsLayout];
        [self layoutIfNeeded];
    }
}

- (void)touchesEnded:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    if (!_editMode) {
        [super touchesEnded:touches withEvent:event];
        return;
    }
    (void)event;
    if (_dragTouch && [touches containsObject:_dragTouch])
        _dragTouch = nil;
}

- (void)touchesCancelled:(NSSet<UITouch*>*)touches withEvent:(UIEvent*)event
{
    if (!_editMode) {
        [super touchesCancelled:touches withEvent:event];
        return;
    }
    (void)event;
    if (_dragTouch && [touches containsObject:_dragTouch])
        _dragTouch = nil;
}

- (UIView*)hitTest:(CGPoint)point withEvent:(UIEvent*)event
{
    if (_editMode) {
        UIView* hit = [super hitTest:point withEvent:event];
        if (hit && [hit isDescendantOfView:_editToolbar])
            return hit;
        return _editShield;
    }
    UIView* hit = [super hitTest:point withEvent:event];
    if (hit == self || hit == _gamepadContainer || hit == _faceCluster)
        return nil;
    return hit;
}

- (void)syncContainerVisibility
{
    if (_editMode) {
        [self resetAllInputs];
        _gamepadContainer.hidden = NO;
        _gamepadContainer.alpha = MAX(0.92, _controlsOpacity);
        _gearButton.hidden = YES;
        _fpsLabel.hidden = YES;
        _editShield.hidden = NO;
        _editToolbar.hidden = NO;
        return;
    }
    _dragTouch = nil;
    _editShield.hidden = YES;
    _editToolbar.hidden = YES;
    _gearButton.hidden = NO;
    _fpsLabel.hidden = _fpsHidden;
    const BOOL show = _controlsVisible && !_autoHiddenByController;
    _gamepadContainer.hidden = !show;
    _gamepadContainer.alpha = _controlsOpacity;
    if (!show)
        [self resetAllInputs];
}

- (void)setEditMode:(BOOL)editMode
{
    _editMode = editMode;
    [self syncContainerVisibility];
    [self setNeedsLayout];
    [self layoutIfNeeded];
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
    if (!_editMode)
        _gamepadContainer.alpha = _controlsOpacity;
}

- (void)setFpsHidden:(BOOL)fpsHidden
{
    _fpsHidden = fpsHidden;
    if (!_editMode)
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
    NSArray<UIView*>* containers = @[_gamepadContainer, _faceCluster];
    for (UIView* c in containers) {
        for (UIView* v in c.subviews) {
            if ([v isKindOfClass:BakuganPadButton.class]) {
                BakuganPadButton* b = (BakuganPadButton*)v;
                if (b.pressed) {
                    b.pressed = NO;
                    [b updateVisualState];
                }
            }
        }
    }
    bakugan_ios_touch_reset();
}

- (void)applyGroup:(UIView*)view index:(int)idx baseFrame:(CGRect)base bounds:(CGRect)b
{
    view.transform = CGAffineTransformIdentity;
    const CGFloat sc = _groupScale[idx];
    CGFloat cx = CGRectGetMidX(base) + _groupDx[idx] * b.size.width;
    CGFloat cy = CGRectGetMidY(base) + _groupDy[idx] * b.size.height;
    const CGFloat hw = base.size.width * sc * 0.5;
    const CGFloat hh = base.size.height * sc * 0.5;
    cx = MAX(hw + 4.0, MIN(b.size.width - hw - 4.0, cx));
    cy = MAX(hh + 4.0, MIN(b.size.height - hh - 4.0, cy));
    view.frame = CGRectMake(cx - base.size.width * 0.5, cy - base.size.height * 0.5,
                            base.size.width, base.size.height);
    if (fabs(sc - 1.0) > 0.005)
        view.transform = CGAffineTransformMakeScale(sc, sc);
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

    CGRect l2F = CGRectMake(leftX, topY, shW, shH);
    CGRect l1F = CGRectMake(leftX, topY + shH + gap, shW, l1H);
    CGRect l3F = CGRectMake(leftX + shW + gap, topY + (shH - r3Sz) * 0.5, r3Sz, r3Sz);
    _fpsLabel.frame = CGRectMake(CGRectGetMaxX(l3F) + 12.0, topY + 6.0, 96.0, 22.0);

    CGRect r2F = CGRectMake(rightX - shW, topY, shW, shH);
    CGRect r1F = CGRectMake(rightX - shW, topY + shH + gap, shW, l1H);
    CGRect r3F = CGRectMake(r2F.origin.x - gap - r3Sz, topY + (shH - r3Sz) * 0.5, r3Sz, r3Sz);

    // Top center: Select / Gear / Start
    const CGFloat cx = b.size.width * 0.5;
    const CGFloat pillW = 48.0 * s;
    const CGFloat pillH = 28.0 * s;
    const CGFloat gearSz = 30.0 * s;
    _gearButton.frame = CGRectMake(cx - gearSz * 0.5, topY + (shH - gearSz) * 0.25, gearSz, gearSz);
    CGRect selF = CGRectMake(_gearButton.frame.origin.x - gap - pillW,
                             CGRectGetMidY(_gearButton.frame) - pillH * 0.5, pillW, pillH);
    CGRect staF = CGRectMake(CGRectGetMaxX(_gearButton.frame) + gap,
                             CGRectGetMidY(_gearButton.frame) - pillH * 0.5, pillW, pillH);

    // Bottom left: Left analog stick + D-pad
    const CGFloat stickSz = 132.0 * s;
    const CGFloat dpadSz = 110.0 * s;
    const CGFloat stickY = botY - stickSz;
    CGRect lsF = CGRectMake(leftX, stickY, stickSz, stickSz);
    CGRect dpF = CGRectMake(CGRectGetMaxX(lsF) + 18.0 * s,
                            CGRectGetMidY(lsF) - dpadSz * 0.5, dpadSz, dpadSz);

    // Bottom right: PlayStation face diamond cluster + Right analog stick inside
    const CGFloat faceSz = 48.0 * s;
    const CGFloat step = 44.0 * s;
    const CGFloat clusterSz = step * 2.0 + faceSz;
    CGRect fcF = CGRectMake(rightX - clusterSz, botY - clusterSz, clusterSz, clusterSz);
    const CGFloat fcMid = clusterSz * 0.5;
    _triButton.frame   = CGRectMake(fcMid - faceSz * 0.5, fcMid - step - faceSz * 0.5, faceSz, faceSz);
    _crossButton.frame = CGRectMake(fcMid - faceSz * 0.5, fcMid + step - faceSz * 0.5, faceSz, faceSz);
    _sqButton.frame    = CGRectMake(fcMid - step - faceSz * 0.5, fcMid - faceSz * 0.5, faceSz, faceSz);
    _cirButton.frame   = CGRectMake(fcMid + step - faceSz * 0.5, fcMid - faceSz * 0.5, faceSz, faceSz);

    const CGFloat rightStickSz = stickSz * 0.88;
    const CGFloat rightStickX = fcF.origin.x - 18.0 * s - rightStickSz;
    CGRect rsF = CGRectMake(rightStickX, botY - rightStickSz - 4.0 * s, rightStickSz, rightStickSz);

    [self applyGroup:_leftStick index:0 baseFrame:lsF bounds:b];
    [self applyGroup:_dpad index:1 baseFrame:dpF bounds:b];
    [self applyGroup:_rightStick index:2 baseFrame:rsF bounds:b];
    [self applyGroup:_faceCluster index:3 baseFrame:fcF bounds:b];
    [self applyGroup:_l2Button index:4 baseFrame:l2F bounds:b];
    [self applyGroup:_l1Button index:5 baseFrame:l1F bounds:b];
    [self applyGroup:_l3Button index:6 baseFrame:l3F bounds:b];
    [self applyGroup:_r2Button index:7 baseFrame:r2F bounds:b];
    [self applyGroup:_r1Button index:8 baseFrame:r1F bounds:b];
    [self applyGroup:_r3Button index:9 baseFrame:r3F bounds:b];
    [self applyGroup:_selectButton index:10 baseFrame:selF bounds:b];
    [self applyGroup:_startButton index:11 baseFrame:staF bounds:b];

    if (_editToolbar) {
        const CGSize tbSz = [_editToolbar systemLayoutSizeFittingSize:UILayoutFittingCompressedSize];
        const CGFloat tbW = MIN(b.size.width - 24.0, MAX(280.0, tbSz.width));
        _editToolbar.frame = CGRectMake((b.size.width - tbW) * 0.5, topY + 2.0, tbW, MAX(40.0, tbSz.height));
    }
    [self updateSelectionVisual];
}

@end
