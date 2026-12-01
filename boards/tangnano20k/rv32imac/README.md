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
privileged trap handler, interrupt controller, CSR extension, MMU or OS boot
environment. A future second memory master would require arbitration across
the entire AMO and invalidation of LR reservations.

## Memory and arithmetic

| Byte address | Device |
| --- | --- |
| 0x00000000–0x00001fff | 8 KiB synchronous, read-only boot BRAM |
| 0x10000000 | Status register. The low byte is repeated on USB UART at 115200 8N1 and its low six bits drive the LEDs. |
| 0x80000000–0x807fffff | 8 MiB onboard SDR SDRAM, executable, with byte write enables and refresh |

Unmapped accesses and writes to boot ROM fault. The board drives the CPU and
SDRAM controller at 27 MHz. Four unsigned 16×16 partial products implement
32-bit multiplication using the 18×18 DSPs. Division takes 32 restoring
steps. The CPU modules are in `components/rv32imac/*.fpr`. They emit RTLIL.
The small Verilog shell connects modules, BRAM, clocking and SDRAM pins.

## Build and test

From the repository root, put FP-RISC, OSS CAD Suite and GNU RISC-V binutils
on PATH. Alternatively set `OSS_CAD_SUITE` to the suite directory.

```sh
sh boards/tangnano20k/rv32imac/build.sh sim
python3 tests/rv32imac/traps.py
python3 tests/rv32imac/upstream.py /path/to/riscv-tests
sh boards/tangnano20k/rv32imac/build.sh
openFPGALoader -b tangnano20k build/imac/rv32imac.fs
python3 tests/rv32imac/read_status.py /dev/cu.usbserial-20250303171
```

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

## Verification on 2026-12-02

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

The SDRAM controller and its word interface come from simple-risc revision
`3afa0d53eb654aabfe893bed766e4c0b579292a2`. The original controller is
nand2mario/sdram-tang-nano-20k (918ae4143eed676d29b706df6ec7ebcb61e257c1).
The controller's Apache 2.0 license is in `sdram/LICENSE`. The copied simple-risc
word adapter and PLL (`memory.v` and `pll.v`) are GPL-3.0-only, with the
license in `sdram/LICENSE-GPL-3.0`. Embedded-memory pad assignments
follow the GW2AR-18 table in [Apicula](https://github.com/YosysHQ/apicula/blob/master/doc/sdram.md).
