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

The monitor supports `load`, `upload`, `pipe=0` through `pipe=7`, `dynamic`,
`orbit`, `shuffle=SEED`, `spin`, `stop` and `dump`. Use the older profiles for SD installation or replay of trained
lists. The `dynamic` benchmark rebuilds the next camera from the packed
world-space triangles during rasterization. It repeats the eight poses,
checks the previous page's signature at each flip, and sends the measurements
only after the timed interval. The first flip primes the pipeline. Work time
excludes waiting for presentation. Presented FPS includes that wait.
The overlap counter counts clocks where the geometry engine is busy and
the raster walker is scanning, including stalls inside the front end.

## Tile loop, empty tiles and back faces, 21 December 2026

Three changes took every scene to one frame per refresh. Each was
measured with one timed orbit on the Tang Nano 20K at 54/54 MHz.

| Scene | Before | Tile loop and empty tiles | With back faces skipped |
| --- | ---: | ---: | ---: |
| Castle | 29.29 ms, 29.68 FPS | 24.66 ms, 29.68 FPS | 13.68 ms, 59.36 FPS |
| Forest | 16.70 ms, 39.07 FPS | 11.99 ms, 59.36 FPS | 8.89 ms, 59.36 FPS |
| Village | 18.73 ms, 31.53 FPS | 14.12 ms, 59.36 FPS | 10.29 ms, 59.36 FPS |
| Mountain | 16.84 ms, 33.25 FPS | 12.12 ms, 59.36 FPS | 10.82 ms, 59.36 FPS |

Each cell is mean work per frame and presented FPS. Every orbit had
256 distinct scans in 256 refreshes and no late lines. The eight
preset views and four intermediate phases of each scene matched the
host renderer. Three shuffled orbits per scene (seeds 54, 2026 and
7319) matched the ordered signatures at every bearing, also at
59.363 FPS. A UART readback of castle view 1 matched all 614,400
palette indices.

* **Tile loop.** The monitor used to spend about 2,900 clocks per tile
  in checked Int arithmetic between one tile finishing and the next
  starting, with the rasterizer idle. It now steps a pointer through
  12-byte tile records, works out every register value while the
  current tile draws, and starts the next tile and the transfer with
  three writes. This needs no new FPGA image.
* **Empty tiles.** A tile without commands is plain background. The
  monitor keeps one flag per scanout page and tile, and leaves a tile
  alone once that page already holds background there: no clear and
  no transfer. Between 34 and 37 of the 80 tiles are empty in these
  scenes.
* **Back faces.** The generators set attribute word 1 on every facet of
  a solid that is watertight and wound counter-clockwise seen from
  outside ([castle.py](../castle.py) checks each one). The loader
  copies the bit to bit 29 of the vertex words and the setup engine
  drops such a facet when its projected area is positive, which on
  this y-down screen means it faces away. Castle draws fall from
  1,187–1,391 to 545–665 a view and setup from about 8.3 ms to 4.6 ms.
  Faces written with `face` (terrain sheets, roofs, sails) keep
  attribute 0 and show from both sides.

Skipping back faces changes the picture slightly: 0.1% to 1.1% of
pixels a view. With an 8-bit depth a back face drawn first could win a
tie against the front face of the same solid; those pixels now show
the front face. No pixel became background.

The packs changed with the attribute, so the scan signatures and CRCs
in the dated tables below belong to the earlier packs. `castle.py
--two-sided` and `landscapes.py SCENE --two-sided` write those earlier
packs byte for byte (castle CRC `e8db93f3`), and this image still draws
them as before: view 0 gives `58b1b708` at 23.27 ms. A card that holds
the earlier castle needs the matching local pack from `--two-sided`
for `load` to verify, or use `upload` with the new one.

| Scene | Pack CRC | One-sided facets | Draws, views 0 and 1 |
| --- | --- | ---: | ---: |
| Castle | `e4b7faf6` | 1,406 of 1,407 | 545, 656 |
| Forest | `88412780` | 926 of 1,029 | 421, 509 |
| Village | `1b323b4d` | 1,116 of 1,216 | 538, 663 |
| Mountain | `bdf3e3b9` | 584 of 898 | 523, 576 |

This image routed with an estimated 75.81 MHz on the 54 MHz clock,
using 12,428 LUT4s, 6,799 flip-flops, 38 of 46 BSRAMs and 45 of 48
multipliers. The monitor is 60,624 bytes of the 61,440 the upload
region holds.

## Move the camera every frame

Use the updated `stream54` monitor with the existing FPGA image. Rebuild
with `sh "$src/build.sh" app stream54` from the repository root and keep
the generated `scene.bin` alongside the FPGA images. From
`build/gpu-scene-stream54`, with the matching local castle pack, run

```sh
python3 "$src/client.py" --sram --keep-display "$serial" boot load orbit spin
```

`orbit` times one full revolution and returns to phase zero. `spin`
then keeps the camera moving independently of the host. The monitor
acknowledges the command once and remains silent during continuous
motion. The next command interrupts the loop after the current frame
and pending setup have finished. To pause and resume without reloading,
use these separate commands.

```sh
python3 "$src/client.py" "$serial" stop
python3 "$src/client.py" "$serial" spin
```

Each start begins at phase zero. To switch to another scene, run
`python3 "$src/client.py" "$serial" upload orbit spin` from its
[landscape directory](#forest-village-and-mountain). Keep the local
`castle.pack` matched to the data in SDRAM for verification.

The Builtin CPU computes a 256-entry Q8 rotation table at boot using
three fixed-point shears per step over the first octant and symmetry
for the remaining angles. Each submitted frame advances by 1.40625°
at fixed elevation and distance. The setup engine reads the original
triangles for the next pose while the current pose rasterizes. Both
`pipe=N` and `dynamic` retain their eight original views at phases
0, 32, …, 224. The step is per rendered frame, so speed changes with
scene complexity and presentation cadence.

The first flip primes the pipeline. Each of the next 256 flips records
the RGB signature of the previous page and the number of refreshes
it was visible. The CPU buffers the measurements until the lap ends.
`orbit.csv` contains one row per phase. The client checks scan timing
and compares the eight preset angles and four intermediate angles
against the Python renderer when a local pack is present.

### On-board orbits, 21 December 2026

One timed revolution per scene on the Tang Nano 20K at 54/54 MHz and
1024×600. The last two columns count how many frames were visible for
one or two refreshes at 59.363 Hz.

| Scene | Presented FPS | Mean work | Lap | One refresh | Two refreshes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Castle | 29.68 | 29.27 ms | 8.62 s | 0 | 256 |
| Forest | 40.10 | 16.69 ms | 6.38 s | 133 | 123 |
| Village | 31.53 | 18.72 ms | 8.12 s | 30 | 226 |
| Mountain | 33.62 | 16.83 ms | 7.61 s | 60 | 196 |

Each run produced 256 distinct digital scan signatures and zero late
lines. All 1,024 signatures agreed with an independent host rasterizer
using rounded sine and cosine. The village spends most of the orbit
above the 16.85 ms single-refresh budget. Its eight-pose benchmark
below samples fewer of those slower angles. Forest motion also has
variable pacing even though its average is higher.

### Random bearing order

Run these commands with the current `stream54` monitor in a directory
containing the matching scene pack. Use `load` for the SD castle or
`upload` for a landscape directory. For example, with the firmware
already booted, run

```sh
python3 "$src/client.py" "$serial" upload orbit shuffle=54 shuffle=2026 shuffle=7319 spin
```

`orbit` writes the ordered scan signatures to `orbit.csv`. Each
`shuffle=SEED` generates a reproducible permutation of the same 256
phases. A phase represents `phase × 360 / 256` degrees. The host sends
command `J`, waits for `>` and transfers the 256 bytes before timing.
The monitor accepts binary 0x03 as data during the transfer. A partial
transfer requires finishing the remaining bytes or rebooting the monitor.

Both paths read the next bearing from SDRAM and launch a fresh geometry
pass during the current raster. Each timed run includes the transition
back to its starting view. After the run the client checks every scan
against the ordered signature for that bearing, then writes
`shuffle-SEED.csv` with frame index, phase, degrees, RGB signature and
refresh count. Run `orbit` again after changing scenes. The final
`spin` in the example restores continuous ordered motion.

#### Tang Nano 20K, 21 December 2026

The table gives presented FPS at 1024×600 with 54 MHz CPU, GPU and
SDRAM. The ordered control uses the same 55,784-byte firmware as the
three shuffles. The combined rate divides 768 frames by their total
elapsed time.

| Scene | Ordered | Seed 54 | Seed 2026 | Seed 7319 | Combined shuffled | Change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Castle | 29.68 | 29.68 | 29.68 | 29.68 | 29.68 | 0.00% |
| Forest | 39.07 | 39.27 | 39.27 | 39.17 | 39.23 | +0.43% |
| Village | 31.53 | 31.53 | 31.53 | 31.53 | 31.53 | 0.00% |
| Mountain | 33.40 | 33.25 | 33.33 | 33.18 | 33.25 | -0.44% |

Across 3,072 randomized frames, every digital scan signature matched
the corresponding ordered bearing and no late lines were reported.
The three schedules average 89.77° per jump including the wrap back
to the first view. Frame pacing still depends on which views need
two refreshes. The timed interval excludes the list upload and the
serial report. It measures fresh rendering with a buffered sequence
of camera commands.

## Forest, village and mountain

The [landscape generator](../landscapes.py) builds eight textured STL
meshes per scene using the same pack format as the castle. The forest
has a creek, footbridge and campsite. Six cottages surround a fountain
and windmill in the village. A waterfall runs from the mountain peaks
into a lake beside a cabin.

Use the same FPGA image with the 55,784-byte monitor. After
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
  with graphics DMA. Local RAM reserves 3 KiB for bin addresses, orbit intervals, scratch, the CRC table
  and the tile records, 9 KiB for code and 4 KiB for the stack.

## Data flow

The FP-RISC HDL [board](../stream54.fpr) connects the CPU, fabric, raster
lanes and [SDRAM controller](../../../rv32imac/sdram.fpr) to the
[SystemVerilog front end](../triangle_stream.v). A single MMIO launch
replaces the per-triangle dot-product transactions. The CPU supplies signed
Q8 rotation coefficients and the facet count. Hardware streams three packed
words per face, projects the vertices and builds three edge planes. A face
marked one-sided stops after the area sign when it faces away. It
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
| 0x8004f000–0x8004f3ff | 256 packed Q8 rotation pairs |
| 0x8004f400–0x8004f7ff | 256 completed scan signatures |
| 0x8004f800–0x8004f8ff | 256 camera phases in presentation order |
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
