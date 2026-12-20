"""Eight 16x16 tiles. Each texel addresses one of 64 material colors."""
import sys


def tile(m, x, y):
    rim = min(x, y, 15-x, 15-y)
    if m == 0:  # stone platform
        if rim == 0:
            return 5 if x+y < 16 else 2
        return 3 + (x+y) % 2
    if m == 1:  # contact shadow
        return 1
    if rim == 0:
        return 0
    if rim == 1:
        return 7 if min(x, y) == 1 else 3
    if x in (2, 13) and y in (2, 13):
        return 7
    if m == 2:  # timber shipping crate
        if min(abs(x-y), abs(x+y-15)) <= 1:
            return 6 if x != y else 5
        return 1 if x % 4 == 0 else 3+(x*7+y//6) % 2
    if m == 3:  # reinforced cooling vents
        if 4 <= x <= 11 and 4 <= y <= 11:
            return (1, 2, 6)[y % 3]
        return 4 if rim > 2 else 3
    if m == 4:  # windows on a tall module
        if 3 <= x <= 12 and 3 <= y <= 12:
            return 2 if x in (7, 8) or y in (7, 8) else 6+((x+y)//4 % 2)
        return 4
    if m == 5:  # medical supplies
        if (6 <= x <= 9 and 3 <= y <= 12) or (6 <= y <= 9 and 3 <= x <= 12):
            return 7
        return 4 if rim > 2 else 3
    if m == 6:  # caution stripes
        return 5 if (x+y) % 6 < 3 else 1
    return 4


def atlas():
    return bytes(8*m+tile(m, x, y) for m in range(8) for y in range(16) for x in range(16))


if __name__ == "__main__":
    sys.stdout.buffer.write(atlas())
