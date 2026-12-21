# spectre-mpu (Main Processing Unit)

The Tang Nano 20K runs the improved multicycle RV32IMAC CPU, the scene
vector extension, tile rasterizer, geometry engine and SDRAM at 54 MHz.
HDMI uses the existing 1024×600 indexed scanout. This is a separate board
profile so the smaller `stream54` remains available.

## Build and test

Use the [scene toolchain](../gpu/scene/builtin/README.md) and run from the
repository root. The simulator uses Icarus Verilog and the RISC-V GNU
toolchain. Install Verilator for the two full-frame comparisons.

```sh
sh boards/tangnano20k/gpu/scene/build.sh sim spectre-mpu
sh boards/tangnano20k/gpu/scene/build.sh app spectre-mpu
sh boards/tangnano20k/gpu/scene/build.sh build spectre-mpu
```

Outputs go to `build/gpu-scene-spectre-mpu/`. Pair its `scene.fs` with its
own `scene.bin`. The Builtin monitor uses [gpu_map.fpr](gpu_map.fpr)
for the relocated graphics pages. The scene UART loader, client protocol
and pack format are unchanged. The ROM boots uploaded programs, and the
monitor reads scene assets from microSD or UART. QOS boot and a shared
QOS/GPU memory layout remain separate work.

## Machine interface

Compile machine code for `rv32imac_zicsr_zifencei`, ABI `ilp32`. The CPU
keeps the registered memory, operand and multiply paths. It also accepts
the [scene OP-V subset](../gpu/shader.fpr). Interrupt handlers must leave
that private vector state alone. There is no general RVV context switching.

The [machine CSR file](../../../components/rv32imac/machine.fpr) supports
M mode, direct `mtvec`, `mret`, writable cycle and retirement counters and
the Spectre-32 trap registers. Exceptions save the faulting PC. Interrupts
save the next PC at retirement. Trap entry clears the LR reservation.
`WFI` waits for a locally enabled pending interrupt. Global MIE controls
whether wake-up also takes a trap. Interrupt priority is external, software,
then timer. There is no instruction cache, so `fence.i` needs no flush.

| Base | Region |
| --- | --- |
| `0x00000000` | 4 KiB boot ROM |
| `0x00100000` | Finisher and boot cause |
| `0x02000000` | CLINT, with MSIP at +0, mtimecmp at +0x4000 and mtime at +0xbff8 |
| `0x0c000000` | PLIC, one machine context, UART source 10 |
| `0x10000000` | UART, 469 clocks per bit on reset |
| `0x10001000` | SD SPI |
| `0x10004000` | Tile rasterizer and vector results |
| `0x10005000` | Scanout and tile transfers |
| `0x10006000` | Triangle setup and binning |
| `0x20000000` | 16 KiB fast RAM |
| `0x80000000` | 8 MiB SDRAM |

The 64-bit timer advances once per system clock. Use the [Spectre-32
register offsets](../spectre32/spectre32.h) for CLINT, PLIC, serial and SPI.
GPIO and I2S pages are unmapped and their interrupt lines inactive. The GPU
uses polling. Instruction fetches from devices fault without side effects.
A finisher command or UART break restarts the CPU, fabric, shader, UART,
SPI and PLIC. The timer, graphics engines and SDRAM controller keep running.

Use aligned fast RAM or the first 512 KiB of SDRAM for atomic words.
The rest of SDRAM contains GPU-written command and framebuffer banks.
The fabric rejects atomic bus requests outside the supported ranges before
any peripheral side effects. Keep CPU synchronization words separate from
the scene payload, monitor and vertex data in the low SDRAM region.

## Verification

[probe.S](probe.S) runs in place of the ROM in [mpu_tb.v](mpu_tb.v).
It exercises compressed and crossing fetches, LR/SC, all nine word AMOs,
CSR readback, precise faults, timer sleep, software interrupts, UART PLIC
threshold and claim/complete, then reads the relocated GPU devices.
The probe models one SDRAM word and bypasses the HDMI PHY. The regular
scene tests separately check the real loader, DMA arbitration, geometry,
and both full framebuffers against the reference renderer.

### Tang Nano 20K routing check, 2026-12-21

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
