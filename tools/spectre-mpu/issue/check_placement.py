"""Ensure the linker cannot spend unbudgeted bytes or trust a partial sweep."""
from place import choose
rows=[dict(shift_bytes=i,fills=80 if i<320 else 20) for i in range(0,8192,32)]
assert choose(rows,319)==(80,0)
assert choose(rows,512)==(20,320)
for invalid,budget in [(rows[:-1],512),(rows,-1),(rows+[rows[0]],32)]:
    try:
        choose(invalid,budget)
    except ValueError:
        continue
    raise AssertionError("invalid sweep accepted")
