#import <AVFoundation/AVFoundation.h>

#include <atomic>
#include <cmath>
#include <memory>

#include "ios_romfs.h"
#include "movie_video.h"
extern "C" int bakugan_ios_is_muted(void);

namespace {
AVPlayerLayer* movie_layer;
std::atomic<bool> showing_movie{false};

void on_main(dispatch_block_t work)
{
    if (NSThread.isMainThread)
        work();
    else
        dispatch_sync(dispatch_get_main_queue(), work);
}
}

extern "C" void bakugan_ios_set_movie_layer(void* layer)
{
    movie_layer = (__bridge AVPlayerLayer*)layer;
}

extern "C" void bakugan_ios_clear_movie_plane()
{
    on_main(^{
        movie_layer.player = nil;
        movie_layer.hidden = YES;
        showing_movie.store(false);
    });
}

// Called by title hooks that need to distinguish movies from RSX scenes.
extern "C" int bakugan_ios_movie_active() { return showing_movie.load(); }

extern "C" void bakugan_ios_sync_movie_mute(int muted)
{
    on_main(^{
        if (movie_layer.player)
            movie_layer.player.muted = (muted != 0);
    });
}

struct MovieVideo::Impl {
    AVPlayer* player = nil;
    id ended_observer = nil;
    id failed_observer = nil;
    std::shared_ptr<std::atomic<bool>> finished;
};

MovieVideo::MovieVideo() : impl_(std::make_unique<Impl>()) {}
MovieVideo::~MovieVideo() { close(); }

int32_t MovieVideo::open(const std::filesystem::path& path, VideoFrame& format)
{
    close();
    @autoreleasepool {
        NSString* resolvedPath = [NSString stringWithUTF8String:path.c_str()];
        if ((![NSFileManager.defaultManager isReadableFileAtPath:resolvedPath]) &&
            bakugan_ios_romfs_is_mounted()) {
            const std::string raw = path.string();
            std::string rel;
            const auto pGame = raw.find("PS3_GAME/");
            if (pGame != std::string::npos) {
                rel = raw.substr(pGame);
            } else {
                const auto pUsr = raw.find("USRDIR/");
                if (pUsr != std::string::npos)
                    rel = "PS3_GAME/" + raw.substr(pUsr);
            }
            if (!rel.empty()) {
                NSString* caches = NSSearchPathForDirectoriesInDomains(NSCachesDirectory, NSUserDomainMask, YES).firstObject;
                NSString* dir = [caches stringByAppendingPathComponent:@"Bakugan"];
                [NSFileManager.defaultManager createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil];
                NSString* dst = [dir stringByAppendingPathComponent:@"current_movie.mp4"];
                static std::string s_cached_rel;
                if (s_cached_rel != rel || ![NSFileManager.defaultManager isReadableFileAtPath:dst]) {
                    int ok = bakugan_ios_romfs_extract(rel.c_str(), dst.fileSystemRepresentation);
                    if (ok != 0 && rel.rfind("PS3_GAME/", 0) == 0)
                        ok = bakugan_ios_romfs_extract(rel.c_str() + 9, dst.fileSystemRepresentation);
                    if (ok == 0)
                        s_cached_rel = rel;
                }
                if ([NSFileManager.defaultManager isReadableFileAtPath:dst])
                    resolvedPath = dst;
            }
        }
        NSURL* url = [NSURL fileURLWithPath:resolvedPath isDirectory:NO];
        AVURLAsset* asset = [AVURLAsset URLAssetWithURL:url options:nil];
        AVAssetTrack* track = [asset tracksWithMediaType:AVMediaTypeVideo].firstObject;
        if (track == nil)
            return static_cast<int32_t>(0x80610701u);
        CGSize size = track.naturalSize;
        if (!std::isfinite(size.width) || !std::isfinite(size.height) ||
            size.width < 1 || size.height < 1 || size.width > 8192 || size.height > 8192)
            return static_cast<int32_t>(0x80610702u);
        format = {};
        format.width = static_cast<uint32_t>(size.width);
        format.height = static_cast<uint32_t>(size.height);

        impl_->finished = std::make_shared<std::atomic<bool>>(false);
        auto finished = impl_->finished;
        on_main(^{
            AVPlayerItem* item = [AVPlayerItem playerItemWithAsset:asset];
            impl_->player = [AVPlayer playerWithPlayerItem:item];
            impl_->player.muted = (bakugan_ios_is_muted() != 0);
            NSNotificationCenter* notifications = NSNotificationCenter.defaultCenter;
            void (^mark_done)(NSNotification*) = ^(NSNotification* notification) {
                (void)notification;
                finished->store(true);
            };
            impl_->ended_observer = [notifications addObserverForName:AVPlayerItemDidPlayToEndTimeNotification
                object:item queue:NSOperationQueue.mainQueue usingBlock:mark_done];
            impl_->failed_observer = [notifications addObserverForName:AVPlayerItemFailedToPlayToEndTimeNotification
                object:item queue:NSOperationQueue.mainQueue usingBlock:mark_done];
        });
    }
    return 0;
}

void MovieVideo::start(const MovieAudio*)
{
    if (impl_->player == nil)
        return;
    on_main(^{
        movie_layer.player = impl_->player;
        movie_layer.hidden = NO;
        showing_movie.store(true);
        [impl_->player play];
    });
}

void MovieVideo::pause(bool value)
{
    on_main(^{
        if (value)
            [impl_->player pause];
        else
            [impl_->player play];
    });
}

void MovieVideo::close()
{
    if (impl_->player == nil)
        return;
    on_main(^{
        if (movie_layer.player == impl_->player)
            bakugan_ios_clear_movie_plane();
        [impl_->player pause];
        NSNotificationCenter* notifications = NSNotificationCenter.defaultCenter;
        [notifications removeObserver:impl_->ended_observer];
        [notifications removeObserver:impl_->failed_observer];
        impl_->ended_observer = nil;
        impl_->failed_observer = nil;
        impl_->player = nil;
    });
    impl_->finished.reset();
}

bool MovieVideo::take_finished()
{
    if (!impl_->finished || !impl_->finished->exchange(false))
        return false;
    on_main(^{
        if (movie_layer.player == impl_->player)
            bakugan_ios_clear_movie_plane();
    });
    return true;
}

unsigned MovieVideo::frames() const { return 0; }
