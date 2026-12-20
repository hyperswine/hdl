"""Validate the complete BOX1 frame and visualize actual palette indices."""
import argparse
import hashlib
from pathlib import Path
import struct
import zlib

from atlas import atlas

HEADER = struct.Struct("<4sIIBB2s")
SIZE = HEADER.size + 65536
# Each material has eight swatches. Two additional banks shade the side faces.
COLORS = [
    "1e2e4a 293b57 435570 647d96 708ca1 9bb3bd b5cbd2 dae5e8",
    "151f35 334764 34445a 425871 465a70 48627a 597080 738b9a",
    "572c25 884a31 a75d36 c47640 db8942 ea994e fbb85b ffda85",
    "083751 07546b 08748a 17a6a7 1fbfb7 39d9cc 72efe0 abffed",
    "282553 424083 374478 505cbb 6c7be2 87aaf7 76deff c8f7ff",
    "722637 962c3f c23f48 da4650 ff6457 ff9382 ffc3ae fff0c7",
    "333045 32354c 514a56 c27a32 f8b52d ffd454 ffe790 fff6bf",
    "353952 454768 555578 656588 77779b 8585ad a1a1be d1d1e4",
]
SKY = "0c1729 0f1b30 111f36 14253d 182b45 1a304d 1d3554 203959"


def palette():
    colors = [bytes.fromhex(v) for row in COLORS for v in row.split()]
    return [bytes(int(c*s) for c in rgb) for s in (1, 0.84, 0.59) for rgb in colors] + [
        bytes.fromhex(v) for v in SKY.split()]


def reference(wide=False):
    image = bytearray(192+y//32 for y in range(256) for x in range(256))
    tiles = atlas()
    faces = 0
    blocks = (256*256)//(16 if wide else 4)

    def project(x, z, y):
        return (128+2*x-2*z, 108+x+z-2*y)

    def paint(a, b, d, mat, side):
        nonlocal faces, blocks
        ox, oy = a
        ux, uy = b[0]-ox, b[1]-oy
        vx, vy = d[0]-ox, d[1]-oy
        area = ux*vy-uy*vx
        if not 65 <= area < 65536:
            raise ValueError(f"Unsupported face area {area}")
        xs, ys = zip(a, b, d, (ox+ux+vx, oy+uy+vy))
        if min(xs+ys) < 0 or max(xs+ys) > 255:
            raise ValueError("Face outside viewport")
        faces += 1
        blocks += (max(xs)//2-min(xs)//2+1)*(max(ys)//2-min(ys)//2+1)
        # Independent scalar evaluation, with the GPU's Q22 reciprocal.
        for y in range(min(ys), max(ys)+1):
            for x in range(min(xs), max(xs)+1):
                u = (x-ox)*vy-(y-oy)*vx
                v = (y-oy)*ux-(x-ox)*uy
                if 0 <= u <= area and 0 <= v <= area:
                    tx = min(15, (u*((1 << 22)//area)) >> 18)
                    ty = min(15, (v*((1 << 22)//area)) >> 18)
                    image[y*256+x] = side*64+tiles[256*mat+ty*16+tx]

    for line in Path(__file__).with_name("layout.inc").read_text().splitlines():
        if not line.startswith(".byte "):
            continue
        x, z, y, w, d, h, m = map(int, line[6:].split(","))
        top = project(x, z, y+h)
        left = project(x, z+d, y+h)
        right = project(x+w, z, y+h)
        near = project(x+w, z+d, y+h)
        if h:
            paint(left, near, project(x, z+d, y), m, 1)
            paint(near, right, project(x+w, z+d, y), m, 2)
        paint(top, right, left, m, 0)
    return image, faces, blocks


def png(pixels, path, scale=3):
    colors = palette()
    data = bytearray()
    for row in range(256):
        scan = b"".join(colors[p]*scale for p in pixels[256*row:256*row+256])
        data.extend((b"\0"+scan)*scale)

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload))+tag+payload
                +struct.pack(">I", zlib.crc32(tag+payload)))

    header = struct.pack(">IIBBBBB", 256*scale, 256*scale, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR", header)
                     +chunk(b"IDAT", zlib.compress(data, 9))+chunk(b"IEND", b""))


def verify(data, frames, wide=False):
    if len(data) != SIZE:
        raise ValueError("Incomplete packet")
    magic, total, last, n, faces, suffix = HEADER.unpack_from(data)
    expected, count, blocks = reference(wide)
    if (magic, n, faces, suffix) != (b"BOX1", frames, count, b"\xa5Z"):
        raise ValueError("Unexpected benchmark header")
    if last < blocks or total < last*n or total > (last+1000)*n:
        raise ValueError(f"Invalid counters {total}, {last}, {n}")
    pixels = data[HEADER.size:]
    if pixels != expected:
        bad = [i for i, (a,b) in enumerate(zip(pixels, expected)) if a != b]
        j = bad[0]
        raise ValueError(f"{len(bad)} wrong pixels, first ({j%256},{j//256}) "
                         f"got {pixels[j]}, want {expected[j]}")
    print(f"{n} frames, {total} clocks, last={last}, {faces} faces, {blocks} blocks")
    print(f"{total/n:.2f} clocks/frame, {total/n/54:.3f} us/frame at 54 MHz, "
          f"{54e6*n/total:.2f} renders/s")
    print(f"65536 pixels matched, sha256 {hashlib.sha256(pixels).hexdigest()}")
    return pixels


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--board", action="store_true")
    parser.add_argument("--wide", action="store_true", help="16-pixel clears for the pipe profile")
    args = parser.parse_args()
    raw = args.path.read_bytes()
    if args.board:
        start = raw.find(b"BOX1")
        if start < 0:
            raise SystemExit("No frame header")
        packet = raw[start:start+SIZE]
        if raw[start:] != (packet*((len(raw)-start+SIZE-1)//SIZE))[:len(raw)-start]:
            raise ValueError("Subsequent packet differs from the aligned frame")
        print(f"Aligned at byte {start}, {len(raw)-start} consecutive bytes")
        raw = packet
    pixels = verify(raw, 64 if args.board else 2, args.wide)
    png(pixels, args.path.with_suffix(".png"))
    args.path.with_suffix(".pixels").write_bytes(pixels)
