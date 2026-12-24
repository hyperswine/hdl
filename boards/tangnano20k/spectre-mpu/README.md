# spectre-mpu (Main Processing Unit)

The Tang Nano 20K runs the improved multicycle RV32IMAC CPU, the scene
vector extension, tile rasterizer, geometry engine and SDRAM on one clock.
The QOS screen-space build defaults to 72 MHz. The world-space scene
monitor, simulation and separate SD ROM build stay at 54 MHz.
HDMI uses 1024×600 indexed scanout. [system.fpr](system.fpr) wires the
CPU, [devices](platform.fpr), [rasterizer](gpu/pipeline.fpr) and
[geometry engine](gpu/triangle_stream.v) together.

## Build and test

Run from the repository root with fpr 0.24.0, the pinned firmware
compiler (see [fprisc.lock](../../../fprisc.lock)), the RISC-V GNU toolchain,
Python 3, a C compiler, Icarus Verilog and Yosys on PATH. Verilator runs
the two full-frame comparisons. The FPGA build also uses nextpnr-himbaechel
and gowin_pack from OSS CAD Suite.

```sh
board=boards/tangnano20k/spectre-mpu
sh "$board/build.sh" sim
sh "$board/build.sh" app
sh "$board/build.sh" build
sh "$board/build.sh" quiet
```

Outputs go to `build/spectre-mpu/`. Pair its `scene.fs` with its own
`scene.bin`. The monitor and decoder share [gpu_map.fpr](firmware/gpu_map.fpr).
The ROM boots uploaded programs. The monitor reads scene assets from
microSD or UART. For the QOS desktop, use the [QOS profile](#qos-native) below.

## Render the castle over UART

With a Tang Nano 20K connected on macOS, set `serial` to the numeric FTDI
identifier. Read the [USB bridge notes](../USB-UART.md) before loading.
The client below loads volatile SRAM, uploads the scene, renders one
view, verifies the pixels and leaves the board quiet. It does not write the card.

```sh
tools="$PWD/tools/spectre-mpu"
cd build/spectre-mpu
python3 "$tools/castle.py"
python3 "$tools/client.py" --sram "$serial" boot upload pipe=0 dump
```

Use `load` for an existing SD pack at sector 163840, `pipe=0` through
`pipe=7` for individual views, `dynamic` for 64 frames or `orbit` for a
full camera revolution. Run `orbit` before `shuffle=42` for signature
comparison. The client also supports `spin`, `stop` and `--keep-display`.

## Machine interface

Compile machine code for `rv32imac_zicsr_zifencei`, ABI `ilp32`. The CPU
keeps the registered memory, operand and multiply paths. It also accepts
the [scene OP-V subset](gpu/shader.fpr). Interrupt handlers must leave
that private vector state alone. There is no general RVV context switching.

The [machine CSR file](../../../components/rv32imac/machine.fpr) supports
M mode, direct `mtvec`, `mret`, writable cycle and retirement counters and
the Spectre-32 trap registers. Exceptions save the faulting PC. Interrupts
save the next PC at retirement. Trap entry clears the LR reservation.
`WFI` waits for a locally enabled pending interrupt. Global MIE controls
whether wake-up also takes a trap. Interrupt priority is external, software,
then timer. Stores update the cache, so `fence.i` needs no flush.

| Base | Region |
| --- | --- |
| `0x00000000` | 4 KiB boot ROM |
| `0x00100000` | Finisher and boot cause |
| `0x02000000` | CLINT, with MSIP at +0, mtimecmp at +0x4000 and mtime at +0xbff8 |
| `0x0c000000` | PLIC, one machine context, UART source 10 |
| `0x10000000` | UART, 625 clocks per bit at 72 MHz or 469 at 54 MHz |
| `0x10001000` | SD SPI |
| `0x10004000` | Tile rasterizer and vector results |
| `0x10005000` | Scanout and tile transfers |
| `0x10006000` | Triangle setup and binning |
| `0x20000000` | 16 KiB fast RAM |
| `0x80000000` | 8 MiB SDRAM |

[soc.fpr](soc.fpr) describes each window by its firmware name, responder,
byte address and log2 size. A responder can own several windows. First
appearance sets the decoder mux order. The header lists devices in address
order. Keep the literal bases in [gpu_map.fpr](firmware/gpu_map.fpr) for
the bare-metal scene. Check alignment and overlap before generating either
output. Peripheral register offsets remain local to their implementations.

[buses.fpr](buses.fpr) connects CPU requests, cache replies, fills,
buffered memory transactions and peripheral selects. A link specifies
the system net, width, driver port and receiving port. For example,
the cache drives `mem_req` and SDRAM receives it as `ram_req`.
The fabric's unused RAM reply inputs stay tied low. The cache owns that
return path. Scanline and tile fields use the memory controller's direction.

The 64-bit timer advances once per system clock. Use the [Spectre-32
register offsets](../spectre32/spectre32.h) for CLINT, PLIC, serial and SPI.
GPIO and I2S pages are unmapped and their interrupt lines inactive. The GPU
uses polling. Instruction fetches from devices fault without side effects.
A finisher command or UART break restarts the CPU, fabric, shader, UART,
SPI and PLIC. The timer, graphics engines and SDRAM controller keep running.

[cache.fpr](cache.fpr) puts 8 KiB between the processor and SDRAM, shared by
instructions and data, in 256 direct-mapped lines of eight words. A miss
reads the line in one burst with the wanted word first. Stores go through to
SDRAM from a one-entry buffer that drains before any device access. The GPU
pages and commands in the top 2 MiB are not cached, except 0x806b0000 through
0x806fffff, where nothing is scanned or drawn. Do not let a GPU engine write
SDRAM outside the uncached range that the processor will read back.

Use aligned fast RAM or the first 512 KiB of SDRAM for atomic words.
The rest of SDRAM contains GPU-written command and framebuffer banks.
The fabric rejects atomic bus requests outside the supported ranges before
any peripheral side effects. Keep CPU synchronization words separate from
the scene payload, monitor and vertex data in the low SDRAM region.

## Verification

From the HDL root, run `fpr run tests/interfaces.fpr` and
`fpr run tests/soc.fpr` to check bus contracts and the published address
map. The board simulation also checks module port widths, conflicting
output drivers and peripheral wiring before Yosys can resize connections.

[probe.S](../../../tests/spectre-mpu/probe.S) runs in place of the ROM in [mpu_tb.v](../../../tests/spectre-mpu/mpu_tb.v).
It exercises compressed and crossing fetches, LR/SC, all nine word AMOs,
CSR readback, precise faults, timer sleep, software interrupts, UART PLIC
threshold and claim/complete, then reads the relocated GPU devices.
The probe models one SDRAM word and bypasses the HDMI PHY. [cache_tb.v](../../../tests/spectre-mpu/cache_tb.v) sends random requests and
restarts through the fabric, cache and controller while the display and GPU
readers compete, and compares every answer and the final memory. The regular
scene tests separately check the real loader, DMA arbitration, geometry,
and both full framebuffers against the reference renderer.

### QOS desktop clock trial, 2026-12-24

At 72 MHz, seed 3 routed at an estimated 90.04 MHz with 10,999 LUT4s,
44 BSRAMs and 13 MULT18X18s. The system PLL uses IDIV_SEL 8, FBDIV_SEL 23
and ODIV_SEL 8. ODIV_SEL 12 produced no boot banner on this board.
The SDRAM clock retains the 225-degree phase. The HDMI pixel clock
remains 48.6 MHz.

On the Tang Nano 20K two runs of all nine QOS slot 2 desktop scripts
passed, with zero scan misses across 148 presentations including repeated
End/Home inputs. Each run also passed two full 8 MiB SDRAM patterns.
At 81 MHz two routes passed internal timing but failed on the board.
Reclocking the 72 MHz placement to 81 MHz passed the memory checks and loaded
the kernel, then stalled before the desktop. A clean build of the 72 MHz
default reproduced the tested bitstream byte for byte.

### QOS profile with the cache, 2026-12-22

11,162/20,736 LUT4s, 44/46 BSRAMs and 13/48 MULT18X18s, with an 87.34 MHz
estimate for the 54 MHz system clock. On the board the QOS desktop ran the
same software 2.4 times as fast as without the cache, with no scan misses.

### Tang Nano 20K routing check, 2026-12-21

Before the cache.

The seed 3 build passed the 54 MHz constraint and packed for GW2A-18C.
It used 14,178/20,736 LUT4s, 7,197/15,552 flip-flops, 38/46 BSRAMs,
45/48 MULT18X18s and both PLLs. The final nextpnr estimates were
99.41 MHz on the system clock and 150.83 MHz on the pixel clock.
These are internal timing estimates. The system remains configured for
54 MHz and the pixel clock for 48.6 MHz. Physical operation is unverified.

The integrated probe returned from seven exceptions and three interrupts.
The MPU and legacy stream54 simulation runs both passed the ROM upload,
SDRAM arbitration, eight geometry views and two 614,400-pixel comparisons.
The MPU scene monitor occupied 60,668 of 61,440 upload bytes.


## HDMI output control

Read bit 5 of `MPU_SCANOUT` (0x10005000) before accessing the switch.
Older images return zero there and fault on the new register.

| Offset | Read | Write |
| --- | --- | --- |
| +0x10 | Bit 0 requested, bit 1 applied | Bit 0 enables HDMI, 1 at reset |

The switch is accessible during a tile copy. The pixel domain samples
the request in vertical blanking. A falling edge stops or starts the
forwarded clock and controls serializer reset. All four differential
pairs are steady while off. The internal pixel clock, scan counter,
SDRAM reads and page flips continue. Wait for both low bits to match
the request before reporting success. Allow at least a frame and use
a bounded wait. The applied bit reports the transmitter setting only.

[hdmi_tb.v](../../../tests/spectre-mpu/hdmi_tb.v) checks the crossings,
page flips, output gating and tile ownership with primitive models.
QOS Native exposes the switch as `qhost hdmi PORT on|off|status`.

## HDMI references

The [Sipeed example](https://github.com/sipeed/TangNano-20K-example/tree/main/hdmi)
documents the board pins. [Apicula DVI](https://github.com/YosysHQ/apicula/tree/master/examples/DVI)
and [TangNanoGPU](https://github.com/pschatzmann/TangNanoGPU) illustrate the
serializer wiring. The [1024×600 modeline](https://forums.raspberrypi.com/viewtopic.php?t=372834)
supplies the porch and sync positions.

### QOS Native

The QOS board build generates mpu.h from [the SoC map](soc.fpr) via [registers.fpr](firmware/registers.fpr).
For the 72 MHz desktop use `sh boards/tangnano20k/spectre-mpu/build.sh qos`.
Build the matching loader and kernel with QOS's `tools/build-spectre-mpu.sol`.
For the fallback export `SPECTRE_MHZ=54` before **both** builds, and use
a new QOS output directory. The clock changes the UART dividers, timer
scale and SD interface. The QOS image path is the same at both speeds.

For the separate SD boot design, build the QOS ROM and kernel at
`SPECTRE_MHZ=54` for its fixed 54 MHz world-space fabric.
From the HDL root, with OUT naming the QOS board build directory, run

```sh
SPECTRE_SD_ROM="$OUT/rom.bin" sh boards/tangnano20k/spectre-mpu/build.sh sd
```

This produces build/spectre-mpu/sd/scene.fs without programming the board.
The SD build needs the separately provisioned QOS development card.

For a bench test with the **UART ROM** on macOS, set SERIAL to the FTDI
serial number. The following commands each replace the running FPGA image
in volatile SRAM. The probe leaves the SD card untouched. The second
command starts System, which uses the configured QLog volume.

```sh
python3 tools/spectre-mpu/qualify.py "$SERIAL" "$OUT/probe.bin" --sram build/spectre-mpu/qos/scene.fs
python3 tools/spectre-mpu/ram.py "$SERIAL" "$OUT/ram.bin" "$OUT/system/fs.bin" --sram build/spectre-mpu/qos/scene.fs
```

Attach QOS qhost after the memory report to use the QLink launcher.

### QOS screen-space profile

Run `sh boards/tangnano20k/spectre-mpu/build.sh qos` in HDL to produce
`build/spectre-mpu/qos/scene.fs` with the UART ROM. Pair it with a
matching QOS desktop kernel or the game kernel and its volatile G volume. The normal build still
implements the world-space camera. Only one front end is synthesized.
The rasterizer, texture atlas, HDMI scanout and SDRAM arbiter are shared.

QGS1 accepts ordered, preprojected faces and rectangles. It tests each
group against the requested tile, clips individual primitives, aligns
the four-lane start, computes edge equations with six DSP multipliers
and emits the rasterizer's 20-word commands in 128-byte slots. Depth is
the emission sequence from 1 through 255. A further hit aborts the tile.

Offsets below are bytes relative to MPU_GEOMETRY. Writes are aligned
full words while idle. Invalid launch ranges set overflow without DMA.

| Offset | Read | Write |
|---|---|---|
| 0 | busy bit 0, overflow bit 1, draws in bits 9..2 | launch with group count in high half, tile in low half |
| 4 | source | 16-byte aligned, 0x80796000 through 0x8079a000 |
| 8 | destination | 0x807a0000 or 0x807a8000 |
| 12, 16, 20 | busy cycles, unacknowledged read/write cycles, busy cycles overlapping raster scan | reserved |
| 28 | 0x51475331 | reserved |
| 2048..4092 | reserved | 512 on-chip group headers |

A header packs triangle flag [31], first record [30:20], length [19:14],
last and first tile row [13:10,9:6], last and first column [5:3,2:0].
The source holds up to 1,536 records of four words each. Each of the
first three words has signed x in the low half and signed y in the high
half. A rectangle uses two inclusive corners. Word four packs scale
bit 15 (half-rate sampling), V [14:10], U [9:5] and raster flags [4:0].
The driver provides already culled front faces and validated coordinates.

MPU_RASTER offsets 32 and 36 count busy cycles and cycles requesting
the next descriptor without a valid beat. Counters are unsigned modulo
2^32. Wait counts include normal transfer latency. They can overlap
useful work. MPU_SCANOUT offset 12 counts copy cycles overlapping scan.
