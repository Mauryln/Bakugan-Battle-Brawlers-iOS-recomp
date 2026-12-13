"""Validate the iOS executable and package the app without signing it."""

import os
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

APP_ICON_SIZES = [
    ("AppIcon60x60@2x.png", 120),
    ("AppIcon60x60@3x.png", 180),
    ("AppIcon76x76@2x~ipad.png", 152),
    ("AppIcon83.5x83.5@2x~ipad.png", 167),
    ("AppIcon.png", 1024),
]


def write_png_rgba(path: Path, size: int, pixels: bytes) -> None:
    stride = size * 4 + 1
    raw = bytearray(stride * size)
    for y in range(size):
        raw[y * stride] = 0
        raw[y * stride + 1 : (y + 1) * stride] = pixels[y * size * 4 : (y + 1) * size * 4]

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), 6)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b""))


def render_fallback_icon(size: int) -> bytes:
    buf = bytearray(size * size * 4)
    half = (size - 1) * 0.5
    inv = 1.0 / max(half, 1.0)
    for y in range(size):
        ny = (y - half) * inv
        for x in range(size):
            nx = (x - half) * inv
            r2 = nx * nx + ny * ny
            if r2 < 0.72:
                if abs(ny) < 0.11:
                    cr, cg, cb = 240, 196, 62
                elif r2 < 0.14:
                    cr, cg, cb = 250, 214, 92
                else:
                    shade = max(0.35, 1.0 - r2 * 0.85)
                    cr, cg, cb = int(218 * shade), int(38 * shade), int(46 * shade)
            else:
                cr, cg, cb = 16, 19, 28
            idx = (y * size + x) * 4
            buf[idx : idx + 4] = bytes((cr, cg, cb, 255))
    return bytes(buf)


def install_app_icons(app: Path) -> None:
    icon_src = Path(os.environ["BAKUGAN_APP_ICON"]) if os.environ.get("BAKUGAN_APP_ICON") else None
    if icon_src and not icon_src.is_file():
        icon_src = None

    try:
        from PIL import Image
    except ImportError:
        Image = None

    if Image is not None:
        if icon_src:
            with Image.open(icon_src) as raw:
                img = raw.convert("RGB")
                side = min(img.size)
                left = (img.width - side) // 2
                top = (img.height - side) // 2
                base = img.crop((left, top, left + side, top + side))
        else:
            raw_bytes = render_fallback_icon(256)
            base = Image.frombytes("RGBA", (256, 256), raw_bytes).convert("RGB")
        for name, size in APP_ICON_SIZES:
            base.resize((size, size), Image.Resampling.LANCZOS).save(app / name, format="PNG")
        return

    if icon_src and shutil.which("sips"):
        for name, size in APP_ICON_SIZES:
            dst = app / name
            subprocess.run(
                ["sips", "-s", "format", "png", "-z", str(size), str(size), str(icon_src), "--out", str(dst)],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        return

    fallback_256 = render_fallback_icon(256)
    for name, size in APP_ICON_SIZES:
        if size == 256:
            write_png_rgba(app / name, size, fallback_256)
        else:
            write_png_rgba(app / name, size, render_fallback_icon(size))


def install_bundled_packs(app: Path) -> None:
    hd_src = Path(os.environ["BAKUGAN_BUNDLE_HD_DIR"]) if os.environ.get("BAKUGAN_BUNDLE_HD_DIR") else None
    if hd_src and hd_src.is_dir():
        dst = app / "hd_textures"
        dst.mkdir(parents=True, exist_ok=True)
        for f in sorted(hd_src.iterdir()):
            if f.is_file() and f.suffix.lower() in (".dds", ".hdp", ".png"):
                shutil.copy2(f, dst / f.name)

    bp_src = Path(os.environ["BAKUGAN_BUNDLE_PROMPTS_DIR"]) if os.environ.get("BAKUGAN_BUNDLE_PROMPTS_DIR") else None
    if bp_src and bp_src.is_dir():
        for style in ("xbox", "nintendo"):
            sdir = bp_src / style
            if not sdir.is_dir():
                continue
            dst = app / "button_prompts" / style
            dst.mkdir(parents=True, exist_ok=True)
            for f in sorted(sdir.iterdir()):
                if f.is_file() and f.suffix.lower() in (".png", ".hdp"):
                    shutil.copy2(f, dst / f.name)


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
install_app_icons(app)
install_bundled_packs(app)

UNCOMPRESSED_SUFFIXES = {".dds", ".hdp", ".png"}
with tempfile.TemporaryDirectory(dir=output.parent) as staging:
    archive = Path(staging) / output.name
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as bundle:
        for source in sorted(app.rglob("*")):
            if source.is_file():
                ctype = zipfile.ZIP_STORED if source.suffix.lower() in UNCOMPRESSED_SUFFIXES else zipfile.ZIP_DEFLATED
                bundle.write(source, Path("Payload") / app.name / source.relative_to(app), compress_type=ctype)
    with zipfile.ZipFile(archive) as bundle:
        if damaged := bundle.testzip():
            raise ValueError(f"Corrupt IPA entry: {damaged}")
    archive.replace(output)
