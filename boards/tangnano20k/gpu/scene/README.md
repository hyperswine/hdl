# On-demand textured STL rendering on Tang Nano 20K

The on-package memory on this board is 8 MiB of SDRAM. This separate
27 MHz profile uses the FP-RISC HDL RV32IMAC core, the board SDRAM
controller, Spectre-32 SPI and UART, and a new textured triangle unit.
The scene can change without resynthesizing. The FPGA firmware reads
binary STLs, computes vertices, sets up triangles and drives the GPU.
The host creates the example assets, installs them once and converts
captured palette indices to PNG.

## Request a view

With the scene resident, run from the hdl root on this Mac. The command
prints the PNG path. Angles 0 through 7 are 45 degrees apart.

```sh
sh boards/tangnano20k/gpu/scene/view.sh 1
```

The optional second argument selects a different FTDI serial. The
default is 2025030317. The board stays idle between requests. A power
cycle loses the SRAM design, firmware and cache. The SD scene persists.

## Rebuild

Use the [GPU toolchain](../README.md) including fpr, OSS CAD Suite,
RISC-V GCC, a host C compiler and Python 3. The simulator uses Icarus.
The client expects the Sipeed UART on macOS at 115200 baud, 8N1.

```sh
src="$PWD/boards/tangnano20k/gpu/scene"
sh "$src/build.sh" sim
sh "$src/build.sh" app
sh "$src/build.sh" build
cd build/gpu-scene
python3 "$src/castle.py"
openFPGALoader --scan-usb
serial=2025030317
openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect
# Check model, debugger and successful 27 MHz timing before the volatile load.
openFPGALoader -b tangnano20k --ftdi-serial "$serial" -m scene.fs
python3 "$src/client.py" "$serial" boot probe
```

The probe prints the error code, CRC-32 of the card CID, sector count,
SDRAM error count and clock counter as hexadecimal words. It tests
16 KiB at SDRAM offset 7 MiB. The boot command returns to the monitor
and transfers only the RV32 firmware to fast RAM. The monitor checks
the upload checksum before jumping. It never executes files from SD.

### Use the installed card

```sh
python3 "$src/client.py" "$serial" load 0 1 0
python3 "$src/verify.py" board0.raw board1.raw warm0.raw
```

Load clears the previous 256 KiB staging area, reads the complete
pack, checks its CRC, validates the directory, sizes, texture indices
and vertex ranges, decodes positions and uploads the atlas to GPU RAM.
It invalidates all projected commands. Rendering requires a successful
load. Each digit requests one redraw. The board returns a FRAME header
with view, draw count, clocks and cache-hit flag, then 16,384 bytes
and an END line. The client generates viewN.png at 5× nearest-neighbor.
For a different installed scene, use the matching local castle.pack for
verification or omit the local pack for capture alone.

### Install a replacement scene only on an expendable card

**This overwrites raw sectors and can corrupt a filesystem.** The slot
begins at LBA 163840 (80 MiB) and spans at most 512 sectors. The castle
uses 156 sectors through LBA 163995. No partition or FAT parser is
involved. Only SDHC/SDXC block addressing is supported. Check the
capacity and CID checksum printed by probe. Pass that checksum as
eight hexadecimal digits after the equals sign, replacing CID below.

```sh
python3 "$src/client.py" "$serial" write=CID load 1
```

The board rechecks the CID before writing. It buffers and validates
the entire upload, writes payload sectors first and header last.
There is no power-failure rollback. Only the write operation issues
CMD24. The controller always uses the onboard slot.

## Data and hardware

* The 512-byte directory starts with STL1, byte size, CRC-32 over
  bytes 12 through the padded end, and mesh count. Integers are
  little-endian 32-bit. Each 24-byte record holds offset, byte length,
  texture page and a 12-byte name. Eight 32×32 byte-indexed textures
  follow, then contiguous unmodified binary STL files and zero padding.
* Run castle.py to generate original assets. Replace individual .stl
  and .tex files and run castle.py --pack-only to keep edits. Meshes
  share one coordinate system with Z up. Use integer coordinates from
  −63 through 63, texture indices 0 through 63 and the palette in
  verify.py. The example uses eight files and 1,407 triangles.
* The 16 KiB fast RAM holds code and stack. SDRAM offset 0 holds the
  pack, 512 KiB holds decoded positions and 1–5 MiB holds eight
  512 KiB slots for projected command lists. One entry is 20 words.
  The maximum 256 KiB pack fits fewer than 5,100 triangles.
* The CPU rounds STL floats to integer world units, projects with an
  orthographic camera, skips degenerate or offscreen triangles and
  assigns planar UVs and three face brightness levels. It prepares
  commands while the GPU draws. Repeated views replay these commands
  from SDRAM. Every render clears and redraws the framebuffer.
* The accelerator replaces the pins page at 0x10002000. Offset 0 starts
  work (page bits 0–2, brightness 3–4, clear 5) or reads busy. Offset 4
  sets inclusive min X, min Y, max X, max Y in ascending bytes.
  Offset 8 selects an index or reads the addressed pixel. Offset 12
  writes a texel and offset 16 reads a free-running clock counter.
  Offsets 32–100 hold six triples (initial, X step, Y step) for three
  edges, depth, U and V. The GPU uses a read phase and a conditional
  write phase. A strictly greater 8-bit depth wins. Q8 texture
  coordinates wrap at 32. The host applies the palette after readback.
* This demo has a fixed camera radius, eight angles and 128×128 output.
  It has no perspective correction, arbitrary model transforms, generic
  filesystem or video output. The serial link needs at least 1.42 s for
  a frame. Render rates exclude transmission and PNG conversion.

## Measured on the Tang Nano 20K

The 79,872-byte example (CRC e8db93f3) took 255.07 ms to read from SD
and 683.93 ms total to initialize, clear staging memory, read, verify,
decode and upload textures. The eight views submitted 1,168–1,336 draws
each. Hardware clock counters measured 222.83–247.59 ms per first view
and 33.34–37.55 ms per repeated view. The design used 12,741 LUT4s,
2,414 flip-flops, 31 of 46 BSRAMs and 4 of 48 multipliers. The routed
estimate was 56.79 MHz. All measurements used the configured 27 MHz.

All 16 first and repeat captures matched the independent Python
rasterizer. The simulation runs host-compiled firmware triangle setup,
feeds the resulting register writes into the generated raster RTL for
views 0 and 1 and checks all pixels. It also tests invalid pack length,
page and texture data. The physical runs exercised RV32 execution, SPI,
SDRAM, UART, and the actual card.

## Combined profile

The optional `fast` profile uses the same SD pack, palette, projections,
per-triangle affine UVs, 128×128 depth and colour buffers, camera angles
and serial protocol. The original profile remains the default. Use
matching firmware and hardware. In particular, the two profiles have
different command registers and different SDRAM command representations.

From the repository root with the same toolchain as above, including
a Zve32x-capable assembler, run the following.

```sh
src="$PWD/boards/tangnano20k/gpu/scene"
sh "$src/build.sh" sim fast
sh "$src/build.sh" app fast
sh "$src/build.sh" build fast
cd build/gpu-scene-fast
python3 "$src/castle.py"
serial=2025030317
openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect
# Check the device and final post-route timing before loading volatile SRAM.
openFPGALoader -b tangnano20k --ftdi-serial "$serial" -m scene.fs
python3 "$src/client.py" "$serial" boot probe load 0 1 2 3 4 5 6 7 bench 0 1 2 3 4 5 6 7
python3 "$src/verify.py" board?.raw warm?.raw
```

The commands assume the castle is installed. Only the explicit write
operation in the installation section programs the card. The client
takes the clock rate from the optional final field in the fast profile's
LOADED and FRAME headers. The original packets mean 27 MHz.

On either profile, `bench` requires a populated command list for each of
the eight views. It redraws views 0 through 7 eight times, starting each
frame with a full clear. A free-running hardware counter measures the
entire sequence, including CPU dispatch, stalls and the last pixel write.
There is no readback between frames. Captures on either side of the
batch check the first render and cached result of every view separately.

### Where work overlaps

* On idle bus cycles the fast RAM reads the word following the PC.
  A matching read can use that word immediately. A nonmatching request
  falls back to the two-cycle path. Only the fast profile enables this
  behavior in the Spectre fabric.
* The RV32 core issues the fixed VL=3, SEW=16 OP-V subset from the
  original GPU example. A registered product feeds the accumulators.
  Each vertex uses both coordinates for horizontal position and camera
  depth. Three DSP lanes perform the MACs in parallel. The CPU reads
  each pair of signed outputs at offsets 20, 24 and 28. It finishes
  projection, mapping and plane setup and writes 20-word commands to
  SDRAM. A new view builds a full list before dispatch.
* A write to offset 0 starts a frame. Bits 18–16 select the 512 KiB
  view slot and bits 12–0 give the triangle count (up to 5,100).
  The GPU takes the SDRAM port for its reads. CPU requests for SDRAM
  wait, while code in fast RAM can still run and poll status. The
  staging registers hold one complete upcoming triangle while the
  walker scans the active triangle. The next descriptor cannot overwrite
  either. Busy stays high until the last depth and colour writes.
* Four lanes handle four adjacent samples of a single draw, keeping
  triangle order and a common depth buffer. The CPU aligns plane
  origins after rounding gradients. Inclusive edges reject extra
  samples. Each lane owns an atlas copy and four interleaved framebuffer
  banks. Reads and depth-tested writes alternate. A clear enables all
  sixteen banks together and completes in 1,024 clocks.
* The fixed-area tile demos and independent render targets remain
  separate experiments. This path walks bounded spans for arbitrary
  triangle areas. It does not need the 48-multiplier configuration
  used by the multi-target demos. Vertex operations here are integer
  operations. The core is still single-issue and implements a small
  vector subset.

The fast testbench feeds command lists from host-compiled scalar
projection into the generated command reader, walker, lanes and RAMs.
It checks SDRAM addresses under stalls, counts accepted commands and
clear clocks, then compares every pixel. The fetch test covers cold
and sequential reads, a branch, ROM aliasing and a store. The physical
test also exercises real OP-V instructions, SDRAM refresh, firmware
and the card.

### Matched physical benchmark

Both SRAM loads used the same 79,872-byte scene on the same card
(CRC-32 e8db93f3). The two builds use different clocks and different
firmware paths. This comparison measures the combined effect.

| Hardware counter measurement | Base, 27 MHz | Fast, 54 MHz |
| --- | ---: | ---: |
| SD read | 255.08 ms | 134.19 ms |
| Load including validation and texture upload | 683.94 ms | 322.60 ms |
| First render, mean of eight angles | 235.20 ms | 102.20 ms |
| Clocks for 64 cached renders | 61,038,933 | 16,063,938 |
| Mean cached render | 35.323 ms | 4.648 ms |
| Cached renders per second | 28.31 | 215.14 |

The two batches each submitted 80,088 triangles. The fast profile
needed 73.7% fewer clocks per cached frame. Together with the
doubled clock this gave 7.60× throughput. First views sped up 2.30×.
The CPU still performs triangle setup and divisions on a cache miss.
These timings exclude the 115200-baud serial image transfer. All eight
first views and all eight cached views matched the baseline captures
and the Python reference, byte for byte.

The default timing-weighted placement reached 53.46 MHz. The standard
router with seed 3 reached an estimated 55.60 MHz, passing the 54 MHz
constraint. Only the passing fast image was loaded. It used 12,947
LUT4s, 3,001 flip-flops, 40 of 46 BSRAMs and 7 of 48 MULT18X18s.
