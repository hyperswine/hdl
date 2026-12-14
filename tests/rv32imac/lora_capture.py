"""Detect SF7 BW125 preambles at 921 MHz, 1 MS/s unsigned IQ tuned 920.75 MHz."""
import sys
import binascii
import numpy as np

iq = np.memmap(sys.argv[1], dtype=np.uint8, mode="r")
n = 1024
t = np.arange(n)/n
chirp = np.exp(2j*np.pi*(256*t + 64*(t*t-t))).astype(np.complex64)
down = np.exp(2j*np.pi*(256*t - 64*(t*t-t))).astype(np.complex64)
hits = []
for off in range(0, len(iq)-2*n, 2*n*512):
    raw = iq[off:off+2*n*512]
    z = (raw[:len(raw)//(2*n)*(2*n)].astype(np.float32)-127.5).view(np.complex64).reshape(-1,n)
    spec = abs(np.fft.fft(z*chirp.conj(), axis=1))
    peak = spec.argmax(axis=1)
    ratio = spec.max(axis=1)/np.maximum(1,spec.mean(axis=1))
    for j in np.where(ratio > 35)[0]:
        hits.append((off//(2*n)+j,int(peak[j]),float(ratio[j])))
groups = []
for row in hits:
    if not groups or row[0]-groups[-1][-1][0]>2 or abs(row[1]-groups[-1][-1][1])>1:
        groups.append([])
    groups[-1].append(row)
# Fixed SF7, CR 4/5, explicit header, eight data bytes and two CRC bytes.
def decode(symbols):
    raw = (symbols[8:] - 1) % 128
    gray = raw ^ (raw >> 1)
    digits = []
    for block in gray.reshape(3,5):
        for i in range(7):
            digits.append(sum(((int(word) >> ((i-j)%7)) & 1) << j
                              for j,word in enumerate(block[:4])))
    data = bytes(lo | hi << 4 for lo,hi in zip(digits[::2],digits[1::2]))
    payload = bytes(v ^ mask for v,mask in zip(data, bytes.fromhex("ff fe fc f8 f0 e1 c2 85")))
    crc = binascii.crc_hqx(payload[:-2],0) ^ int.from_bytes(payload[-2:],"big")
    return payload, crc, crc == int.from_bytes(data[8:10],"little")

starts = []
valid = 0
for g in groups:
    if len(g)<9:
        continue
    start = g[0][0]*n
    z = (iq[start*2:(start+45*n)*2].astype(np.float32)-127.5).view(np.complex64)
    if len(z)<45*n:
        continue
    blocks = z.reshape(-1,n)
    d = abs(np.fft.fft(blocks[12:17]*down.conj(),axis=1))
    strength = (d.max(axis=1)/np.maximum(1,d.mean(axis=1))).max()
    if strength < 30:
        continue

    # Align to the preamble and remove its integer frequency offset.
    k = int(g[0][1])
    if k > 512:
        k -= 1024
    off = start - 8*k
    if off < 0 or off + 40*n > len(iq)//2:
        continue
    packet = (iq[2*off:2*(off+40*n)].astype(np.float32)-127.5).view(np.complex64)
    def bins(x):
        return np.argmax(abs(np.fft.fft(x.reshape(-1,n)*chirp.conj(),axis=1)),axis=1)%128
    sync = bins(packet[:14*n])
    symbols = bins(packet[16*n+256:39*n+256])
    if list(sync[-2:]) != [8,16]:
        continue
    starts.append(off/1e6)
    payload,crc,ok = decode(symbols)
    valid += int(ok)
    print(f"{off/1e6:.6f}s {payload!r} CRC {crc:04x} {'PASS' if ok else 'FAIL'}")
print("Packets",len(starts),"intervals (s)",np.diff(starts))
if not valid:
    sys.exit("No CRC-valid packets")
