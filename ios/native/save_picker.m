#import <UIKit/UIKit.h>
#include <stdio.h>
#include <string.h>

#include "cellSaveData.h"

static __weak UIViewController* presenter;

static NSString* entry_name(const char* value, size_t capacity)
{
    return [[NSString alloc] initWithBytes:value length:strnlen(value, capacity)
                                  encoding:NSUTF8StringEncoding];
}

static int choose_save(int is_save, const CellSaveDataSlotInfo* slots, int count,
                       int focus, const char* new_name, char* out, size_t capacity)
{
    if (NSThread.isMainThread || capacity == 0)
        return 0;
    @autoreleasepool {
        dispatch_semaphore_t selected = dispatch_semaphore_create(0);
        __block NSString* choice = nil;
        dispatch_async(dispatch_get_main_queue(), ^{
            UIViewController* controller = presenter;
            if (controller == nil || controller.presentedViewController != nil) {
                dispatch_semaphore_signal(selected);
                return;
            }
            UIAlertController* alert = [UIAlertController alertControllerWithTitle:
                (is_save ? @"Guardar partida" : @"Cargar partida")
                message:nil preferredStyle:UIAlertControllerStyleAlert];
            if (is_save && new_name && *new_name) {
                NSString* new_slot = entry_name(new_name, CELL_SAVEDATA_DIRNAME_SIZE);
                if (new_slot.length) {
                    [alert addAction:[UIAlertAction actionWithTitle:@"Nueva partida"
                        style:UIAlertActionStyleDefault handler:^(UIAlertAction* action) {
                            choice = new_slot;
                            dispatch_semaphore_signal(selected);
                        }]];
                }
            }
            for (int i = 0; i < count; ++i) {
                NSString* slot = entry_name(slots[i].dirName, sizeof slots[i].dirName);
                if (slot.length == 0)
                    continue;
                NSString* title = entry_name(slots[i].title, sizeof slots[i].title);
                NSString* label = title.length ? [NSString stringWithFormat:@"%@ · %@", title, slot] : slot;
                UIAlertAction* button = [UIAlertAction actionWithTitle:label
                    style:UIAlertActionStyleDefault handler:^(UIAlertAction* action) {
                        choice = slot;
                        dispatch_semaphore_signal(selected);
                    }];
                [alert addAction:button];
                if (i == focus)
                    alert.preferredAction = button;
            }
            [alert addAction:[UIAlertAction actionWithTitle:@"Cancelar" style:UIAlertActionStyleCancel
                handler:^(UIAlertAction* action) {
                    dispatch_semaphore_signal(selected);
                }]];
            [controller presentViewController:alert animated:YES completion:nil];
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
