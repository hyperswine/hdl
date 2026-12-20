"""Compare two complete UART frames to an inverse-transform reference."""
from pathlib import Path
import hashlib
import sys

TEX = ("11223344", "15523554", "25666653", "22655633",
       "33655622", "35666652", "45532551", "44332211")


def reference(flip):
    out = bytearray()
    for y in range(64):
        for x in range(64):
            # Invert [[3,1],[1,3]] in eighths of an object unit.
            dx, dy = (55-x, 55-y) if flip else (x-8, y-8)
            u, v = 3*dx-dy, 3*dy-dx
            inside = min(u, v) >= 0 and u+v <= 128
            out.append(int(TEX[min(7, v//16)][min(7, u//16)]) if inside else 0)
    return bytes(out)


def check(path):
    raw = path.read_bytes()
    if len(raw) != 8194 or raw[0] != 255 or raw[4097] != 255:
        raise ValueError("expected two FF-prefixed 4096-byte frames")
    for i in range(2):
        got = raw[4097*i+1:4097*(i+1)]
        want = reference(i)
        if got != want:
            j = next(j for j in range(4096) if got[j] != want[j])
            raise ValueError(f"frame {i} at {j%64},{j//64}: got {got[j]}, expected {want[j]}")
        print(f"frame {i} matches: {sum(map(bool, got))} covered, sha256 {hashlib.sha256(got).hexdigest()}")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
