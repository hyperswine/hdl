"""Build a ROM upload exercising dependent scalar and OP-V instructions."""
import struct
import zlib

words = [
    0xcc81f057, 0x00300293, 0x3e12e0d7,  # configure, x5=3, slide
    0x00700313, 0x5e0341d7,              # splat 7
    0x00200393, 0xb613e1d7,              # MAC 2 * (3,0,0)
    0x80000537, 0x00052583, 0x00b52223,  # load then store across bridge
    0x02628433, 0x00852423,              # x8=x5*x6=21, store
    0x027444b3, 0x00952623,              # x9=x8/x7=10, store
    0x408004b3, 0x0254c4b3, 0x00952823,  # x9=-x8/x5=-7, store
]
code = struct.pack(f'<{len(words)}I', *words)
upload = f'U{len(code):08x}{zlib.crc32(code):08x}{code.hex()}'.encode()
print(' '.join(f'{c:02x}' for c in upload))
