# RV32IMAC on the Tang Nano 20K

This little-endian, single-hart processor executes one instruction at a time.
The HDL components implement the RV32I register and immediate operations,
jumps, branches, integer loads/stores, FENCE, ECALL and EBREAK, the eight M
operations, word atomics including LR/SC, and integer RV32C. The compressed
expander feeds the same decoder as 32-bit instructions. Fetch can assemble
an instruction spanning two words.

The core has 32 integer registers with hardwired x0, synchronous reset at PC
zero, and one outstanding memory request. The core holds each request stable until the target
acknowledges it with read data or a fault. The board gives the hart exclusive
access to SDRAM. AMOs finish both the read and the
write before retirement. LR reserves a word address, and SC attempts and
intervening stores clear the reservation. In this single-master system, all
memory operations complete in program order, including aq/rl and fences.

The execution environment stops at a synchronous exception and exposes the
faulting PC and cause. Misaligned halfword/word data accesses trap. ECALL
reports machine-environment cause 11 and EBREAK reports cause 3. There is no
privileged trap handler, interrupt controller, MMU or OS boot
environment. A future second memory master would require arbitration across
the entire AMO and invalidation of LR reservations.

## Counters

The core implements the read-only Zicntr counters. `mcycle` (0xB00) and
`mcycleh` (0xB80) count clock cycles, and `minstret` (0xB02) and
`minstreth` (0xB82) count retired instructions. The user-mode aliases
`cycle` (0xC00), `cycleh` (0xC80), `instret` (0xC02) and
`instreth` (0xC82) read the same counters. All four counters reset to zero.
`mcycle` advances on every clock, including clocks spent waiting for memory
and clocks after a trap. `minstret` advances when an instruction retires.

Only reads are supported: `CSRRS` and `CSRRC` with rs1 = x0, and
`CSRRSI` and `CSRRCI` with uimm = 0, which is the `csrr` form. A read
takes the same cycles as an ALU instruction. Every other CSR access traps as an
illegal instruction with cause 2: `CSRRS`/`CSRRC` with rs1 != x0,
`CSRRSI`/`CSRRCI` with uimm != 0, any `CSRRW`/`CSRRWI`, and any
other CSR address. There is no other CSR, and no write to a counter.

## Memory and arithmetic

| Byte address | Device |
| --- | --- |
| 0x00000000–0x00001fff | 8 KiB synchronous, read-only boot BRAM |
| 0x10000000 | Status register. The low byte is repeated on USB UART at 115200 8N1 and its low six bits drive the LEDs. |
| 0x80000000–0x807fffff | 8 MiB onboard SDR SDRAM, executable, with byte write enables and refresh |

Unmapped accesses and writes to boot ROM fault. The board drives the CPU and
SDRAM controller at 54 MHz by default, with a selectable 27 MHz setting. Four unsigned 16×16 partial products implement
32-bit multiplication using the 18×18 DSPs. Division takes 32 restoring
steps. The CPU modules are in `components/rv32imac/*.fpr`. They emit RTLIL.
The HDL structural API in `src/structural.fpr` connects their named ports.
`system.fpr` instantiates the PLL, a synchronous ROM initialized from the boot
binary, and the bidirectional SDRAM pads. `sdram.fpr` generates the SDR
initialization, single-word accesses, byte masks, and periodic refresh.

For hardware, `H.emitGowinRtlil` emits a Gowin MULT18X18 cell for an unsigned
product when both inputs fit 18 bits (including explicit zero extensions) and
the result is at most 36 bits. Wider operations use ordinary RTLIL arithmetic.
The board build disables Yosys DSP inference and checks the four cells after
mapping. For simulation, the same circuit emits generic multiply cells into
CXXRTL. The project supplies no Verilog for either path. Yosys still reads its
installed Gowin cell and technology-map libraries during hardware synthesis.

## Build and test

From the repository root, put FP-RISC, OSS CAD Suite and GNU RISC-V binutils
on PATH, with a C++17 compiler for simulation. Alternatively set `OSS_CAD_SUITE` to the suite directory.

```sh
sh boards/tangnano20k/rv32imac/build.sh sim
python3 tests/rv32imac/traps.py
python3 tests/rv32imac/upstream.py /path/to/riscv-tests
python3 tests/rv32imac/counters.py
sh boards/tangnano20k/rv32imac/build.sh
openFPGALoader -b tangnano20k build/imac-54/rv32imac.fs
python3 tests/rv32imac/read_status.py /dev/cu.usbserial-20250303171
```

For 27 MHz, set `CLOCK_MHZ=27` when running the build or tests.
The 27 MHz build writes `build/imac/rv32imac.fs`. Add `sim` to the build
command to simulate the selected clock setting. Both settings use 115200 baud, a 200 µs SDRAM
power-up delay, and a nominal 10 µs refresh interval.

The upstream harness supports riscv-software-src/riscv-tests revision
`fbf2e99730936310d54ed356467d2178d05d3328`. It runs rv32ui, rv32um, rv32ua
and rv32uc in RTL simulation. The misaligned-data test is checked for its
expected trap. The separate Zifencei extension is outside this target.

The default boot program tests compressed fetch and links, multiply/divide
corner cases, subword and distant SDRAM accesses, LR/SC success and failure,
all nine AMOs, and execution from SDRAM. It writes 0x5a on success. Failure
groups 1–5 identify the failing section in `tests/rv32imac/boot.S`. A halted
core reports 0xe0 ORed with its exception cause. Set `BOOT_ASM` to an
absolute assembly source path to build another boot program.

## 54 MHz hardware verification (2026-12-02)

With the core and SDRAM clocked at 54 MHz, the SRAM-loaded board returned
12 consecutive `0x5a` bytes at 115200 baud. The boot diagnostic exercised BRAM,
DSP multiplication, SDRAM data accesses and atomics, and execution from SDRAM.
Nextpnr reported 56.48 MHz for the internal clock. The routed image used
9,660 LUT4s, 1,413 flip-flops, 4 BSRAMs and 4 MULT18X18s. CXXRTL returned
`0x5a` after 4,198,763 clocks. The tested bitstream SHA-256 was
`d1c0471e64c5edab0174f2da2c5f34380b4810b658764cb506a9ad538cc315c1`.

## 27 MHz direct RTLIL hardware verification (2026-12-02)

The Tang Nano 20K booted the direct RTLIL image from an SRAM load. The USB UART
returned 12 consecutive `0x5a` reports at 115200 baud after the initial idle
gap. The diagnostic booted from BRAM, exercised the DSP multiplier, tested
masked SDRAM accesses and atomics, and fetched instructions from SDRAM.
The tested image used 4 MULT18X18s, 4 BSRAMs, 10,043 LUT4s and 1,409 flip-flops.
Nextpnr reported 58.80 MHz for the internal clock against the 27 MHz constraint.
The board ran at 27 MHz. The image SHA-256 was
`45a3abc9e171205d7e1eb379da5515f41d7a2a18d5e47173e4824b5e909fef42`.

The CXXRTL board simulation received the same UART byte after 2,099,379 clocks.
The CXXRTL CPU simulation passed all 60 selected upstream cases and 13 directed
trap cases.

## Original hardware baseline (2026-12-02)

After an SRAM load on the Tang Nano 20K, the USB UART returned 12 consecutive
0x5a reports from the diagnostic. This exercised BRAM instruction fetch, DSP
multiplication, SDRAM byte/halfword/word access, atomics, and instruction fetch
from SDRAM. The routed design used 4 BSRAMs, 4 MULT18X18s, 11,540 LUT4s and
1,461 flip-flops. The internal clock met its 27 MHz constraint. Testing used
27 MHz. Qualification across SDRAM timing corners is still open.

The CPU and board-level SDRAM command simulations passed. All 60 selected
upstream programs produced their expected outcome (59 pass markers and one
expected misaligned trap), plus 13 directed trap cases. Formal ISA certification
and the privileged architecture are outside these results. The SRAM-tested
bitstream SHA-256 is `3ddd3b1b37c74827749fb653d6ffd3831acd4200b36b5859e8d34c6ee0d21d9c`.

## Source attribution

The earlier Verilog implementation used for the baseline came from simple-risc revision
`3afa0d53eb654aabfe893bed766e4c0b579292a2`. The original controller is
nand2mario/sdram-tang-nano-20k (918ae4143eed676d29b706df6ec7ebcb61e257c1).
The controller's Apache 2.0 license is in `sdram/LICENSE`. The original simple-risc
word adapter and PLL (`memory.v` and `pll.v`) are GPL-3.0-only, with the
license in `sdram/LICENSE-GPL-3.0`. Embedded-memory pad assignments
follow the GW2AR-18 table in [Apicula](https://github.com/YosysHQ/apicula/blob/master/doc/sdram.md).
