# Tang Nano 20K textured triangle

This experiment pairs the existing RV32IMAC CPU with a small OP-V execution
unit and a tile rasterizer. All three are built in FP-RISC HDL.
The [pipelined profile](scene/README.md#pipelined-1024600) overlaps tile writes with rendering and supports static visibility lists.
The [native 1024×600 profile](scene/README.md#native-1024600) renders 40 tiles into double-buffered SDRAM with parallel DSP setup.
The optional [HDMI output](scene/README.md#hdmi-output) uses Verilog for scanout
and the board video interface.
The CPU executes the GNU assembler
output of [demo.S](demo.S) from a synchronous ROM.

For a single 256×256 scene with several objects, see the [textured box benchmark](boxes/README.md). It measures repeated draws with an FPGA cycle counter.

For [on-demand 3D rendering from microSD](scene/README.md), the scene profile reads binary STL meshes and textures into SDRAM, then projects and depth-tests them on the board.

## Try it

Use the repository's pinned FP-RISC toolchain, GNU RISC-V binutils and GCC
with Zve32x assembler support, Python 3, and the OSS CAD Suite on PATH.
Set CROSS to change the compiler prefix (default riscv64-unknown-elf-).
From the root run

```sh
export PATH="$HOME/Documents/Libs/oss-cad-suite/bin:$PATH"
d=boards/tangnano20k/gpu
sh "$d/build.sh" sim
python3 "$d/view.py" build/gpu/frames.bin
sh "$d/build.sh" build
```

The first command group checks the vector decoder, runs the CPU and GPU,
decodes the 8N1 stream with a shortened baud divider, and checks both
frames. The viewer creates frames.png with a host palette. The build checks
for 13 physical MULT18X18 cells (4 scalar CPU, 3 vertex, 6 edge), places and
routes at 27 MHz, and packs build/gpu/gpu.fs. Nothing is uploaded by build.sh.

For a verified Tang Nano 20K, load volatile SRAM and use the second FTDI
port for the 115200 baud capture. This replaces the running logic until
power cycling. LEDs stay off. No external monitor or SDRAM is required.

```sh
openFPGALoader -b tangnano20k --detect
openFPGALoader -b tangnano20k -m build/gpu/gpu.fs
python3 "$d/capture.py" /dev/cu.usbserial-20250303171 build/gpu/board.bin
python3 "$d/view.py" build/gpu/board.bin
cmp build/gpu/frames.bin build/gpu/board.bin
```

Adjust the serial port for the board. Each frame is FF followed by 4096
row-major palette bytes (0 through 6). Transmission dominates the demo.
At 234 clocks per bit and 11 bits per byte the link takes about 391 ms per
frame. The 4 KiB buffer is shared between rasterization and transmission.

## Execution contract

* The optional CPU interface exports the instruction, rs1 value and retire
  pulse. The shader accepts only specific OP-V encodings. Scalar writeback
  stays disabled for them. The vector file updates on retirement, once
  per accepted instruction. Other unsupported opcodes trap as usual.
* Only `vsetivli zero,3,e16,m1,ta,ma` configures this unit. Unmasked
  `vslide1down.vx` shifts v1 or v2 in place. `vmv.v.x` splats into v3 or v4.
  `vmacc.vx` accumulates v1 or v2 times a scalar into v3 or v4 modulo 65536.
  Three lanes run in parallel. There is no general vector register file,
  vector memory access, mask handling, FP32 or claim of RVV conformance.
* The firmware initializes (0,0), (16,0), (0,16). Four vector MACs compute
  the X/Y affine transform across all vertices. The second pose uses negative
  coefficients and a new offset for a 180-degree turn. A load at 0x10000000
  reads busy. A store snapshots the low six bits of each coordinate.
  Submitting while busy faults. The CPU computes the next transform while
  the rasterizer works and polls before submitting it.
* The GPU clears 64×64 pixels, probes each 8×8 tile with three edge maxima
  and tests one sample per clock in surviving tiles. Samples lie at integer
  coordinates, all edges inclusive. A negative maximum for any edge skips
  the tile. Each shaded sample uses two edge weights as affine UVs for a
  synchronous 8×8 nearest-neighbor ROM. Address and write-enable are delayed
  to match ROM latency.
* Inputs must fit 0..63 with positive winding and twice-area 2048. That
  constraint makes texture normalization a shift. Coordinates wrap outside
  the viewport. No clipping, perspective correction, depth test, shared-edge
  rule, multiple triangles per clear or arbitrary-area normalization yet.

## What the test measures

For each demo pose the simulator probes 64 tiles and tests 1,920 pixels in
30 tiles. It writes 1,057 foreground pixels. From submit to first UART start
bit it takes 6,083 clocks including clear (about 225 µs at 27 MHz). This
is a cycle count for this scene, not a measured speedup over a CPU renderer.
[check.py](check.py) inverts the affine transform in object space and checks
all 8,192 samples including background and texture boundaries.

## Dual profile

Run the optional profile alongside the original, in a separate build directory.

```sh
d=boards/tangnano20k/gpu
sh "$d/build.sh" sim dual
sh "$d/build.sh" build dual
python3 "$d/view.py" build/gpu-dual/frames.bin
```

For the same SRAM and UART steps use `build/gpu-dual/` in place of
`build/gpu/`. The clock comes from the 27 MHz oscillator with a 2× PLL.
The serial divider changes from 234 to 469, keeping the host at 115200.
The default commands without the dual option retain the 27 MHz design.

### Data path

[dual.S](dual.S) sets VL=6, SEW=16, LMUL=1 and runs on the same scalar
RV32IMAC core. [wide.fpr](wide.fpr) implements this specific vsetivli and
two unmasked operations. A vector register has two banks of three elements.
Lanes 0–2 feed engine 0 and lanes 3–5 feed engine 1. Each engine has its own
tile walker, edge arithmetic, texture address, nearest-neighbor texture ROM
and 4 KiB framebuffer. The two poses are rendered into separate buffers.
This increases batch throughput without partitioning one triangle across
engines.

* One `vle16.v` reads all six elements of a dedicated read-only vertex row
  into v1–v4. Only the three base addresses below are accepted. These are
  parallel constant ROM reads, with no vector access to SDRAM or scalar
  memory. The 16-byte stride leaves four padding bytes per row.
* One `vmacc.vx` performs six parallel INT16 products, with v1 or v2 as
  source and v3 or v4 as accumulator. The products or load data are captured
  during execute. Architectural writes occur only at retirement. The CPU
  still issues one instruction at a time.
* Each engine registers the edge operands and products before subtraction.
  The tile maximum test waits two additional clocks. During shading the
  address and valid signal follow the same pipeline, sustaining one sample
  per engine per clock. Both pipelines drain before serial readout.
* One MMIO store launches the pair. The shared UART waits for both engines,
  sends bank 0 then bank 1 and releases both after latching the last byte.
  A new pair can start while the last stop bit is still in flight.

| Address | Elements 0–2 | Elements 3–5 | Use |
| --- | --- | --- | --- |
| 0x20000000 | 0, 16, 0 | 0, −16, 0 | X |
| 0x20000010 | 0, 0, 16 | 0, 0, −16 | Y |
| 0x20000020 | 8, 8, 8 | 55, 55, 55 | Translation |

### Comparison

The integration bench observes both engines shading concurrently on 1,785
clocks, with 1,920 samples per engine. Four MAC instructions transform the
pair instead of eight. The first draw also uses four 96-bit loads. Subsequent
draws reuse v1/v2 and reload only the two translations.

| Same two 64×64 images | Single | Dual |
| --- | ---: | ---: |
| PLL output | 27 MHz | 54 MHz |
| Routed timing estimate | 55.87 MHz | 66.60 MHz |
| LUT4 / DFF | 10,786 / 1,647 | 10,646 / 2,105 |
| Scalar / vertex / edge DSPs | 4 / 3 / 6 | 4 / 6 / 12 |
| Tile walkers and texture samplers | 1 | 2 |
| Framebuffer block RAMs | 2 | 4 |
| Submit to first byte, summed over required submissions | 12,166 cycles | 6,214 cycles |
| Render time at configured clock | 450.6 µs | 115.1 µs |

These are RTL simulation timings including clears and pipeline drain.
The comparison excludes firmware preparation and serialization. The
unchanged UART still takes approximately 0.78 seconds to transmit two
frames. Both profiles use the same software reference and output format.

The dual build uses 22 of 48 MULT18X18s and 4 of 46 block RAMs. The timing
estimates come from the final routed designs. The 3.92× improvement is
for rendering this pair, calculated from the RTL cycles at the configured
clocks. Neither the clock limit nor render time was measured on a scope.

### Hardware check

On a Tang Nano 20K loaded via volatile SRAM at 54 MHz, the USB UART
initially stalled. After restarting the BL616 bridge, the capture had a
short startup frame followed by 13 consecutive complete frames matching
the simulation byte for byte. The first complete pair also passed the
independent pixel check. The capture script skips partial startup frames
by checking marker spacing before selecting pose A. If no pair arrives,
check USB forwarding separately from JTAG programming.

## High-utilization profiles

The two larger profiles use the same pinout, 54 MHz PLL and 115200 baud
UART as the dual design. Run from the repository root with the toolchain
above. Choose `quad` for four independent views or `max` to add an indexed
view computed with logic multipliers.

```sh
d=boards/tangnano20k/gpu
sh "$d/build.sh" sim max
sh "$d/build.sh" build max
```

Only load a successful, timing-clean build. After checking the board ID,
replace the example serial and UART names with the detected ones.

```sh
openFPGALoader -b tangnano20k --ftdi-serial 2025030317 -m build/gpu-max/gpu.fs
python3 "$d/quad_check.py" build/gpu-max/raw.bin --extra --port /dev/cu.usbserial-20250303171
cmp build/gpu-max/frames.bin build/gpu-max/raw.batch.bin
```

For `quad`, use `build/gpu-quad` and omit `--extra`. The checker saves a
preview next to its input, checks the complete batch against the inverse
transform and can reprocess an existing capture with `--stream`. The first
1,024 bytes of engine 0 identify a batch. An FF byte alone is ambiguous
because it can appear inside a texture or color value.

### Execution and storage

* [quad.S](quad.S) uses VL=12 and SEW=16. A single vector load reads 192
  bits at 0x20000000, 0x20000020 or 0x20000040. These are constant X, Y
  and translation rows for four triplets. Each of the four MACs runs 12
  INT16 lanes. Issue remains scalar. As in the dual profile these specific
  instructions operate on a dedicated ROM and four vector registers.
* [quad.fpr](quad.fpr) instantiates four independent 8×8 tile walkers.
  Engines 0 and 1 use the dual poses. Engines 2 and 3 shift the poses and
  cycle their vertex order, changing the texture mapping. Each walker uses
  six DSPs for edge tests and two more for color. Adding 12 vertex and
  four CPU multipliers gives 48. A batch completes at the last walker.
* Each engine samples its own 64×32, 8-bit texture. Let U and V be the
  two unnormalized edge weights in 0..2048. Texture X and Y are U divided
  by 32 and V divided by 64, truncated and clamped at the endpoint. The
  two 4-bit texture coefficients modulate U and V. The 40-bit output
  preserves the texel and both products so that readback checks the low
  bits too. The preview maps them to RGB on the host.
* Each engine stores five 4096-byte planes in ten block RAMs and its
  texture in one. UART sends the texel, U product low/high and V product
  low/high, with one FF prefix per plane. The quad batch occupies 81,940
  bytes on the wire, including 20 prefixes.
* [max.fpr](max.fpr) adds a fifth walker with six fabric multipliers.
  It rotates the first transformed triangle via (63-y, x) and samples the
  original 8×8 texture. Its 4096-byte indexed target uses the last two
  block RAMs. A fifth independent vertex transform is unnecessary for
  this view. The extra plane takes the batch to 86,037 bytes.

The four main engines write up to 20 bytes per shading clock in parallel.
The extra view can add one byte. These are separate images in independent
banks. There is no shared-target depth, blending or triangle scheduling.
The firmware waits for all readback before reusing those banks. At 469
clocks per bit and 11 bit periods per byte, the UART takes about 7.83 s
for quad or 8.22 s for max. The demo primarily tests arithmetic, storage
and output correctness. Streaming frame rate is limited by this link.

### Measured results on the Tang Nano 20K

| Quantity | Dual | Quad | Max |
| --- | ---: | ---: | ---: |
| 18×18 multipliers (48 available) | 22 | 48 | 48 |
| Block RAMs (46 available) | 4 | 44 | 46 |
| LUT4s (20,736 reported) | 10,646 | 13,329 | 14,603 |
| Flip-flops | 2,105 | 3,103 | 3,379 |
| Routed timing estimate | 66.60 MHz | 59.49 MHz | 59.48 MHz |
| Configured clock | 54 MHz | 54 MHz | 54 MHz |
| Submit to first UART start bit | 6,214 clocks | 6,214 clocks | 6,214 clocks |
| Clocks with every walker shading | 1,785 | 1,478 | 1,466 |

Timing and utilization come from the final nextpnr reports. The max build
uses 70.4% of the reported LUT4s. Carry chains, placement and routing also
consume fabric, so the unused LUT count does not predict how many more
engines would fit. The longest reported max path starts in CPU instruction
decode. The timing estimate is not a tested operating frequency.

The cycle counts come from the RTL bench. They include buffer clears and
pipeline drain, excluding firmware setup and UART transfer. The first
two walkers each test 1,920 samples, the next two each test 1,856.
At 54 MHz this scene takes 115.1 µs per batch. The max batch yields four
40-bit views and one 8-bit view in the same render interval that dual uses
for two 8-bit views. This compares batch throughput across different output
formats, not latency for a single triangle.

### Reproducing the board check

Both profiles ran from volatile SRAM on a Tang Nano 20K with LEDs disabled.
The quad capture matched all 81,920 payload bytes after startup. The macOS
serial port intermittently stopped forwarding during capture. For max,
after a debugger bridge restart, a direct USB read produced 180,312
consecutive bytes matching the repeating reference, including all 21 planes.
All 86,016 payload bytes of the aligned batch also matched the simulation.

For this Sipeed FTDI 2232 debugger, [usb_capture.c](usb_capture.c) is a
read-only alternative when the debugger is already forwarding at 115200.
Close any serial monitor first. The utility claims interface 1 by serial
number and strips the two FTDI status bytes from each USB packet. It never
programs the FPGA, resets the debugger or detaches a driver. If the port
is busy or the bridge has stopped forwarding, the read can fail. With
libusb and pkg-config installed, use the serial from `openFPGALoader --scan-usb`.

```sh
cc "$d/usb_capture.c" $(pkg-config --cflags --libs libusb-1.0) -o build/usb_capture
build/usb_capture 2025030317 > build/gpu-max/usb.bin
python3 "$d/quad_check.py" build/gpu-max/usb.bin --stream --extra
cmp build/gpu-max/usb.batch.bin build/gpu-max/frames.bin
```
