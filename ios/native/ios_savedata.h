#pragma once

#include <cerrno>
#include <cstdlib>
#include <filesystem>
#include <string>
#include <system_error>
#include <unistd.h>

namespace bakugan {
inline constexpr char IOS_SAVE_PATH[] = "dev_hdd0/home/00000001/savedata";

inline std::filesystem::path prepare_ios_savedata(const std::filesystem::path& data,
                                                  const std::filesystem::path& game)
{
    namespace fs = std::filesystem;
    const auto destination = game / IOS_SAVE_PATH;
    const auto legacy = data / IOS_SAVE_PATH;
    const auto migrated = data / ".savedata-in-documents-v1";
    fs::create_directories(destination);
    if (fs::exists(migrated)) return destination;

    fs::create_directories(data);
    if (fs::exists(legacy)) {
        for (const auto& entry : fs::directory_iterator(legacy)) {
            if (!fs::is_directory(entry.symlink_status())) continue;
            const auto slot = destination / entry.path().filename();
            // An imported slot is authoritative. Never mix files from two saves.
            if (fs::exists(fs::symlink_status(slot))) continue;

            // Stage privately so a failed copy cannot look like a playable slot.
            auto pattern = (data / ".save-import-XXXXXX").string();
            if (!mkdtemp(pattern.data()))
                throw std::system_error(errno, std::generic_category(), "save staging");
            const fs::path staging(pattern);
            try {
                fs::copy(entry.path(), staging, fs::copy_options::recursive | fs::copy_options::skip_symlinks);
                fs::last_write_time(staging, entry.last_write_time());
                fs::rename(staging, slot);
            } catch (...) {
                std::error_code ignored;
                fs::remove_all(staging, ignored);
                throw;
            }
        }
    }
    // Keep the originals as a backup without resurrecting later deletions.
    fs::create_directory(migrated);
    return destination;
}
} // namespace bakugan
