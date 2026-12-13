"""Validate the iOS executable and package the app without signing it."""

import plistlib
import struct
import sys
import tempfile
import zipfile
from pathlib import Path


def verify_device_executable(path):
    with path.open("rb") as binary:
        magic, cpu, _, kind, count, *_ = struct.unpack("<8I", binary.read(32))
        if (magic, cpu, kind) != (0xFEEDFACF, 0x0100000C, 2):
            raise ValueError(f"Expected an ARM64 Mach-O executable: {path}")
        for _ in range(count):
            start = binary.tell()
            command, size = struct.unpack("<2I", binary.read(8))
            if size < 8:
                raise ValueError(f"Invalid Mach-O load command: {path}")
            if command == 0x32 and size >= 24:  # LC_BUILD_VERSION
                platform, = struct.unpack("<I", binary.read(4))
                if platform == 2:  # PLATFORM_IOS
                    return
            binary.seek(start + size)
    raise ValueError(f"Expected an iPhoneOS device executable: {path}")


app, output = map(Path, sys.argv[1:])
with (app / "Info.plist").open("rb") as plist:
    executable = plistlib.load(plist)["CFBundleExecutable"]
verify_device_executable(app / executable)

with tempfile.TemporaryDirectory(dir=output.parent) as staging:
    archive = Path(staging) / output.name
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for source in sorted(app.rglob("*")):
            if source.is_file():
                bundle.write(source, Path("Payload") / app.name / source.relative_to(app))
    with zipfile.ZipFile(archive) as bundle:
        if damaged := bundle.testzip():
            raise ValueError(f"Corrupt IPA entry: {damaged}")
    archive.replace(output)
