// c++ -std=c++20 ios/tools/test_ios_savedata.cpp -o /tmp/test_ios_savedata
#include "../native/ios_savedata.h"

#include <cassert>
#include <fstream>
#include <cstdio>

namespace fs = std::filesystem;

static void write_slot(const fs::path& path, const char* value)
{
    fs::create_directories(path);
    std::ofstream(path / "DATA.BIN") << value;
}

static std::string read_slot(const fs::path& path)
{
    std::string value;
    std::ifstream(path / "DATA.BIN") >> value;
    return value;
}

int main()
{
    char pattern[] = "/tmp/bakugan-saves-XXXXXX";
    const auto dir = mkdtemp(pattern);
    if (!dir) return 1;
    const fs::path root(dir);
    const auto data = root / "Library/Application Support/Bakugan";
    const auto game = root / "Documents/game";
    const auto legacy = data / bakugan::IOS_SAVE_PATH;
    const auto saves = game / "dev_hdd0/home/00000001/savedata";
    write_slot(legacy / "BLES00758-01", "story");
    write_slot(legacy / "BLES00758-02", "old");
    std::ofstream(legacy / "BLES00758-02/PARAM.SFO") << "old";
    write_slot(saves / "BLES00758-02", "imported");
    write_slot(legacy / "BLES00758-01/sub", "extra");

    assert(bakugan::prepare_ios_savedata(data, game) == saves);
    assert(read_slot(saves / "BLES00758-01") == "story");
    assert(read_slot(saves / "BLES00758-01/sub") == "extra");
    assert(read_slot(saves / "BLES00758-02") == "imported");
    assert(!fs::exists(saves / "BLES00758-02/PARAM.SFO"));
    fs::remove_all(saves / "BLES00758-01");
    assert(bakugan::prepare_ios_savedata(data, game) == saves);
    assert(!fs::exists(saves / "BLES00758-01"));
    assert(read_slot(legacy / "BLES00758-01") == "story");
    assert(read_slot(legacy / "BLES00758-02") == "old");
    const auto clean = bakugan::prepare_ios_savedata(root / "fresh", root / "new/game");
    assert(fs::is_directory(clean) && fs::is_empty(clean));

    const auto blocked = root / "blocked";
    std::ofstream(blocked) << "file";
    bool failed = false;
    try {
        bakugan::prepare_ios_savedata(root / "retry", blocked);
    } catch (const fs::filesystem_error&) {
        failed = true;
    }
    assert(failed);
    write_slot(root / "retry" / bakugan::IOS_SAVE_PATH / "BLES00758-01", "retry");
    const auto retried = bakugan::prepare_ios_savedata(root / "retry", root / "fixed");
    assert(read_slot(retried / "BLES00758-01") == "retry");
    fs::remove_all(root);
    std::puts("iOS savedata migration, imports, deletion and retry OK");
}
