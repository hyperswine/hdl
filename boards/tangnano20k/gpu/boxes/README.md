# Textured box benchmark on the Tang Nano 20K

This demo renders one 256×256 indexed image of seven boxes on a platform.
The FPGA runs both the RV32IMAC program and the pixel pipeline. The host
builds the texture atlas, verifies the received indices and applies the
display palette. It supplies no pre-rendered framebuffer.

## Reproduce

Use the same [toolchain and board](../README.md) as the triangle demo.
Run these commands from the repository root.

```sh
d=boards/tangnano20k/gpu/boxes
sh "$d/build.sh" sim
sh "$d/build.sh" bench
sh "$d/build.sh" build
```

The simulation boots the same binary as the board, renders twice and
decodes the whole UART packet with a shortened baud divider. The test
checks the cycle counter against elapsed simulation clocks. The Python
reference reconstructs projected vertices from the 3D layout and checks
each of the 65,536 indices, including the background.

The bench mode checks all 64 frames with the board clock divider and
stops before serial transfer. Its cycle assertions are specific to the
supplied layout and firmware.

The build targets 54 MHz and checks for 28 physical multipliers. Only
after a successful timing check, identify the board and load volatile
SRAM. Replace the serial below with your debugger's serial. The capture
utility requires libusb and a Sipeed dual-interface FTDI debugger already
forwarding at 115200 baud. See the [USB notes](../README.md#reproducing-the-board-check)
if forwarding stops.

```sh
out=build/gpu-boxes
openFPGALoader --scan-usb
openFPGALoader -b tangnano20k --ftdi-serial 2025030317 --detect
openFPGALoader -b tangnano20k --ftdi-serial 2025030317 -m "$out/gpu.fs"
cc "$d/../usb_capture.c" $(pkg-config --cflags --libs libusb-1.0) -o "$out/capture"
"$out/capture" 2025030317 > "$out/board.bin"
python3 "$d/check.py" "$out/board.bin" --board
cmp "$out/board.pixels" "$out/sim.pixels"
```

The preview is `build/gpu-boxes/board.png`, enlarged 3× with nearest-neighbor
sampling. The raw palette indices are in `board.pixels`.

## Pipeline

[layout.inc](layout.inc) stores the world-space X, Z, elevation, width,
depth, height and material of each object in draw order. A zero-height
object draws a ground shadow. [scene.S](scene.S) projects each box with
screen coordinates (128 + 2X − 2Z, 108 + X + Z − 2Y). The camera is fixed.
The CPU submits three visible faces per solid and one per shadow. Each
face is a parallelogram, so one affine mapping covers it without an
internal diagonal. The scene uses painter's order, no depth buffer.
Changing the camera or introducing intersections would require different
visibility handling.

The CPU polls the busy flag at 0x10000000 before replacing any face
registers. It computes the next face while the previous one draws.

| Offset | Word |
| --- | --- |
| 0 | Read busy, write 0 to clear, 1 to draw, 2 to finish |
| 4 | Origin X, Y as two unsigned bytes, X low |
| 8, 12 | U and V basis vectors, each two signed bytes |
| 16 | Inclusive bounding rectangle Xmin, Ymin, Xmax, Ymax in ascending byte order |
| 20 | Unsigned area in low half, floor(2²² / area) in high half |
| 24 | Material in bits 2–0, face lighting bank in bits 4–3 |

The four pixel lanes in [boxes.fpr](boxes.fpr) scan 2×2 blocks in each
bounding rectangle. Each lane evaluates two determinants to find affine
coordinates relative to the face origin. It rejects weights outside
[0, area], then multiplies accepted weights by the fixed-point reciprocal
to sample a 16×16 tile. Each lane has its own synchronous texture ROM and
16 KiB framebuffer bank. Address and write validity follow the arithmetic
through five stages. Four CPU multipliers plus six per pixel lane use
28 DSPs. This profile uses scalar projection and parallel fixed-function
pixels, with no OP-V instructions.

The scene must stay in the viewport. Projected bases must fit signed bytes
and areas must be positive in 65..65535. The bounds calculation assumes
the three face orientations in the firmware. The design has no clipping,
perspective division, dynamic lighting or general triangle sorting.

## Measurement

Every batch starts at the first clear command. The on-chip timer counts
through the final finish command, including subsequent clears, projection,
face setup, rasterization, pipeline drain, polling and inter-frame loop
overhead. Only the last framebuffer is sent. The CPU repeats the same
scene and waits for readback before starting the next batch.

The 16-byte little-endian header contains ASCII BOX1, a 32-bit batch
cycle count, a 32-bit final-frame count, an 8-bit frame count, an 8-bit
face count and the bytes A5 5A. It precedes 65,536 row-major indices.
At 469 clocks per bit and eleven bit slots per byte the transfer takes
6.263 seconds. The render rate measures work between transfers, excluding
time spent exporting the last image.

### Tang Nano 20K result

The hardware counter reported **2,728,232 cycles for 64 renders** at the
configured 54 MHz. That corresponds to 789.42 µs per render or 1,266.75
renders per second for this fixed scene. The final frame took 42,605
cycles. The 63 gaps between frames each took 24 cycles. Both counts
matched the 64-frame simulation. The 65,536 indices from the physical
board matched the simulated framebuffer and the independent reference.

| Work per frame | Clocks |
| --- | ---: |
| 2×2 clear blocks | 16,384 |
| 2×2 blocks in the 29 projected face bounds | 21,125 |
| Remaining work, including setup and pipeline drain | 5,096 |
| Clear command to finish command | 42,605 |

The default placement missed the clock target with a 53.53 MHz estimate.
Timing-weighted placement reached an estimated 56.81 MHz. Only the latter
was loaded. The routed implementation used 10,854 LUT4s, 2,255 flip-flops,
37 of 46 block RAMs and 28 of 48 DSP multipliers.

## Pipelined CPU and GPU

The `pipe` profile renders the same image with the same RV32IMAC core,
firmware and atlas. It overlaps instruction fetch with the current CPU
instruction and overlaps CPU face setup with GPU scans. The original
profile remains the default. Its MMIO busy bit and timing are unchanged.

```sh
d=boards/tangnano20k/gpu/boxes
sh "$d/build.sh" sim queue
sh "$d/build.sh" sim ahead
sh "$d/build.sh" sim pipe
sh "$d/build.sh" bench pipe
sh "$d/build.sh" build pipe
```

Each profile has a separate output directory. For the hardware steps
above use `out=build/gpu-boxes-pipe` and add `--wide` after `--board`
when invoking the checker. Run the simulation before comparing the files.
The 16-byte packet format stays the same.

### Pipeline behavior

1. On an idle bus clock the boot ROM reads the word after the PC. If a
   subsequent ROM read matches the registered address, the CPU can accept
   the result on its first request cycle. Other reads use the normal
   handshake. MMIO and writes cannot hit. This is one word of lookahead
   on immutable boot data. CPU execution and retirement remain in order
   with one instruction executing at a time.
2. [pipeline.fpr](pipeline.fpr) changes the status bit to **queue full**.
   Poll before writing a descriptor, as in the original firmware.
   Parameter writes update staging registers. A command commits all six
   fields and its opcode atomically to a 16-entry FIFO. The single CPU is
   the only producer. Writing when full faults. The FIFO uses distributed
   RAM with a wrap bit on each pointer. A write owns the common memory
   port. The consumer ignores stale results after writes, empties or pops.
3. The walker loads an active descriptor from the FIFO. Each sample
   carries its scale for three clocks, texture page for four and lighting
   and clear state for five. The next face can start while the previous
   face finishes its last writes. The FIFO preserves painter order. A
   finish command waits for the last write to drain. Serial readback
   prevents new GPU launches, though the CPU can queue more work.
4. Each framebuffer bank stores four adjacent bytes per word. A regular
   draw enables one byte per lane. A background clear enables all four
   per lane and advances four blocks per clock, writing 16 pixels across
   the four banks. Readback selects the addressed byte. Total framebuffer
   capacity stays at 64 KiB.

The simulation scoreboard in [monitor.vh](monitor.vh) checks the entire
120-bit descriptor at every dequeue, including wraparound, and rejects
underflow, overflow, early completion and framebuffer edits during
readback. The queue and ahead profiles are simulation controls with the
original four-pixel clear. The first enables only the queue and face
overlap. The second also enables ROM lookahead.

### What improves frame time

The short simulations use identical 488-byte firmware and 2 KiB texture
images. Timings below run from the GPU accepting clear through accepting
finish. They exclude the gap between frames.

| Simulation profile | Cycles per frame | Change from preceding row |
| --- | ---: | ---: |
| Base | 42,605 | |
| Queue and overlapping face pipelines | 37,574 | −5,031 |
| Add ROM lookahead | 37,574 | 0 |
| Add 16-pixel clears | 25,286 | −12,288 |

The first 17 command submissions occur by simulation clock 5,632 without
lookahead and 4,734 with it. This is the same workload through the first
clear and 16 draws. It includes reset and startup. The FIFO fills while
the GPU is still clearing, so the earlier submissions do not shorten
this GPU-bound frame. These measurements do not establish a general
CPU speedup. [rom_tb.v](rom_tb.v) tests the ROM hit path, cold reads,
branches, out-of-range accesses, writes, queue status and command strobes.

The wide clear reduces the number of clear clocks from 16,384 to 4,096.
The 29 face bounds still require 21,125 scan clocks. The remaining 65
clocks cover command handoffs and the final drain. The two-cycle gap
between frames brings the steady-state interval to 25,288 clocks.

### Pipelined Tang Nano 20K result

At 54 MHz the physical board reported **1,618,430 clocks for 64 renders**
and 25,286 for the last render. Both matched simulation. All 65,536
palette indices matched the software reference, RTL simulation and
the baseline board capture.

| Board profile | Clocks per batch | Mean µs per render | Renders/s |
| --- | ---: | ---: | ---: |
| Base | 2,728,232 | 789.42 | 1,266.75 |
| Pipe | 1,618,430 | 468.30 | 2,135.40 |

Throughput rose 68.6% and mean render time fell 40.7%. Both profiles
repeat the same seven-box scene. These figures exclude the 6.26-second
UART transfer of the final image. The CPU can queue commands during
readback in the pipelined profile.

The routed design reached an estimated 56.00 MHz. It used 13,692 LUT4s
and 2,636 flip-flops, up 2,838 and 381 respectively. Block RAM and
multiplier usage stayed at 37 of 46 and 28 of 48.
