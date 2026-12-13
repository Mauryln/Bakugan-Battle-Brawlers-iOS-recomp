#!/usr/bin/env python3
"""Pack a Bakugan PS3 game directory into a single DMROMFS1 romfs.img file."""

import argparse
import os
import struct
import sys
from pathlib import Path

MAGIC = b"DMROMFS1"
HEAD = struct.Struct("<8sQQQ")
ENT = struct.Struct("<QQIHBB")
SKIP_NAMES = {".DS_Store", "Thumbs.db", ".listing", "desktop.ini"}


def collect_entries(src_root: Path, wrap_ps3_game: bool):
    ents = [[b"", src_root, True, 0, 0]]  # [name_bytes, host_path_or_None, is_dir, a, b]
    if wrap_ps3_game:
        ents[0][3] = 1
        ents[0][4] = 1
        ents.append([b"PS3_GAME", src_root, True, 0, 0])
        idx = 1
    else:
        idx = 0

    while idx < len(ents):
        _, path, is_dir, _, _ = ents[idx]
        if is_dir:
            kids = []
            with os.scandir(path) as it:
                for entry in it:
                    if entry.name in SKIP_NAMES:
                        continue
                    kids.append((entry.name.encode("utf-8"), Path(entry.path), entry.is_dir()))
            kids.sort(key=lambda item: item[0])
            ents[idx][3] = len(ents)
            ents[idx][4] = len(kids)
            for name_b, kid_path, kid_dir in kids:
                ents.append([name_b, kid_path, kid_dir, 0, 0])
        idx += 1
    return ents


def pack_romfs(src_root: Path, out_img: Path, verify: bool = False) -> tuple[int, int]:
    if not src_root.is_dir():
        raise FileNotFoundError(f"Source directory not found: {src_root}")

    wrap_ps3_game = (
        src_root.name == "PS3_GAME"
        and not (src_root / "PS3_GAME").exists()
        and (src_root / "USRDIR").is_dir()
    )
    eboot = (src_root / "USRDIR/EBOOT.elf") if wrap_ps3_game else (src_root / "PS3_GAME/USRDIR/EBOOT.elf")
    if not eboot.is_file():
        print(f"WARNING: {eboot} not found; continuing anyway.", file=sys.stderr)

    ents = collect_entries(src_root, wrap_ps3_game)
    out_img.parent.mkdir(parents=True, exist_ok=True)
    part_path = out_img.with_name(out_img.name + ".part")

    file_count = 0
    with open(part_path, "wb") as out:
        out.write(b"\x00" * HEAD.size)
        off = HEAD.size
        for ent in ents:
            if ent[2]:
                continue
            src_file = ent[1]
            written = 0
            with open(src_file, "rb") as src_f:
                while chunk := src_f.read(8 << 20):
                    out.write(chunk)
                    written += len(chunk)
            ent[3] = off
            ent[4] = written
            off += written
            file_count += 1

        pool = bytearray()
        idx_buf = bytearray()
        for name_b, _, is_dir, a, b in ents:
            idx_buf += ENT.pack(a, b, len(pool), len(name_b), 0 if is_dir else 1, 0)
            pool += name_b
        idx_bytes = bytes(idx_buf) + bytes(pool)
        out.write(idx_bytes)
        out.seek(0)
        out.write(HEAD.pack(MAGIC, off, len(idx_bytes), len(ents)))

    os.replace(part_path, out_img)
    if verify:
        verify_romfs(out_img)
    return len(ents), file_count


def verify_romfs(img_path: Path) -> None:
    size = img_path.stat().st_size
    with open(img_path, "rb") as f:
        head = f.read(HEAD.size)
        magic, ioff, isz, n = HEAD.unpack(head)
        assert magic == MAGIC, f"Bad magic: {magic!r}"
        assert ioff + isz == size, f"Size mismatch: {ioff + isz} != {size}"
        assert n >= 1 and isz >= n * ENT.size
        idx_raw = f.read() if False else None
        f.seek(ioff)
        idx_raw = f.read(isz)
    assert len(idx_raw) == isz
    names_base = n * ENT.size
    next_child = 1
    for k in range(n):
        a, b, noff, nlen, kind, flags = ENT.unpack_from(idx_raw, k * ENT.size)
        assert kind in (0, 1) and flags == 0
        assert names_base + noff + nlen <= isz
        if kind == 0:
            assert a == next_child and a > k and a + b <= n
            next_child += b
        else:
            assert HEAD.size <= a <= ioff and a + b <= ioff
    assert next_child == n


def main() -> int:
    parser = argparse.ArgumentParser(description="Pack PS3 game folder into DMROMFS1 romfs.img")
    parser.add_argument("game_dir", type=Path, help="Folder containing PS3_GAME/ (or PS3_GAME itself)")
    parser.add_argument("out_img", type=Path, help="Output romfs.img path")
    parser.add_argument("--verify", action="store_true", help="Verify written index after packing")
    args = parser.parse_args()

    entries_n, files_n = pack_romfs(args.game_dir.resolve(), args.out_img.resolve(), verify=args.verify)
    mb = args.out_img.stat().st_size / (1024 * 1024)
    print(f"Packed {files_n} files ({entries_n} entries) -> {args.out_img} ({mb:.1f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
