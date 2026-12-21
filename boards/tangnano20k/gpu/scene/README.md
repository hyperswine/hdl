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
* Facets of closed solids carry STL attribute 1 and every profile draws
  them from the front only. `castle.py --two-sided` writes the earlier
  pack (CRC e8db93f3), which the dated results below used.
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

## HDMI output

The optional `hdmi` profile adds video to the fast scene system. Connect
the Nano 20K's HDMI port to a display that accepts 640×480 at 60 Hz.
Expect a dark blue screen until a picture is presented. The 128×128 GPU
image is centered at 3× integer scale (384×384) with the same palette
as the UART preview. The signal is DVI-compatible RGB over HDMI. It has
fixed timing, no audio and no EDID negotiation.

From the repository root, with the castle already installed on the card:

```sh
src="$PWD/boards/tangnano20k/gpu/scene"
sh "$src/build.sh" sim hdmi
sh "$src/build.sh" app hdmi
sh "$src/build.sh" build hdmi
cd build/gpu-scene-hdmi
python3 "$src/castle.py"
serial=2025030317
openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect
# Check the device and the final timing report before loading SRAM.
openFPGALoader -b tangnano20k --ftdi-serial "$serial" -m scene.fs
python3 "$src/client.py" "$serial" boot probe load 1
# Exercise all angles and compare playback with their UART readbacks.
python3 "$src/client.py" "$serial" 0 1 2 3 4 5 6 7 play 1
```

None of those commands writes the card or FPGA flash. After startup,
`view.sh` also updates the display. A number selects a view and waits for
one complete scan before returning the framebuffer. The client checks the
RGB signature and writes `scanoutN.png` from those indices. This checks
the input to the encoders. A sink is needed to check the serialized
signal, cable and display.

`play` prepares any missing lists and renders 64 frames without UART
transfers in the loop. Each angle lasts eight refreshes. A new snapshot
is requested every refresh, even for repeated angles. The firmware
checks repeated signatures and reports the number of elapsed blanking
intervals. The client compares each angle with any individual views it
has already verified in that session. `bench` times GPU work alone and
leaves the displayed snapshot unchanged.

### Hardware

* [Sipeed's example](https://github.com/sipeed/TangNano-20K-example/tree/main/hdmi)
  provides the board pin reference. The differential pairs are clock on
  33/34, blue on 35/36, green on 37/38 and red on 39/40.
  [Apicula DVI](https://github.com/YosysHQ/apicula/tree/master/examples/DVI)
  and [TangNanoGPU](https://github.com/pschatzmann/TangNanoGPU) show the
  open-toolchain clock and serializer arrangement used here. The local
  transmitter uses Gowin primitives with no encrypted IP.
* The second PLL makes 126 MHz from 27 MHz. CLKDIV divides by five for
  25.2 MHz pixels, 800 clocks per line and 525 lines per frame. Three
  OSER10 blocks send 10-bit TMDS symbols LSB first at 252 Mbit/s per
  lane. Four TLVDS_OBUF pairs carry the data and forwarded pixel clock.
* The loader fits in a 1 KiB ROM. This frees three BSRAMs, bringing the
  total available for the extra frame and palette to nine. The four
  raster lanes and their separate texture copies stay intact. During
  vertical blanking the display unit reads four indices at a time into
  a 16 KiB dual-clock RAM. This takes 8,192 system clocks out of about
  1.43 ms of blanking. Scanout never requests SDRAM.
* The unused sound page becomes the display interface. After the GPU
  drains, write offset 0 at 0x10003000 to request a snapshot. Wait for
  bit 0 (pending or copying) to clear before touching the GPU again.
  Bit 1 indicates a valid snapshot. Bits 31–16 count completed scans
  modulo 65,536. Offset 4 holds the latest scan signature. A toggle
  synchronizer transfers the end-of-picture event with the stable
  signature. Starting at zero, each visible RGB pixel rotates the
  previous 32-bit value left five bits and adds 0xRRGGBB modulo 2³².
* `sim hdmi` checks every TMDS byte, control symbols, running disparity,
  two full rasters, blanking-only copies, MMIO and every visible pixel
  using synthetic lane data. `sim fast` covers the underlying renderer.
  Synthesis asserts that all serializers and differential buffers remain.

### Tang Nano 20K validation

The routed design passed the 54 MHz constraint with an estimated
57.79 MHz system limit. The pixel domain also passed the tool's
conservative 54 MHz constraint (actual clock 25.2 MHz). The design
used 11,348 LUT4s, 3,264 flip-flops, 7 MULT18X18 blocks, both PLLs and
all 46 BSRAMs. The 126 MHz clock drives dedicated serializer hardware.

On a GW2A(R)-18(C) loaded via SRAM, the existing 79,872-byte card
scene passed its CRC and SDRAM checks. All eight views matched the
Python rasterizer pixel for pixel. The on-chip RGB signatures matched
the reconstructed 640×480 pictures. Cached throughput was 215.14
renders/s with scanout running. Three runs of 64 consecutive snapshots
each measured 60.00 Hz. Playback timing uses 63 intervals
between 64 completed copies, excluding the final signature wait.
These checks end at the TMDS encoder inputs. External display lock and
electrical signal quality have not been verified.

## Native 1024×600

The `wide` profile projects the STL vertices directly into 1024×600.
It expands the orthographic camera by 6× before rounding positions,
keeping square pixels. Each sample has its own coverage, texture and
depth tests. The four-lane GPU renders 40 tiles of 128×120. The display
uses the 256-entry palette and reads one byte per native pixel.

Run from the repository root with the existing castle on the card.

```sh
src="$PWD/boards/tangnano20k/gpu/scene"
sh "$src/build.sh" sim wide
sh "$src/build.sh" app wide
sh "$src/build.sh" build wide
cd build/gpu-scene-wide
python3 "$src/castle.py"
serial=2025030317
openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect
# Verify final routing passes before loading volatile SRAM.
openFPGALoader -b tangnano20k --ftdi-serial "$serial" -m scene.fs
python3 "$src/client.py" "$serial" boot probe load wide=1 repeat dump
```

From the repository root, `sh boards/tangnano20k/gpu/scene/view.sh wide=3`
changes the displayed angle. `scalar=3` runs the same scene with the
dot products computed by CPU software. `repeat` redraws the last list.
`dump` reads the active indexed buffer over UART and saves a native
PNG. For a full pixel comparison, run `wide=1 dump` together in the
client with a matching castle.pack present. The host reference takes a
few seconds. The UART transfer and host checks are outside the timers.

### Memory and display

* The CPU projects each face once and appends clipped commands in draw
  order to the affected tile lists. It shifts each quantized plane
  origin by whole pixel offsets, preserving interpolation at seams.
  The tile ID is written to GPU offset 4 before the draw count at
  offset 0. Empty tiles still clear and copy.
* One cached view occupies 40 slots of 128 KiB at 0x80100000.
  Each slot holds up to 1,638 commands. The firmware rejects an
  overflow before rendering. Two 1 MiB slots at 0x80600000 and
  0x80700000 hold the front and back pictures.
* Display offset 4 starts a tile transfer, with destination page in
  bit 13, first line in bits 12–3 and tile column in bits 2–0. Wait
  for bit 0 of offset 0 to clear before reusing the raster banks.
  Writing 2 or 3 to offset 0 requests page 0 or 1 at vertical blank.
  Reading bits 2–1 returns the last fully scanned page and enable.
  Offset 4 reads its RGB signature. Offset 8 counts late lines.
* The 54 MHz SDRAM controller interleaves refresh and GPU/CPU requests
  with one open-row read per line. It issues 256 consecutive single-word
  reads, auto-precharges on the last and alternates between two on-chip
  lines. The wide mode uses a 243 MHz serializer clock and 48.6 MHz
  pixels, with 1,312 × 624 total clocks per frame (59.36 Hz nominal).
  The porch and sync positions follow the [1024×600 modeline](https://forums.raspberrypi.com/viewtopic.php?t=372834).
  This fixed DVI timing requires a compatible HDMI sink.

### DSP comparison

The 36 extra MULT18X18s in [setup.fpr](setup.fpr) compute the nine
numerators for depth, U and V at the triangle origin and along X and Y.
Each derivative uses three products. Each 23-bit origin dot product
uses six, splitting each edge into signed high and unsigned low parts.
The registers occupy nine words at 0x0c000000 in this profile. Writes
supply packed derivatives, edge values and attributes. Reads return
the three triples after three clocks. The CPU still normalizes by area
and builds the lists. Both paths use the same OP-V projection and
four-lane rasterizer. The extra DSPs accelerate setup only.

On the physical board, with continuous scanout of the existing castle
scene (CRC e8db93f3), each of eight angles was tested twice in each
setup mode and twice using the cached list. Order alternated by angle.
All 48 full-frame RGB signatures matched the Python reference with no
late lines reported. The UART dump of view 1 also matched all 614,400
indices. The signature covers encoder inputs. No external HDMI receiver
was used to validate the electrical output.

| Mean time across eight views | Scalar setup | DSP setup | Cached |
| --- | ---: | ---: | ---: |
| Projection, setup and binning | 146.015 ms | 137.792 ms | 0 ms |
| Rasterization and list reads | 54.790 ms | 54.777 ms | 54.797 ms |
| Tile copies and control | 31.529 ms | 31.622 ms | 31.619 ms |
| Total before presentation | 232.334 ms | 224.191 ms | 86.415 ms |
| Renders per second | 4.30 | 4.46 | 11.57 |

These rates exclude the wait for a completed display scan. The 5.63%
setup time saving is smaller than the increase in physical multipliers
because register transfers, divisions and command writes remain.
The final route passed 54 MHz at an estimated 57.19 MHz. The timing
report lists 14,745 LUT4s, 5,102 flip-flops, 39 of 46 BSRAMs, both PLLs
and 43 of 48 MULT18X18s. The DSP count measures allocation. We did not measure duty
cycle. Simulation covers signed products, concurrent tile writes and
line reads, sync and all visible pixels.

## Pipelined 1024×600

The `pipe` profile keeps the native camera, four texture units, 54 MHz
clock, 43 multipliers and 48.6 MHz pixel clock. It changes the tile
shape, SDRAM scheduling and command format. Use its matching firmware.
The previous `wide` build remains available for comparison.

```sh
src="$PWD/boards/tangnano20k/gpu/scene"
sh "$src/build.sh" sim pipe
sh "$src/build.sh" app pipe
sh "$src/build.sh" build pipe
cd build/gpu-scene-pipe
python3 "$src/castle.py"
serial=2025030317
openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect
# Check device identity and the final 54 MHz report first.
openFPGALoader -b tangnano20k --ftdi-serial "$serial" -m scene.fs
python3 "$src/client.py" "$serial" boot probe load pipe=1 serial again dump
python3 "$src/client.py" "$serial" train=0 train=1 train=2 train=3 train=4 train=5 train=6 train=7 flips cache=1 dump
```

The commands assume the same castle pack is already on the card.
`pipe=N` rebuilds all commands with DSP setup. `cpu=N` uses scalar dot
products with the same vector projection. `again` renders the resident
list. `serial` runs that list while waiting after every tile transfer,
to isolate the effect of overlap. `dump` returns the actual 614,400
indices. With a local pack the client checks each view's scan signature
against the Python reference, then compares the dump pixel by pixel.

### Frame pipeline

* The loader computes material mapping once for each static face and
  packs the vertex attributes for aligned reads. A new camera angle still
  runs the OP-V transforms, projects triangles, computes gradients and
  bins on the board. The setup loop keeps temporary values in registers
  and takes a single exact division for bounded intercepts. The split
  division handles larger numerators. A conservative edge test rejects
  bins wholly outside any triangle edge.
* Each draw command starts on a 128-byte boundary. GPU offset 4 supplies
  a byte address. Offset 0 takes the count in bits 12–0, the destination
  colour bank in bit 16 and optional visibility mode in bit 17. The
  SDRAM controller prioritizes refresh and display fetches, then reads
  twenty words from an open row for the next command. CPU requests and
  32-word tile writes use the other slots. A transfer finishes its open
  row before handing over the port.
* A tile covers 128×60 pixels. Each lane issues a synchronous depth and
  texture read and commits the previous result, processing four samples
  per clock. Distinct group addresses within each draw and one drain
  cycle between draws avoid same-address hazards. Two separate colour
  banks let the next tile reuse the depth RAM while the previous colour
  bank streams to SDRAM. Bit 14 of the transfer command selects its
  source. Bit 0 of display status stays set through the final row.
* The overlap counter at display offset 12 counts system clocks with a
  tile transfer pending while the walker is running, including stalls
  in the memory controller. It measures concurrency. Use the matched
  `serial` / `again` times to measure the actual speedup.
* The scratch space at 0x800e0000 holds 80 bins of 256 records plus
  ten 512-record spill bins. Overflow is reported before dispatch.
  Two complete framebuffer pages still occupy 0x80600000 and 0x80700000.

### Static visibility cache

`train=N` builds the ordinary list, then uses both colour banks to record
the ID of the winner of each depth test. The CPU scans the IDs, drops
commands that never win and clips each surviving command to the bounding
box of its winners. It shifts the origin using the original quantized
gradients. Draw order, inclusive edges and strict depth ties are preserved.
Each view gets a 256 KiB slot at 0x80400000 plus N times 256 KiB, with
room for 2,045 commands after the header. The optional pass costs time
up front and is valid only for fixed geometry, coverage, depth and camera.
Loading the scene invalidates all eight slots.

`cache=N` reloads the compact list and rerenders it from scratch, including
clears, edge tests, depth, texture reads and writes to SDRAM. The cache
stores no rendered pixels. `flips` primes view 0 and then cycles through the
eight trained views for 64 flips with no UART traffic between frames.
Each iteration retrieves a list, renders all 80 tiles, requests a page
change and waits for the active page in status bits 4–3. The completed
page in bits 2–1 and its RGB hash trail the active page by one scan.
The firmware checks repeated hashes. The client checks all eight hashes
against the pack. The flip rate includes display synchronization. The
separate work timer ends after the final tile transfer.

### Physical results for the pipeline

The same castle (79,872 bytes, CRC e8db93f3) ran on the GW2A(R)-18(C)
with active HDMI scanout. Each of three runs presented **64 different
successive frames in 64 refreshes**, cycling through the eight prepared
angles. The FPGA measured 59.363 flips/s and 6.59 ms of list selection,
rasterization and transfer work per frame. No late lines or unexpected
RGB signatures were reported. This measures the page flips and RGB input
to the transmitter. External display lock remains unverified.

| Mean across eight views | Setup | Render including transfers | Renders/s before sync |
| --- | ---: | ---: | ---: |
| New view, CPU dot products | 113.96 ms | 24.94 ms | 7.20 |
| New view, DSP dot products | 117.29 ms | 24.95 ms | 7.03 |
| Ordinary list, serial copies | — | 28.49 ms | 35.10 |
| Ordinary list, overlap | — | 24.94 ms | 40.10 |
| Compact list, serial copies | — | 9.98 ms | 100.21 |
| Compact list, overlap | — | 6.58 ms | 151.88 |

The ordinary list is the closest match to the old 11.57 renders/s cached
benchmark. Faster SDRAM commands, the full-rate walker and tighter binning
account for most of the improvement. Holding the new hardware and lists
fixed, overlapping the copies reduced time by 12.46% for ordinary lists
and 34.02% for compact lists.

The extra visibility pass averaged 597.43 ms per angle, in addition to
117.30 ms to set up the original triangles. A compact list has 1,002
commands on average versus 3,009 in an ordinary list. For changing
geometry or unprepared cameras, use the fresh-view rows. With the new
compiler settings, scalar dot products were slightly faster than sending
them to the DSP block. Both paths use the three-lane OP-V transform.
Material preparation also moved to load time. Card load and validation
before the first display rose from 322.60 to 349.60 ms.

The system clock passed at 54 MHz with an estimated limit of 58.63 MHz.
The final timing report lists 14,140 LUT4s, 5,412 flip-flops, 35 BSRAMs,
43 MULT18X18s and two PLLs. The `sim pipe` checks cover the generated
SDRAM pins, concurrent scanout, tile writes, the signed setup unit, depth
ties, consecutive draws, ownership IDs and transfer overlap.

To rerun the comparison from the output directory after loading the
scene and presenting one warm-up view:

```sh
set --
for n in 0 1 2 3 4 5 6 7; do
    set -- "$@" "cpu=$n" "pipe=$n" serial again again serial \
        "train=$n" serial again again serial "cache=$n"
done
python3 "$src/client.py" "$serial" "$@" flips flips flips cache=1
```

### Multicycle CPU with a 2:1 clock split

The optional `pipe96` profile runs the improved multicycle core in RV32IM mode,
with the OP-V vertex unit, boot ROM and 16 KiB local RAM on the fast clock.
The rasterizer, setup DSPs, DMA, SDRAM controller, SD and UART share the
slow clock. The video PLL still supplies 243 MHz and 48.6 MHz. The CPU
and SDRAM share the other PLL. Its divided output drives the slow logic
and a non-inverting LUT forwards that clock to the SDRAM pin.
The extra CPU operand cycle isolates the register RAM outputs. Execute
registers the ALU result and next PC for retirement. This mode omits
compressed instructions and atomics.

Only accesses outside ROM and local RAM use the bridge in `split.v`.
There is one outstanding request. Each side registers its payload before
the other side samples it, with two synchronizer stages on the toggle
in each direction. The vertex result stays stable while the CPU waits
for a GPU register read. There is no instruction prefetch, data cache
or write queue in this profile. The 54 MHz `pipe` profile still has its
one-word prefetch. This comparison changes both clock speed and CPU
implementation.

From the repository root with the Tang toolchain on PATH, run

```sh
src="$PWD/boards/tangnano20k/gpu/scene"
sh "$src/build.sh" sim pipe96
sh "$src/build.sh" quiet pipe96
sh "$src/build.sh" app pipe96
sh "$src/build.sh" build pipe96
cd build/gpu-scene-pipe96
python3 "$src/castle.py"
grep 'Max frequency' route.log
```

The split test boots the generated loader, uploads a small OP-V program
and checks stalled reads and writes. The GPU tests use the 48:48.6 clock
ratio and check all 600 rows. Timing estimates cover internal paths.
Check the final routed clocks and the board identity before loading SRAM.
With the same castle pack already on the SD card, run

```sh
serial=2025030317
openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect
set -- boot clock probe load cpu=0
for n in 0 1 2 3 4 5 6 7; do
    set -- "$@" "cpu=$n" "pipe=$n" again "train=$n" "cache=$n"
done
python3 "$src/client.py" --sram "$serial" "$@" flips flips flips cache=1 dump
```

`clock` compares CPU cycles with the device counter over approximately
50 ms. The ratio is measured, and the MHz conversion assumes the nominal
PLL frequency. PIPE and FLIPS packets include the device MHz in this
profile. The client interprets old packets at 54 MHz.

The optional `--sram` flag replaces the volatile image with `quiet.fs`,
opens the UART once, loads `scene.fs`, runs all commands and reloads
`quiet.fs` before closing, including on timeout. This leaves LEDs off
and TX idle. Use the existing client without that flag to talk to an
already running monitor. See [USB-UART recovery](../../USB-UART.md).

#### Castle trial on 2026-12-21

The first split version used the full multicycle core and a divided
clock. Its 96 MHz CPU passed the internal estimate at 101.22 MHz, but
the loader rejected the upload. Lower clock tests changed the PLL divider
on that route, adjusted the host baud and used the corresponding device
counter frequency. The original inverted SDRAM clock produced corrupted
burst reads despite a passing short RAM test. Changing the forwarding
LUT to non-inverting fixed the first view at 72/36 MHz.

| Earlier split route | Physical observation |
| --- | --- |
| 72/36 MHz | CPU/device counter ratio 2.000006. SD pack 79,872 bytes, CRC e8db93f3. View 0 matched reference signature 58b1b708 for both setup paths and a repeat. |
| 78/39 MHz | Probe passed. View 0 generated only 2,102 commands and failed the RGB check. |
| 84/42 MHz | Loader and clock check passed. SDRAM probe reported errors. |
| 96/48 MHz | ROM responded. No verified firmware launch on this route. |

View 0 at 72/36 MHz had 1,187 faces and 2,788 commands. CPU setup took
105.61 ms and the first render took 35.33 ms (7.10 fresh views/s for
that sample). DSP setup took 124.53 ms plus 36.92 ms to render. A repeat
with active scanout took 36.91 ms (27.10 renders/s). These observations
cover one angle and the FPGA-side scan signature only. The eight-angle
mean, full pixel comparison, synchronized flips and external HDMI display
were unverified in that first trial.

The final `pipe96` profile adds the registered operands and execution
results described above. With seed 3 its timing report estimated 113.61 MHz
for the CPU, 114.18 MHz for the memory domain and 150.85 MHz for the pixel
domain. It used 9,801 LUT4s, 5,007 DFFs, 37 BSRAMs, 43 MULT18X18s and two
PLLs. The router warned about dedicated routing to the SDRAM clock buffer.
External memory setup and hold still require validation. The 96/48 image
loaded into SRAM, but the USB-UART bridge was already silent, including
with the 27 MHz control design. That attempt produced no physical FPS result. The earlier 72/36 result should not be attributed to it.

#### Verified 72/36 MHz HDMI replay after reconnect

On 2026-12-21 the [USB reconnect](../../USB-UART.md) restored serial
communication. The 27 MHz greeter returned five greetings in five seconds.
The following tests used the final registered multicycle CPU, one routed
design and the original 79,872-byte castle pack (CRC e8db93f3). Only the
system PLL feedback divider, host baud and firmware timer conversion
changed between the clock trials. The video timing stayed at 1024×600
with a 48.6 MHz pixel clock.

| CPU / devices | Physical outcome after reconnect |
| --- | --- |
| 96 / 48 MHz | The ROM answered. The firmware upload timed out waiting for STL READY. |
| 84 / 42 MHz | SDRAM probe and pack CRC passed. View 0 returned 1,239 faces instead of 1,187 and failed verification. |
| 72 / 36 MHz | The measured cycle ratio was 2.000007. All eight scan signatures matched and the board owner confirmed the castle was visible on the HDMI display. |

The display briefly woke up during the unsuccessful loads. The transmitter
starts before firmware renders a frame. The visible castle, matching scan
signatures and pixel readback provide separate checks. View 1 returned
614,400 matching palette indices over UART and scan signature 8dc049fb.
These tests do not qualify the full SDRAM operating envelope.

| Eight-view mean with active scanout | Setup | Render with transfers | Throughput before display sync |
| --- | ---: | ---: | ---: |
| Fresh, CPU dot products | 148.23 ms | 38.03 ms | 5.37 FPS |
| Fresh, DSP dot products | 155.65 ms | 38.06 ms | 5.16 FPS |
| Ordinary list replay | — | 38.01 ms | 26.31 FPS |
| Compact replay including selection | 0.17 ms | 10.34 ms | 95.18 FPS |

Each of three 64-flip runs took exactly 64 refreshes at **59.363 FPS**
with no late lines or signature errors. Frame work averaged 10.44 ms.
This requires eight prepared views. Visibility preparation alone added
772.95 ms per view. For fresh geometry the earlier 54 MHz single-clock
profile was faster at 7.20 FPS. The comparison also changes the CPU,
prefetch, bridge and memory speed.

To reproduce on macOS, run the `pipe96` build, quiet image and castle
generation steps above. From the repository root with the same card, run

```sh
src="$PWD/boards/tangnano20k/gpu/scene"
sh "$src/build.sh" repack72 pipe96
cd build/gpu-scene-pipe96
serial=2025030317
openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect
set -- boot clock probe load cpu=0
for n in 0 1 2 3 4 5 6 7; do
    set -- "$@" "cpu=$n" "pipe=$n" again "train=$n" "cache=$n"
done
python3 "$src/client.py" --pipe72 --sram --keep-display "$serial" "$@" flips flips flips cache=1 dump
```

The repack keeps `scene.fs` and `scene.bin` intact. It produces
`scene72.fs` and `scene72.bin` from the same route and the 36 MHz timer
setting. Both matched the tested files byte for byte. The UART divider
remains 417, so `--pipe72` sets 86,331 baud after programming. With
`--keep-display`, the last frame stays on HDMI after successful completion
and a quiet UART check. On failure the client still loads `quiet.fs`.
Use `python3 "$src/client.py" --pipe72 "$serial" cache=1` to return to
view 1 on a running monitor with prepared views.

## Streaming geometry at 54/54 MHz

See the [stream54 build, Bare-metal Builtin firmware and checks](builtin/README.md) for fresh-frame rendering with the multicycle core.

[Generate and run the forest, village and mountain](builtin/README.md#forest-village-and-mountain) over UART without changing the SD card.

[Run a continuous 256-frame camera orbit](builtin/README.md#move-the-camera-every-frame) or measure one lap with scan timing.

[Run the lighthouse harbor detail sweep](builtin/README.md#harbor-detail-sweep) and compare frame pacing up to 5,055 triangles.
