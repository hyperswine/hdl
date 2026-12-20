"""Plot the two captured index buffers side by side as a crisp RGB PNG."""
import struct
import sys
import zlib
from pathlib import Path
from check import check

palette = [bytes.fromhex(c) for c in
           ("0d192e","0fb6b2","30e0c1","4d97ff","7259ed","ffe28a","ff785a")]
scale = 6


def chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data +
            struct.pack(">I", zlib.crc32(kind + data)))


def plot(path):
    check(path)
    raw = path.read_bytes()
    pixels = bytearray()
    for y in range(64):
        i = y*64 + 1
        row = raw[i:i+64] + raw[i+4097:i+4097+64]
        rgb = b"".join(palette[v]*scale for v in row)
        pixels.extend((b"\0"+rgb)*scale)
    header = struct.pack(">IIBBBBB",128*scale,64*scale,8,2,0,0,0)
    path.with_suffix(".png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
        chunk(b"IDAT", zlib.compress(pixels, 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    plot(Path(sys.argv[1]))
