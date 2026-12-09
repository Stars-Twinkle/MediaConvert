"""把 assets/icon-*.png 组装成多尺寸 assets/app.ico（PNG 压缩的 ICO）。"""

from __future__ import annotations

import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIZES = [16, 24, 32, 48, 64, 128, 256]


def main() -> None:
    pngs = [(ROOT / "assets" / f"icon-{s}.png").read_bytes() for s in SIZES]
    header = struct.pack("<HHH", 0, 1, len(SIZES))
    offset = 6 + 16 * len(SIZES)
    entries = b""
    for size, data in zip(SIZES, pngs):
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    out = ROOT / "assets" / "app.ico"
    out.write_bytes(header + entries + b"".join(pngs))
    print(f"wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
