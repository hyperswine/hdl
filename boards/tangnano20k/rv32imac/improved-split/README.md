# Improved RV32IMAC split-clock experiment

This opt-in Tang Nano 20K target uses the non-pipelined improved core at
84 MHz. The 64 KiB two-way, write-through cache sits on the CPU side.
Its response register adds one CPU cycle and holds off a duplicate request.
The Verilog bridge holds one registered request until a toggle returns from
the 48 MHz memory domain. Only toggles use two-flop synchronizers. Each
payload stays stable until the destination samples it after synchronization.
Both domains wait for both PLLs and release reset locally.

The FP-RISC board wrapper uses the existing single-word CAS2 controller
with its scale-2 schedule. The SDRAM output clock is shifted by 225 degrees.
This differs from the SimpleRisc four-word burst controller. Check internal
timing, synchronizer placement and bundled-data delays on new routes. The
open-tool frequency report alone cannot certify external memory timing.

## Build and test

Use the same toolchain as the other Tang Nano targets. From the hdl root

```sh
target=boards/tangnano20k/rv32imac/improved-split
sh "$target/build.sh" 8 9 11 12
out=build/improved-split
openFPGALoader -b tangnano20k "$out/default/bench.fs"
python3 "$target/host.py" --test "$PORT"
python3 "$target/host.py" "$PORT" "$IMAGE"
```

Set PORT to the board UART and IMAGE to a word-padded flat benchmark binary
linked at 0x80000000. The host expects an FPR EXIT line. Reload SRAM before
each independent benchmark. The test overwrites all 8 MiB of volatile SDRAM.
Use the existing RV32IMAC pin map with UART RX on pin 70. Radio reset is
asserted and the LEDs are off.

Optional build arguments generate additional pN.fs images from the same
route, changing only the memory PLL phase (N times 22.5 degrees, N = 0..15).
For a complete sweep pass all sixteen numbers. Load each image into SRAM
and run the test before executing a benchmark. No board programming occurs
during build.

## ROM protocol and limits

At 115200 8N1 the ROM sends B at startup. M runs four uncached fill and
verify passes from ROM. Each returns an ASCII digit 0..3 and a little-endian
32-bit count of incorrect words. Patterns are zero, all ones, word index
times 0x9e3779b9 modulo 2^32 and its complement. B indicates readiness again.
U takes a little-endian 32-bit byte count then the binary. The ROM echoes
the image from memory. The host sends G only after checking every byte.

This diagnostic uses its own UART map at 0x10000000 (TX, status, RX at
offsets 0, 4, 8). The cache is enabled while executing in SDRAM. Use trusted,
static benchmark images without self-modifying code. The standard board
GPIO, boot firmware and WCET manifest do not apply here.

## Tang Nano 20K observations, 2026-12-15

The registered-response build passed the four-pattern test at 180, 202.5,
225, 247.5 and 270 degrees. Two fresh SRAM loads at 225 degrees verified the
98,836-byte FP-RISC classifier, retired 197,616,247 instructions and produced
train/test digests 354774 and 434626. The measured windows took 2,075,240,236
and 2,075,240,519 clocks (8.00 MIPS). The bitstream SHA-256 was
`c1e94a9461dba575bf52ed468b4dd9f5c61693710f2f7a2d81b93548c500c325`
with Yosys 0.63+49 and nextpnr 0.9-99-g4ace8952.

This is a placement-specific experiment. Reordering port declarations
produced another route that passed the memory test and readback but stalled
after DTREE BEGIN. Always verify the workload after a rebuild.

The earlier unregistered cache response completed the classifier at 63/48
but timed out at 84/48. Its 16-step sweep passed 0 and 112.5 through 337.5
degrees and failed 22.5 through 90 degrees. The ROM test bypasses cache and
cannot detect all CPU/cache timing failures. The physical cause remains open.
