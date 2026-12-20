"""Check every stored byte from four render targets and preview them in RGB."""
import argparse
import hashlib
from pathlib import Path
import struct
import zlib
from view import chunk, palette
from capture import read_stream
from check import reference as indexed

PLANE = 4097
BATCH = PLANE * 20


def reference(bank):
    # Invert the transform to recover object coordinates in units of 1/128.
    offset = (8, 55, 13, 50)[bank]
    sign = 1 if bank % 2 == 0 else -1
    planes = [bytearray([255]) for _ in range(5)]
    for y in range(64):
        for x in range(64):
            dx, dy = sign*(x-offset), sign*(y-offset)
            u, v = (3*dx-dy)*16, (3*dy-dx)*16
            w = 2048-u-v
            inside = min(u, v, w) >= 0
            if bank >= 2:
                u, v = v, w
            pixel = bytes(5)
            if inside:
                i = 64*min(31, v//64) + min(63, u//32)
                tex = (i*73 + (i//64)*37 + i*i//71) % 256
                pixel = struct.pack("<BHH", tex, u*(tex & 15), v*(tex >> 4))
            for plane, value in zip(planes, pixel):
                plane.append(value)
    return b"".join(planes)


def check(raw, extra=False):
    size = BATCH + (PLANE if extra else 0)
    if len(raw) != size:
        raise ValueError(f"Expected {size} bytes, got {len(raw)}")
    for k in range(4):
        actual = raw[k*5*PLANE:(k+1)*5*PLANE]
        expected = reference(k)
        if actual != expected:
            i = next(j for j, (a, b) in enumerate(zip(actual, expected)) if a != b)
            plane, pos = divmod(i, PLANE)
            raise ValueError(f"engine {k}, plane {plane}, byte {pos}, "
                             f"got {actual[i]}, expected {expected[i]}")
        print(f"engine {k} verified 20480 bytes, sha256 {hashlib.sha256(actual).hexdigest()}")

    if extra:
        base = indexed(False)
        rotated = bytes(base[(63-x)*64+y] for y in range(64) for x in range(64))
        if raw[BATCH:] != b"\xff" + rotated:
            raise ValueError("incorrect LUT rasterizer output")
        print("engine 4 verified 4096 indexed pixels")


def preview(raw, path):
    pixels = bytearray()
    for row in range(2):
        for y in range(64):
            scan = bytearray()
            for k in (row*2, row*2+1):
                for x in range(64):
                    start = k*5*PLANE + 1 + y*64 + x
                    tex, u, v = struct.unpack("<BHH", raw[start:start+5*PLANE:PLANE])
                    rgb = (bytes((60+u//160, 60+v//160, 80+tex*2//3))
                           if tex else bytes.fromhex("0d192e"))
                    scan.extend(rgb*5)
            pixels.extend((b"\0"+scan)*5)
    if len(raw) > BATCH:
        for y in range(64):
            start = BATCH+1+y*64
            scan = b"".join(palette[i]*5 for i in raw[start:start+64])
            border = bytes.fromhex("0d192e")*160
            pixels.extend((b"\0"+border+scan+border)*5)
    header = struct.pack(">IIBBBBB", 640, 960 if len(raw) > BATCH else 640, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(pixels, 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--stream", action="store_true", help="align a raw repeating UART capture")
    parser.add_argument("--extra", action="store_true", help="include the fifth indexed view")
    parser.add_argument("--port", help="capture a fresh raw UART stream to FILE")
    args = parser.parse_args()
    if args.port:
        args.file.write_bytes(read_stream(args.port, 44*PLANE, 21))
        args.stream = True
    data = args.file.read_bytes()
    if args.stream:
        # FF can also occur in texture data. Identify the first engine by
        # its first textured scanlines, then check the entire batch.
        start = data.find(reference(0)[:1024])
        if start < 0:
            raise SystemExit("No start of engine 0 in capture")
        print(f"First header at {start}")
        data = data[start:start+BATCH+(PLANE if args.extra else 0)]
    check(data, args.extra)
    if args.stream:
        args.file.with_suffix(".batch.bin").write_bytes(data)
    preview(data, args.file.with_suffix(".png"))
