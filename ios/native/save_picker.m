#import <UIKit/UIKit.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#import "controller_monitor.h"
#include "cellSaveData.h"
#include "ios_romfs.h"

static __weak UIViewController* presenter;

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

static UIImage* load_romfs_disc_icon(void)
{
    if (!bakugan_ios_romfs_is_mounted())
        return nil;
    uint8_t* buf = NULL;
    size_t sz = 0;
    if (bakugan_ios_romfs_read_all("PS3_GAME/ICON0.PNG", &buf, &sz) != 0 || !buf || !sz) {
        free(buf);
        return nil;
    }
    NSData* data = [NSData dataWithBytesNoCopy:buf length:sz freeWhenDone:YES];
    return [UIImage imageWithData:data];
}

@interface BakuganSaveSlotModel : NSObject
@property(nonatomic, copy) NSString* dirName;
@property(nonatomic, copy) NSString* titleText;
@property(nonatomic, copy) NSString* subText;
@property(nonatomic, copy) NSString* metaLine;
@property(nonatomic, copy) NSString* badge;
@property(nonatomic, copy) NSString* playTime;
@property(nonatomic, copy) NSString* dateText;
@property(nonatomic, copy) NSString* sizeText;
@property(nonatomic, copy) NSString* iconPath;
@property(nonatomic) BOOL isNewSlot;
@end

@implementation BakuganSaveSlotModel
@end

static NSString* trim_str(NSString* s)
{
    return [s stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
}

static NSString* safe_str(const char* value, size_t capacity)
{
    if (!value || !capacity)
        return @"";
    size_t len = strnlen(value, capacity);
    if (!len)
        return @"";
    return trim_str([[NSString alloc] initWithBytes:value length:len encoding:NSUTF8StringEncoding] ?: @"");
}

static NSString* format_mtime(s64 mtime)
{
    if (mtime <= 0)
        return L(@"Unknown date", @"Fecha desconocida");
    time_t t = (time_t)mtime;
    struct tm tmv;
    if (localtime_r(&t, &tmv) == NULL)
        return L(@"Unknown date", @"Fecha desconocida");
    return [NSString stringWithFormat:@"%04d-%02d-%02d  %02d:%02d",
            tmv.tm_year + 1900, tmv.tm_mon + 1, tmv.tm_mday, tmv.tm_hour, tmv.tm_min];
}

static BOOL is_play_time(NSString* s)
{
    NSArray<NSString*>* parts = [s componentsSeparatedByString:@":"];
    if (parts.count != 3 || !parts[0].length || parts[1].length != 2 || parts[2].length != 2)
        return NO;
    NSCharacterSet* nonDigits = NSCharacterSet.decimalDigitCharacterSet.invertedSet;
    for (NSString* p in parts) {
        if ([p rangeOfCharacterFromSet:nonDigits].location != NSNotFound)
            return NO;
    }
    return parts[1].integerValue < 60 && parts[2].integerValue < 60;
}

static BakuganSaveSlotModel* build_slot_model(const CellSaveDataSlotInfo* info, int index)
{
    static const struct { const char* time_label; const char* code; } kLocales[] = {
        {"Play Time",       "EN"},
        {"Spielzeit",       "DE"},
        {"Temps de jeu",    "FR"},
        {"Tiempo de juego", "ES"},
        {"Tempo di gioco",  "IT"},
        {"Gespeeld",        "NL"},
        {"Speltid",         "SV"},
    };
    static const char* kNameLabels[] = {"Name", "Nom", "Nombre", "Nome", "Naam", "Namn"};

    NSString* dir = safe_str(info->dirName, sizeof info->dirName);
    NSArray<NSString*>* parts = [dir componentsSeparatedByString:@"-"];
    NSString* slotNum = [NSString stringWithFormat:@"%02d", index + 1];
    if (parts.count > 1 && parts.lastObject.length > 0 &&
        [parts.lastObject rangeOfCharacterFromSet:NSCharacterSet.decimalDigitCharacterSet.invertedSet].location == NSNotFound) {
        slotNum = parts.lastObject.length < 2
            ? [NSString stringWithFormat:@"0%@", parts.lastObject]
            : parts.lastObject;
    }
    NSString* slotLabel = [NSString stringWithFormat:L(@"Slot %@", @"Ranura %@"), slotNum];
    NSString* date = format_mtime(info->mtime);
    NSString* title = safe_str(info->title, sizeof info->title);
    NSString* sub = safe_str(info->subTitle, sizeof info->subTitle);
    NSString* detail = safe_str(info->detail, sizeof info->detail);

    NSString* playerName = @"";
    NSString* playTime = @"";
    NSString* badge = @"";

    for (NSString* rawLine in [detail componentsSeparatedByString:@"\n"]) {
        NSRange colon = [rawLine rangeOfString:@":"];
        if (colon.location == NSNotFound)
            continue;
        NSString* lbl = trim_str([rawLine substringToIndex:colon.location]);
        NSString* val = trim_str([rawLine substringFromIndex:colon.location + 1]);
        if (!playerName.length) {
            for (size_t k = 0; k < sizeof kNameLabels / sizeof kNameLabels[0]; ++k) {
                if ([lbl caseInsensitiveCompare:[NSString stringWithUTF8String:kNameLabels[k]]] == NSOrderedSame) {
                    playerName = val;
                    break;
                }
            }
        }
        if (!badge.length && is_play_time(val)) {
            for (size_t k = 0; k < sizeof kLocales / sizeof kLocales[0]; ++k) {
                if ([lbl caseInsensitiveCompare:[NSString stringWithUTF8String:kLocales[k].time_label]] == NSOrderedSame) {
                    badge = [NSString stringWithUTF8String:kLocales[k].code];
                    playTime = val;
                    break;
                }
            }
        }
    }

    BakuganSaveSlotModel* m = [BakuganSaveSlotModel new];
    m.dirName = dir;
    m.titleText = playerName.length ? playerName : (title.length ? title : slotLabel);
    m.subText = sub;
    m.badge = badge;
    m.playTime = playTime;
    m.dateText = date;
    m.sizeText = info->sizeKB ? [NSString stringWithFormat:@"%u KB", info->sizeKB] : @"";

    NSMutableArray<NSString*>* metaParts = [NSMutableArray new];
    if (playerName.length || title.length)
        [metaParts addObject:slotLabel];
    if (playTime.length)
        [metaParts addObject:playTime];
    [metaParts addObject:date];
    m.metaLine = [metaParts componentsJoinedByString:@"  ·  "];

    NSString* saveRoot = safe_str(info->path, sizeof info->path);
    if (saveRoot.length) {
        NSString* icon = [saveRoot stringByAppendingPathComponent:@"ICON0.PNG"];
        if ([NSFileManager.defaultManager isReadableFileAtPath:icon])
            m.iconPath = icon;
    }
    if (!m.iconPath.length) {
        const char* gdata = getenv("PS3_GAMEDATA_ROOT");
        if (gdata && *gdata) {
            NSString* fallback = [[NSString stringWithUTF8String:gdata]
                stringByAppendingPathComponent:@"PS3_GAME/ICON0.PNG"];
            if ([NSFileManager.defaultManager isReadableFileAtPath:fallback])
                m.iconPath = fallback;
        }
    }
    return m;
}

@interface BakuganSaveSlotCell : UITableViewCell
@property(nonatomic) UIView* cardView;
@property(nonatomic) UILabel* titleLabel;
@property(nonatomic) UILabel* metaLabel;
@property(nonatomic) UILabel* badgeLabel;
- (void)configureWithModel:(BakuganSaveSlotModel*)model selected:(BOOL)selected;
@end

@implementation BakuganSaveSlotCell
- (instancetype)initWithStyle:(UITableViewCellStyle)style reuseIdentifier:(NSString*)reuseIdentifier
{
    self = [super initWithStyle:style reuseIdentifier:reuseIdentifier];
    if (self) {
        self.backgroundColor = UIColor.clearColor;
        self.selectionStyle = UITableViewCellSelectionStyleNone;

        _cardView = [UIView new];
        _cardView.translatesAutoresizingMaskIntoConstraints = NO;
        _cardView.layer.cornerRadius = 10;
        _cardView.layer.borderWidth = 1.5;
        [self.contentView addSubview:_cardView];

        _titleLabel = [UILabel new];
        _titleLabel.translatesAutoresizingMaskIntoConstraints = NO;
        _titleLabel.font = [UIFont systemFontOfSize:17 weight:UIFontWeightSemibold];
        _titleLabel.textColor = [UIColor colorWithRed:1.0 green:0.95 blue:0.91 alpha:1.0];

        _metaLabel = [UILabel new];
        _metaLabel.translatesAutoresizingMaskIntoConstraints = NO;
        _metaLabel.font = [UIFont systemFontOfSize:12.5 weight:UIFontWeightRegular];
        _metaLabel.textColor = [UIColor colorWithRed:0.78 green:0.76 blue:0.74 alpha:1.0];

        _badgeLabel = [UILabel new];
        _badgeLabel.translatesAutoresizingMaskIntoConstraints = NO;
        _badgeLabel.font = [UIFont systemFontOfSize:11 weight:UIFontWeightBold];
        _badgeLabel.textAlignment = NSTextAlignmentCenter;
        _badgeLabel.textColor = [UIColor colorWithRed:0.91 green:0.83 blue:0.65 alpha:1.0];
        _badgeLabel.backgroundColor = [UIColor colorWithRed:0.18 green:0.15 blue:0.17 alpha:0.95];
        _badgeLabel.layer.cornerRadius = 6;
        _badgeLabel.layer.masksToBounds = YES;
        _badgeLabel.layer.borderWidth = 1.0;
        _badgeLabel.layer.borderColor = [UIColor colorWithRed:0.57 green:0.51 blue:0.35 alpha:0.75].CGColor;

        [_cardView addSubview:_titleLabel];
        [_cardView addSubview:_metaLabel];
        [_cardView addSubview:_badgeLabel];

        [NSLayoutConstraint activateConstraints:@[
            [_cardView.leadingAnchor constraintEqualToAnchor:self.contentView.leadingAnchor],
            [_cardView.trailingAnchor constraintEqualToAnchor:self.contentView.trailingAnchor],
            [_cardView.topAnchor constraintEqualToAnchor:self.contentView.topAnchor constant:4],
            [_cardView.bottomAnchor constraintEqualToAnchor:self.contentView.bottomAnchor constant:-4],

            [_titleLabel.leadingAnchor constraintEqualToAnchor:_cardView.leadingAnchor constant:14],
            [_titleLabel.topAnchor constraintEqualToAnchor:_cardView.topAnchor constant:10],
            [_titleLabel.trailingAnchor constraintLessThanOrEqualToAnchor:_badgeLabel.leadingAnchor constant:-8],

            [_badgeLabel.trailingAnchor constraintEqualToAnchor:_cardView.trailingAnchor constant:-12],
            [_badgeLabel.topAnchor constraintEqualToAnchor:_cardView.topAnchor constant:10],
            [_badgeLabel.widthAnchor constraintEqualToConstant:36],
            [_badgeLabel.heightAnchor constraintEqualToConstant:20],

            [_metaLabel.leadingAnchor constraintEqualToAnchor:_cardView.leadingAnchor constant:14],
            [_metaLabel.trailingAnchor constraintEqualToAnchor:_cardView.trailingAnchor constant:-14],
            [_metaLabel.topAnchor constraintEqualToAnchor:_titleLabel.bottomAnchor constant:4],
            [_metaLabel.bottomAnchor constraintEqualToAnchor:_cardView.bottomAnchor constant:-10],
        ]];
    }
    return self;
}

- (void)configureWithModel:(BakuganSaveSlotModel*)model selected:(BOOL)selected
{
    self.titleLabel.text = model.titleText;
    self.metaLabel.text = model.metaLine;
    self.badgeLabel.hidden = (model.badge.length == 0);
    self.badgeLabel.text = model.badge;
    if (selected) {
        self.cardView.backgroundColor = [UIColor colorWithRed:0.36 green:0.11 blue:0.18 alpha:0.96];
        self.cardView.layer.borderColor = [UIColor colorWithRed:0.86 green:0.70 blue:0.38 alpha:1.0].CGColor;
    } else {
        self.cardView.backgroundColor = [UIColor colorWithRed:0.12 green:0.12 blue:0.16 alpha:0.92];
        self.cardView.layer.borderColor = [UIColor colorWithWhite:1.0 alpha:0.08].CGColor;
    }
}
@end

@interface BakuganSavePickerController : UIViewController <UITableViewDataSource, UITableViewDelegate>
@property(nonatomic) BOOL isSave;
@property(nonatomic, copy) NSArray<BakuganSaveSlotModel*>* models;
@property(nonatomic) NSInteger selectedIndex;
@property(nonatomic, copy) void (^completion)(NSString* dirName);

@property(nonatomic) UILabel* counterLabel;
@property(nonatomic) UITableView* tableView;
@property(nonatomic) UIImageView* previewImageView;
@property(nonatomic) UILabel* previewTitleLabel;
@property(nonatomic) UILabel* previewDetailsLabel;
@property(nonatomic) UIButton* confirmButton;
@property(nonatomic) NSTimer* padTimer;
@property(nonatomic) uint16_t prevButtons;
@property(nonatomic) BOOL prevStickUp;
@property(nonatomic) BOOL prevStickDown;
@end

@implementation BakuganSavePickerController

- (void)viewDidLoad
{
    [super viewDidLoad];
    self.view.backgroundColor = [UIColor colorWithRed:0.04 green:0.045 blue:0.07 alpha:0.86];

    UIView* panel = [UIView new];
    panel.translatesAutoresizingMaskIntoConstraints = NO;
    panel.backgroundColor = [UIColor colorWithRed:0.10 green:0.09 blue:0.125 alpha:0.98];
    panel.layer.cornerRadius = 16;
    panel.layer.borderWidth = 1.6;
    panel.layer.borderColor = [UIColor colorWithRed:0.71 green:0.51 blue:0.25 alpha:0.75].CGColor;
    [self.view addSubview:panel];

    UILabel* title = [UILabel new];
    title.translatesAutoresizingMaskIntoConstraints = NO;
    title.text = self.isSave ? L(@"SAVE GAME", @"GUARDAR PARTIDA") : L(@"LOAD GAME", @"CARGAR PARTIDA");
    title.font = [UIFont systemFontOfSize:24 weight:UIFontWeightBold];
    title.textColor = [UIColor colorWithRed:1.0 green:0.96 blue:0.92 alpha:1.0];

    UILabel* subtitle = [UILabel new];
    subtitle.translatesAutoresizingMaskIntoConstraints = NO;
    subtitle.text = @"Bakugan: Battle Brawlers";
    subtitle.font = [UIFont systemFontOfSize:13 weight:UIFontWeightMedium];
    subtitle.textColor = [UIColor colorWithRed:0.76 green:0.74 blue:0.72 alpha:1.0];

    self.counterLabel = [UILabel new];
    self.counterLabel.translatesAutoresizingMaskIntoConstraints = NO;
    self.counterLabel.font = [UIFont monospacedDigitSystemFontOfSize:15 weight:UIFontWeightBold];
    self.counterLabel.textColor = [UIColor colorWithRed:0.86 green:0.70 blue:0.38 alpha:1.0];
    self.counterLabel.textAlignment = NSTextAlignmentRight;

    UIView* rule = [UIView new];
    rule.translatesAutoresizingMaskIntoConstraints = NO;
    rule.backgroundColor = [UIColor colorWithRed:0.54 green:0.49 blue:0.30 alpha:0.55];

    self.tableView = [[UITableView alloc] initWithFrame:CGRectZero style:UITableViewStylePlain];
    self.tableView.translatesAutoresizingMaskIntoConstraints = NO;
    self.tableView.backgroundColor = UIColor.clearColor;
    self.tableView.separatorStyle = UITableViewCellSeparatorStyleNone;
    self.tableView.dataSource = self;
    self.tableView.delegate = self;
    [self.tableView registerClass:BakuganSaveSlotCell.class forCellReuseIdentifier:@"slot"];

    UIView* previewBox = [UIView new];
    previewBox.translatesAutoresizingMaskIntoConstraints = NO;
    previewBox.backgroundColor = [UIColor colorWithRed:0.08 green:0.085 blue:0.115 alpha:0.96];
    previewBox.layer.cornerRadius = 12;
    previewBox.layer.borderWidth = 1.0;
    previewBox.layer.borderColor = [UIColor colorWithWhite:1.0 alpha:0.10].CGColor;

    self.previewImageView = [UIImageView new];
    self.previewImageView.translatesAutoresizingMaskIntoConstraints = NO;
    self.previewImageView.contentMode = UIViewContentModeScaleAspectFit;
    self.previewImageView.layer.cornerRadius = 8;
    self.previewImageView.layer.masksToBounds = YES;
    self.previewImageView.backgroundColor = [UIColor colorWithRed:0.05 green:0.055 blue:0.08 alpha:1.0];

    self.previewTitleLabel = [UILabel new];
    self.previewTitleLabel.translatesAutoresizingMaskIntoConstraints = NO;
    self.previewTitleLabel.font = [UIFont systemFontOfSize:16 weight:UIFontWeightBold];
    self.previewTitleLabel.textColor = [UIColor colorWithRed:1.0 green:0.96 blue:0.92 alpha:1.0];
    self.previewTitleLabel.numberOfLines = 2;

    self.previewDetailsLabel = [UILabel new];
    self.previewDetailsLabel.translatesAutoresizingMaskIntoConstraints = NO;
    self.previewDetailsLabel.font = [UIFont systemFontOfSize:12.5 weight:UIFontWeightRegular];
    self.previewDetailsLabel.textColor = [UIColor colorWithRed:0.78 green:0.76 blue:0.74 alpha:1.0];
    self.previewDetailsLabel.numberOfLines = 0;

    [previewBox addSubview:self.previewImageView];
    [previewBox addSubview:self.previewTitleLabel];
    [previewBox addSubview:self.previewDetailsLabel];

    self.confirmButton = [UIButton buttonWithType:UIButtonTypeSystem];
    self.confirmButton.translatesAutoresizingMaskIntoConstraints = NO;
    [self.confirmButton setTitle:(self.isSave ? L(@"Save", @"Guardar") : L(@"Load", @"Cargar")) forState:UIControlStateNormal];
    self.confirmButton.titleLabel.font = [UIFont systemFontOfSize:15 weight:UIFontWeightBold];
    [self.confirmButton setTitleColor:UIColor.whiteColor forState:UIControlStateNormal];
    self.confirmButton.backgroundColor = [UIColor colorWithRed:0.76 green:0.16 blue:0.22 alpha:1.0];
    self.confirmButton.layer.cornerRadius = 10;
    self.confirmButton.layer.borderWidth = 1.0;
    self.confirmButton.layer.borderColor = [UIColor colorWithRed:0.86 green:0.70 blue:0.38 alpha:0.9].CGColor;
    [self.confirmButton addTarget:self action:@selector(onConfirm) forControlEvents:UIControlEventTouchUpInside];

    UIButton* cancelBtn = [UIButton buttonWithType:UIButtonTypeSystem];
    cancelBtn.translatesAutoresizingMaskIntoConstraints = NO;
    [cancelBtn setTitle:L(@"Cancel", @"Cancelar") forState:UIControlStateNormal];
    cancelBtn.titleLabel.font = [UIFont systemFontOfSize:15 weight:UIFontWeightSemibold];
    [cancelBtn setTitleColor:[UIColor colorWithWhite:0.90 alpha:1.0] forState:UIControlStateNormal];
    cancelBtn.backgroundColor = [UIColor colorWithRed:0.16 green:0.17 blue:0.22 alpha:1.0];
    cancelBtn.layer.cornerRadius = 10;
    cancelBtn.layer.borderWidth = 1.0;
    cancelBtn.layer.borderColor = [UIColor colorWithWhite:1.0 alpha:0.16].CGColor;
    [cancelBtn addTarget:self action:@selector(onCancel) forControlEvents:UIControlEventTouchUpInside];

    [panel addSubview:title];
    [panel addSubview:subtitle];
    [panel addSubview:self.counterLabel];
    [panel addSubview:rule];
    [panel addSubview:self.tableView];
    [panel addSubview:previewBox];
    [panel addSubview:self.confirmButton];
    [panel addSubview:cancelBtn];

    UILayoutGuide* safe = self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [panel.centerXAnchor constraintEqualToAnchor:safe.centerXAnchor],
        [panel.centerYAnchor constraintEqualToAnchor:safe.centerYAnchor],
        [panel.widthAnchor constraintLessThanOrEqualToAnchor:safe.widthAnchor multiplier:0.90],
        [panel.heightAnchor constraintLessThanOrEqualToAnchor:safe.heightAnchor multiplier:0.88],
        [panel.widthAnchor constraintEqualToConstant:720],
        [panel.heightAnchor constraintEqualToConstant:430],

        [title.leadingAnchor constraintEqualToAnchor:panel.leadingAnchor constant:24],
        [title.topAnchor constraintEqualToAnchor:panel.topAnchor constant:18],
        [subtitle.leadingAnchor constraintEqualToAnchor:title.leadingAnchor],
        [subtitle.topAnchor constraintEqualToAnchor:title.bottomAnchor constant:2],
        [self.counterLabel.trailingAnchor constraintEqualToAnchor:panel.trailingAnchor constant:-24],
        [self.counterLabel.centerYAnchor constraintEqualToAnchor:subtitle.centerYAnchor],

        [rule.leadingAnchor constraintEqualToAnchor:panel.leadingAnchor constant:24],
        [rule.trailingAnchor constraintEqualToAnchor:panel.trailingAnchor constant:-24],
        [rule.topAnchor constraintEqualToAnchor:subtitle.bottomAnchor constant:10],
        [rule.heightAnchor constraintEqualToConstant:1],

        [self.tableView.leadingAnchor constraintEqualToAnchor:panel.leadingAnchor constant:24],
        [self.tableView.topAnchor constraintEqualToAnchor:rule.bottomAnchor constant:12],
        [self.tableView.bottomAnchor constraintEqualToAnchor:cancelBtn.topAnchor constant:-14],
        [self.tableView.widthAnchor constraintEqualToAnchor:panel.widthAnchor multiplier:0.56],

        [previewBox.leadingAnchor constraintEqualToAnchor:self.tableView.trailingAnchor constant:16],
        [previewBox.trailingAnchor constraintEqualToAnchor:panel.trailingAnchor constant:-24],
        [previewBox.topAnchor constraintEqualToAnchor:self.tableView.topAnchor],
        [previewBox.bottomAnchor constraintEqualToAnchor:self.tableView.bottomAnchor],

        [self.previewImageView.leadingAnchor constraintEqualToAnchor:previewBox.leadingAnchor constant:14],
        [self.previewImageView.trailingAnchor constraintEqualToAnchor:previewBox.trailingAnchor constant:-14],
        [self.previewImageView.topAnchor constraintEqualToAnchor:previewBox.topAnchor constant:14],
        [self.previewImageView.heightAnchor constraintEqualToConstant:110],

        [self.previewTitleLabel.leadingAnchor constraintEqualToAnchor:previewBox.leadingAnchor constant:14],
        [self.previewTitleLabel.trailingAnchor constraintEqualToAnchor:previewBox.trailingAnchor constant:-14],
        [self.previewTitleLabel.topAnchor constraintEqualToAnchor:self.previewImageView.bottomAnchor constant:10],

        [self.previewDetailsLabel.leadingAnchor constraintEqualToAnchor:previewBox.leadingAnchor constant:14],
        [self.previewDetailsLabel.trailingAnchor constraintEqualToAnchor:previewBox.trailingAnchor constant:-14],
        [self.previewDetailsLabel.topAnchor constraintEqualToAnchor:self.previewTitleLabel.bottomAnchor constant:6],

        [cancelBtn.trailingAnchor constraintEqualToAnchor:panel.trailingAnchor constant:-24],
        [cancelBtn.bottomAnchor constraintEqualToAnchor:panel.bottomAnchor constant:-16],
        [cancelBtn.widthAnchor constraintEqualToConstant:118],
        [cancelBtn.heightAnchor constraintEqualToConstant:38],

        [self.confirmButton.trailingAnchor constraintEqualToAnchor:cancelBtn.leadingAnchor constant:-10],
        [self.confirmButton.centerYAnchor constraintEqualToAnchor:cancelBtn.centerYAnchor],
        [self.confirmButton.widthAnchor constraintEqualToConstant:124],
        [self.confirmButton.heightAnchor constraintEqualToConstant:38],
    ]];

    if (!self.models.count)
        self.selectedIndex = -1;
    else if (self.selectedIndex < 0 || self.selectedIndex >= (NSInteger)self.models.count)
        self.selectedIndex = 0;

    [self updateSelectionUI];
    uint16_t initBtns = 0;
    if (bakugan_ios_gc_poll(0, &initBtns, NULL, NULL, NULL, NULL, NULL, NULL))
        self.prevButtons = initBtns;
}

- (void)viewDidAppear:(BOOL)animated
{
    [super viewDidAppear:animated];
    [self.padTimer invalidate];
    __weak typeof(self) weakSelf = self;
    self.padTimer = [NSTimer scheduledTimerWithTimeInterval:(1.0 / 30.0) repeats:YES block:^(NSTimer* t) {
        (void)t;
        [weakSelf pollController];
    }];
}

- (void)viewWillDisappear:(BOOL)animated
{
    [super viewWillDisappear:animated];
    [self.padTimer invalidate];
    self.padTimer = nil;
}

- (void)pollController
{
    uint16_t btns = 0;
    uint8_t lx = 128, ly = 128;
    if (!bakugan_ios_gc_poll(0, &btns, &lx, &ly, NULL, NULL, NULL, NULL))
        return;

    const uint16_t pressed = (uint16_t)(btns & ~self.prevButtons);
    self.prevButtons = btns;

    const BOOL stickUp = (ly < 64);
    const BOOL stickDown = (ly > 192);
    const BOOL moveUp = ((pressed & 0x0010u) != 0) || (stickUp && !self.prevStickUp);
    const BOOL moveDown = ((pressed & 0x0040u) != 0) || (stickDown && !self.prevStickDown);
    self.prevStickUp = stickUp;
    self.prevStickDown = stickDown;

    const NSInteger total = (NSInteger)self.models.count;
    if (total > 0 && moveUp && self.selectedIndex > 0) {
        self.selectedIndex--;
        [self updateSelectionUI];
    } else if (total > 0 && moveDown && self.selectedIndex + 1 < total) {
        self.selectedIndex++;
        [self updateSelectionUI];
    } else if (pressed & 0x4000u) {
        [self onConfirm];
    } else if (pressed & 0x2000u) {
        [self onCancel];
    }
}

- (void)updateSelectionUI
{
    const NSInteger total = (NSInteger)self.models.count;
    if (total <= 0 || self.selectedIndex < 0) {
        self.counterLabel.text = @"00 / 00";
        self.confirmButton.enabled = NO;
        self.confirmButton.alpha = 0.45;
        self.previewImageView.image = [UIImage systemImageNamed:@"tray"];
        self.previewImageView.tintColor = [UIColor colorWithWhite:0.45 alpha:1.0];
        self.previewTitleLabel.text = L(@"No saved games", @"Sin partidas guardadas");
        self.previewDetailsLabel.text = L(@"Start a new game in-game to create a save.",
                                          @"Crea una partida nueva desde el juego para guardarla.");
    } else {
        self.counterLabel.text = [NSString stringWithFormat:@"%02ld / %02ld",
            (long)(self.selectedIndex + 1), (long)total];
        self.confirmButton.enabled = YES;
        self.confirmButton.alpha = 1.0;
        BakuganSaveSlotModel* m = self.models[self.selectedIndex];
        UIImage* img = m.iconPath.length ? [UIImage imageWithContentsOfFile:m.iconPath] : load_romfs_disc_icon();
        if (img) {
            self.previewImageView.image = img;
            self.previewImageView.tintColor = nil;
        } else {
            self.previewImageView.image = [UIImage systemImageNamed:(m.isNewSlot ? @"plus.rectangle.on.folder" : @"internaldrive")];
            self.previewImageView.tintColor = [UIColor colorWithRed:0.86 green:0.70 blue:0.38 alpha:0.9];
        }
        self.previewTitleLabel.text = m.titleText;
        NSMutableArray<NSString*>* lines = [NSMutableArray new];
        if (m.subText.length) [lines addObject:m.subText];
        if (m.playTime.length) [lines addObject:[NSString stringWithFormat:L(@"Time: %@", @"Tiempo: %@"), m.playTime]];
        if (m.dateText.length) [lines addObject:[NSString stringWithFormat:L(@"Date: %@", @"Fecha: %@"), m.dateText]];
        if (m.sizeText.length) [lines addObject:[NSString stringWithFormat:L(@"Size: %@", @"Tamaño: %@"), m.sizeText]];
        if (m.dirName.length) [lines addObject:[NSString stringWithFormat:L(@"Folder: %@", @"Carpeta: %@"), m.dirName]];
        self.previewDetailsLabel.text = [lines componentsJoinedByString:@"\n"];
        [self.tableView scrollToRowAtIndexPath:[NSIndexPath indexPathForRow:self.selectedIndex inSection:0]
                              atScrollPosition:UITableViewScrollPositionNone animated:YES];
    }
    [self.tableView reloadData];
}

- (void)finishWithChoice:(NSString*)dirName
{
    [self.padTimer invalidate];
    self.padTimer = nil;
    void (^done)(NSString*) = self.completion;
    self.completion = nil;
    [self dismissViewControllerAnimated:YES completion:^{
        if (done)
            done(dirName);
    }];
}

- (void)onConfirm
{
    if (self.selectedIndex < 0 || self.selectedIndex >= (NSInteger)self.models.count)
        return;
    [self finishWithChoice:self.models[self.selectedIndex].dirName];
}

- (void)onCancel
{
    [self finishWithChoice:nil];
}

- (NSInteger)tableView:(UITableView*)tableView numberOfRowsInSection:(NSInteger)section
{
    (void)tableView; (void)section;
    return (NSInteger)self.models.count;
}

- (UITableViewCell*)tableView:(UITableView*)tableView cellForRowAtIndexPath:(NSIndexPath*)indexPath
{
    BakuganSaveSlotCell* cell = [tableView dequeueReusableCellWithIdentifier:@"slot" forIndexPath:indexPath];
    [cell configureWithModel:self.models[indexPath.row] selected:(indexPath.row == self.selectedIndex)];
    return cell;
}

- (void)tableView:(UITableView*)tableView didSelectRowAtIndexPath:(NSIndexPath*)indexPath
{
    (void)tableView;
    if (self.selectedIndex == indexPath.row) {
        [self onConfirm];
        return;
    }
    self.selectedIndex = indexPath.row;
    [self updateSelectionUI];
}

@end

static int choose_save(int is_save, const CellSaveDataSlotInfo* slots, int count,
                       int focus, const char* new_name, char* out, size_t capacity)
{
    if (NSThread.isMainThread || capacity == 0)
        return 0;
    @autoreleasepool {
        NSMutableArray<BakuganSaveSlotModel*>* models = [NSMutableArray new];
        NSInteger initialSelection = 0;

        if (is_save && new_name && *new_name) {
            NSString* newSlot = safe_str(new_name, CELL_SAVEDATA_DIRNAME_SIZE);
            if (newSlot.length) {
                BakuganSaveSlotModel* m = [BakuganSaveSlotModel new];
                m.isNewSlot = YES;
                m.dirName = newSlot;
                m.titleText = L(@"New Game", @"Nueva partida");
                m.metaLine = [NSString stringWithFormat:L(@"Create slot · %@", @"Crear ranura · %@"), newSlot];
                const char* gdata = getenv("PS3_GAMEDATA_ROOT");
                if (gdata && *gdata) {
                    NSString* icon = [[NSString stringWithUTF8String:gdata]
                        stringByAppendingPathComponent:@"PS3_GAME/ICON0.PNG"];
                    if ([NSFileManager.defaultManager isReadableFileAtPath:icon])
                        m.iconPath = icon;
                }
                [models addObject:m];
            }
        }
        const NSInteger baseOffset = (NSInteger)models.count;
        for (int i = 0; i < count; ++i) {
            BakuganSaveSlotModel* m = build_slot_model(&slots[i], i);
            if (!m.dirName.length)
                continue;
            if (i == focus)
                initialSelection = (NSInteger)models.count;
            [models addObject:m];
        }
        if (focus < 0 && baseOffset > 0)
            initialSelection = 0;

        dispatch_semaphore_t selected = dispatch_semaphore_create(0);
        __block NSString* choice = nil;
        dispatch_async(dispatch_get_main_queue(), ^{
            UIViewController* controller = presenter;
            if (controller == nil || controller.presentedViewController != nil) {
                dispatch_semaphore_signal(selected);
                return;
            }
            BakuganSavePickerController* picker = [BakuganSavePickerController new];
            picker.isSave = (is_save != 0);
            picker.models = models;
            picker.selectedIndex = initialSelection;
            picker.modalPresentationStyle = UIModalPresentationOverFullScreen;
            picker.modalTransitionStyle = UIModalTransitionStyleCrossDissolve;
            picker.completion = ^(NSString* picked) {
                choice = picked;
                dispatch_semaphore_signal(selected);
            };
            [controller presentViewController:picker animated:YES completion:nil];
        });
        dispatch_semaphore_wait(selected, DISPATCH_TIME_FOREVER);
        const char* name = choice.UTF8String;
        if (!name || strlen(name) >= capacity)
            return 0;
        snprintf(out, capacity, "%s", name);
        return 1;
    }
}

void bakugan_ios_set_save_picker(UIViewController* controller)
{
    presenter = controller;
    ps3_savedata_set_chooser(controller ? choose_save : NULL);
}