# Tang Nano 20K streaming scenes at 54 MHz

The `stream54` profile targets fresh 1024×600 frames. It keeps `pipe` and
`pipe96` available as comparisons. The improved multicycle RV32IM core,
front end, rasterizer and SDRAM controller share the 54 MHz system PLL.
HDMI uses a separate 48.6 MHz pixel clock and 243 MHz serializer clock.
At 1312 × 624 total clocks per scan, the panel refreshes at 59.363 Hz.

## Run

From the repository root with the OSS CAD Suite on PATH, the repository
version of fpr, the RISC-V GNU toolchain and the sibling fprisc clone
used by `tools/fprisc-pin.sh` available, run

```sh
src="$PWD/boards/tangnano20k/gpu/scene"
sh "$src/build.sh" sim stream54
sh "$src/build.sh" app stream54
sh "$src/build.sh" quiet stream54
sh "$src/build.sh" build stream54
cd build/gpu-scene-stream54
python3 "$src/castle.py"
openFPGALoader --scan-usb
```

Check the routing log for passing clocks. Set `serial` to the attached
Sipeed debugger's numeric serial. The SD card must already contain the
matching castle pack at sector 163840. This firmware only reads the card.
The following loads volatile SRAM, checks all eight views, measures 64
fresh frames and reads back the last selected view. Keep the port open
throughout the run as described in [USB-UART.md](../../../USB-UART.md).

```sh
openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect
python3 "$src/client.py" --sram --keep-display "$serial" boot load \
  pipe=0 pipe=1 pipe=2 pipe=3 pipe=4 pipe=5 pipe=6 pipe=7 dynamic pipe=1 dump
```

The monitor supports `load`, `upload`, `pipe=0` through `pipe=7`, `dynamic` and
`dump`. Use the older profiles for SD installation or replay of trained
lists. The `dynamic` benchmark rebuilds the next camera from the packed
world-space triangles during rasterization. It repeats the eight poses,
checks the previous page's signature at each flip, and sends the measurements
only after the timed interval. The first flip primes the pipeline. Work time
excludes waiting for presentation. Presented FPS includes that wait.
The overlap counter counts clocks where the geometry engine is busy and
the raster walker is scanning, including stalls inside the front end.

## Forest, village and mountain

The [landscape generator](../landscapes.py) builds eight textured STL
meshes per scene using the same pack format as the castle. The forest
has a creek, footbridge and campsite. Six cottages surround a fountain
and windmill in the village. A waterfall runs from the mountain peaks
into a lake beside a cabin.

Use the same FPGA image with the updated 45,980-byte monitor. After
building as above, run from `build/gpu-scene-stream54` with `src` and
`serial` set. This keeps the castle pack and each scene's readback in
separate directories. The board stays on the last view.

```sh
set -e
python3 "$src/client.py" --sram --keep-display "$serial" boot load pipe=1
for scene in forest village mountain; do
    mkdir -p "$scene"
    (
        cd "$scene"
        python3 "$src/landscapes.py" "$scene"
        python3 "$src/client.py" "$serial" upload \
            pipe=0 pipe=1 pipe=2 pipe=3 pipe=4 pipe=5 pipe=6 pipe=7 \
            dynamic dynamic dynamic pipe=0 dump
    )
done
```

The first command uses the SD castle for comparison. To run without
a card, skip it and include `--sram --keep-display` before the serial
number and `boot` before `upload` in the first scene directory, with
`scene.bin`, `scene.fs` and `quiet.fs` linked from its parent.

`upload` reads the local `castle.pack` and sends it directly into the
256 KiB SDRAM scene region. The monitor requests each 512-byte block
with `>` and temporarily allows binary 0x03 through the UART. The SD
and UART paths share the size, CRC, STL and texture checks. An interrupted
upload can leave the receiver waiting for data. Reload SRAM and boot
again in that case. Neither path writes flash or SD.

### Tang Nano 20K results, 21 December 2026

Each row covers three 64-frame runs with the same 54 MHz clock,
1024×600 scanout and eight camera poses. The monitor rebuilds geometry
on every frame. Work time excludes waiting for presentation. Scene
transfer, texture upload and serial readback are outside the benchmark.

| Scene | Pack CRC | Facets | Mean work | Refreshes per 64 frames | Presented FPS |
| --- | --- | ---: | ---: | ---: | ---: |
| Forest | `4662620e` | 1,029 | 16.37 ms | 96 | 39.58 |
| Village | `5c89d723` | 1,216 | 17.68 ms | 96 | 39.58 |
| Mountain | `acb6f1eb` | 898 | 16.72 ms | 96 | 39.58 |

All three average more than 30 FPS. At 59.363 Hz the mix of one and
two refreshes per frame produces uneven pacing. The first mountain mesh
(872 facets) needed 18.01 ms and presented 29.68 FPS. Ending the lake
at the shore and the meadow inside the central peak reduced the area
processed by the rasterizer even with 26 more facets.

All 24 scan signatures matched the software reference. The runs reported
zero late lines and signature errors. Each view 0 UART readback matched
all 614,400 palette indices. These are digital checks before the panel.

## What runs on the board

Both [boot.fpr](boot.fpr) and [scene.fpr](scene.fpr) compile with `--system=bare-metal --profile=builtin --target=rv32`
from the source pin in `fprisc.lock`. There is no C firmware, OS or heap on
this profile. The linker uses a board-specific RV32 assembly startup and
primitive ABI in [rv32.S](rv32.S). It implements the subset used here,
including tagged small Int, Bool and Unit, direct addresses, I32 values and
volatile memory. Keep Addr and I32 monomorphic and out of generic operations,
heap data and closures. Out-of-range Int operations trap. Audit new primitives
and rerun the CPU tests on compiler changes. The full boxed runtime and
RV64 raw ABI are outside this target.

* [boot.fpr](boot.fpr) waits silently for a UART query. It checks the upload
  length and CRC before jumping to local RAM for small probes or SDRAM for
  the monitor. A card can never provide the program.
* [scene.fpr](scene.fpr) initializes SDHC/XC over SPI, checks pack bounds and
  CRC, decodes binary STL, calculates face normals, chooses the UV mapping,
  packs three vertices per face, uploads the texture atlas and drives the
  frame pipeline. It also handles UART input, counters and RLE readback.
* [scene.ld](scene.ld) keeps the upload contiguous. Startup copies selected
  hot functions to local RAM so their instruction fetches do not contend
  with graphics DMA. Local RAM reserves 2 KiB for bin addresses, scratch and the CRC table,
  10 KiB for code and 4 KiB for the stack.

## Data flow

The FP-RISC HDL [board](../stream54.fpr) connects the CPU, fabric, raster
lanes and [SDRAM controller](../../../rv32imac/sdram.fpr) to the
[SystemVerilog front end](../triangle_stream.v). A single MMIO launch
replaces the per-triangle dot-product transactions. The CPU supplies signed
Q8 rotation coefficients and the facet count. Hardware streams three packed
words per face, projects the vertices and builds three edge planes. It
time-shares twelve multipliers and three restoring dividers across Z, U and V.
Division truncates toward zero before tile translation, including negative UVs.
Eight multipliers handle projection, six handle edges and twelve translate
planes. The CPU and OP-V port account for the other seven multipliers.
Two projection DSPs multiply by three before rounding X and Y from
their guard bits. That gives exactly the reference scale of six with
one less bit of right shift.

The engine tests each candidate tile at the maximizing corner of each
edge. A negative maximum rejects the whole intersection. Surviving commands
retain submission order, so equal-depth ties agree with the reference.
This is conservative visibility rejection. Occlusion is still resolved by
per-pixel depth testing. No visibility training is required.

| SDRAM range | Contents |
| --- | --- |
| 0x80000000–0x8003ffff | Original SD pack, up to 256 KiB |
| 0x80040000–0x8004efff | Uploaded monitor, up to 60 KiB |
| 0x80050000–0x8005ffff | Up to 5,100 three-word facets |
| 0x80080000–0x8033ffff | Directory 0 command storage |
| 0x80340000–0x805fffff | Directory 1 command storage |
| 0x80600000–0x807fffff | Two 1 MiB scanout pages |

The CPU computes the bin offsets once at boot and adds the directory stride when drawing. Hardware
exposes only the live count for each bin. Each directory contains 80 bins. Tiles 24–39 have 384 slots each and the
rest have 256. Capacity overflow is reported before displaying a partial
frame. Each slot occupies a 32-word SDRAM burst and the rasterizer consumes
its first 20 words. Writes share the existing framebuffer burst port. The
registered write word matches the latency of the synchronous tile RAM.

## Checks

The simulation executes the compiled boot ROM on the improved CPU, rejects
oversized and corrupt uploads, and exercises OP-V and stalled memory. A
separate test drives all four SDRAM clients. The host-only [oracle](golden.c)
compares all raster-visible fields of all eight views to the original scalar
implementation. With Verilator installed, two full frames also exercise
overlapped geometry, bin DMA, rasterization and video. Their palette indices
are compared byte-for-byte to [verify.py](../verify.py). These frame tests
drive MMIO directly. The board run exercises the actual Builtin monitor.

## Castle board results, 21 December 2026

The Tang Nano 20K ran the 54/54 MHz profile in volatile SRAM with the
1024×600 HDMI output active. The 3,832-byte Builtin ROM accepted the
original 44,772-byte Builtin monitor. It read the 79,872-byte castle from SD
(CRC `e8db93f3`) in 384 ms. Total startup including validation, decoding,
packing 1,407 facets and loading textures was 3.43 s.

After the initial view, each of the eight poses was measured once with
active scanout. The last measurement of view 1 followed the dynamic runs.

| View | Draws | Tile commands | Setup (ms) | Raster and transfers (ms) | RGB signature |
| ---: | ---: | ---: | ---: | ---: | --- |
| 0 | 1187 | 2788 | 7.757 | 27.917 | `58b1b708` |
| 1 | 1391 | 3251 | 8.810 | 29.405 | `8dc049fb` |
| 2 | 1186 | 2746 | 7.666 | 27.967 | `81d6a71b` |
| 3 | 1391 | 3280 | 8.842 | 29.486 | `e46f228d` |
| 4 | 1187 | 2792 | 7.710 | 27.850 | `964914ab` |
| 5 | 1391 | 3219 | 8.793 | 29.337 | `243396c4` |
| 6 | 1186 | 2742 | 7.779 | 27.980 | `038bc339` |
| 7 | 1391 | 3252 | 8.892 | 29.183 | `d15b20d7` |

Mean fresh setup fell from 113.96 ms for the 54 MHz scalar `pipe` path
to 8.28 ms. Raster and transfers rose from 24.94 ms to 28.64 ms.
The earlier 7.20 FPS figure was computed before synchronization.
The new sequential path gives 27.08 FPS on the same basis. The trained
`pipe` replay at 59.363 FPS remains a separate workload.

Three 64-frame `dynamic` runs each took 128 refreshes. Each reported
**29.682 presented FPS**, zero late lines and zero signature errors.
Mean work time was 28.69 ms with 7.44 ms of geometry/raster overlap.
All eight hashes matched the software renderer. UART readback of view 1
matched all 614,400 palette indices. These checks cover the framebuffer
and the digital input to the transmitter. They do not measure the panel.

The limiting stage is now rasterization and transfer. A frame must fit
in 16.85 ms to present every refresh on this panel. Timing analysis
estimated 76.24 MHz on the 54 MHz system clock. That estimate is internal
to the FPGA and does not qualify external memory timing at higher speeds.
The post-route report lists 11,784 LUT4s, 6,222 flip-flops, 38 of 46 BSRAMs,
45 of 48 multipliers and both PLLs.

Two details mattered on hardware. An earlier build returned incorrect
bin base addresses for tiles 29 and 33 despite storing correct descriptors.
Computing offsets in the firmware fixed those reads. Diagonal views still
showed occasional one-pixel errors in the projected edges, even after
registering the DSP outputs. With the two additional scaling DSPs and
explicit guard-bit rounding, the complete test passed. The earlier
mismatches did not reproduce in RTL simulation. Keep the board checks
when changing these paths.
