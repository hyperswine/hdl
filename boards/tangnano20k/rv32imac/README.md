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
environment; [Spectre-32](../spectre32/README.md) builds the same core with them.
A future second memory master would require arbitration across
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

## WCET timing manifest

`timing.fpr` emits a JSON timing manifest (`schema_version` 1) for
worst-case execution time analysis on this board. It restates no latency of
the RTL. The emitter simulates the HDL graphs with the library simulator. The
fabric and SDRAM controller circuits give each region's transaction latency and
the SDRAM refresh interval and worst stall. The control, execute, compressed
expander and divider circuits give each instruction's stage profile. The
emitter stops with an error in three cases: two members of a class have
different profiles, the formula disagrees with a full simulation at the region
latencies, or the fabric decodes an address outside its range. The committed
manifests are `wcet/rv32imac-27mhz.json` and `wcet/rv32imac-54mhz.json`.

```sh
CLOCK_MHZ=27 sh boards/tangnano20k/rv32imac/build.sh manifest   # build/imac/wcet.json
sh boards/tangnano20k/rv32imac/build.sh manifest                # build/imac-54/wcet.json
fpr sol project.sol manifest                                    # regenerates wcet/*.json
```

Each manifest takes about half a minute to emit. The top-level keys are:

- `target`: ISA `rv32imac_zicntr`, board, board module, `scale`,
  `clock_hz`, `cycle_period_ns` and its exact fraction.
- `architecture`: no pipeline, cache or branch predictor, no timing
  anomalies, one bus master with one outstanding request, and `mcycle` as the
  cycle counter.
- `memory_regions`: name, base, size, access, and `read_cycles` and
  `write_cycles`. A latency counts clocks from the first clock of a bus
  request to its acknowledgement, inclusive. `refresh_stalls` marks SDRAM.
- `cycle_model`: the formula
  `fetch_transactions[form] * code.read_cycles + decode + execute +
  data_reads * data.read_cycles + data_writes * data.write_cycles +
  divide_cycles + retire`. Its fetch transactions per form are 1 for a 16-bit
  instruction at any halfword address, 1 for a 32-bit instruction at
  pc % 4 == 0 and 2 for a 32-bit instruction at pc % 4 == 2. Decode, execute
  and retire each take 1 clock, and the divider adds 33 clocks.
- `instruction_classes`: integer (including LUI, AUIPC and FENCE), multiply,
  counter_read, branch, jump, divide, load, store, load_reserved,
  store_conditional, store_conditional_failed and amo. Each class lists its
  32-bit and compressed mnemonics, its data reads and writes, and its divide
  clocks. It also has one cycle row per code region and data region with the
  `compressed`, `aligned_32` and `unaligned_32` cycle counts. A failed SC
  makes no bus transaction. An AMO reads and then writes.
- `dynamic_stalls.sdram_refresh`: the refresh interval and the largest stall
  one refresh adds to an SDRAM transaction. The bound covers any window of N
  consecutive cycles: `min(sdram_transactions, ceil((N + max_stall_cycles - 1) /
  interval_cycles)) * max_stall_cycles`. A program whose stall-free cycle sum is
  C finishes within the least T with T = C + that bound for N = T.

| | 27 MHz | 54 MHz |
| --- | --- | --- |
| Cycle period | 37.037 ns | 18.519 ns |
| BRAM, GPIO or status transaction | 2 | 2 |
| SDRAM transaction | 7 | 8 |
| Integer, multiply, counter read, branch or jump from BRAM: 16-bit or aligned / unaligned 32-bit | 5 / 7 | 5 / 7 |
| The same from SDRAM | 10 / 17 | 11 / 19 |
| DIV/REM from BRAM, aligned | 38 | 38 |
| LW from SDRAM to SDRAM, aligned | 17 | 19 |
| AMO from SDRAM to SDRAM, aligned | 24 | 27 |
| SDRAM refresh interval / largest stall | 270 / 6 | 540 / 10 |

`tests/rv32imac/wcet_manifest.py` checks the manifest against `mcycle` on the
CXXRTL board model. It first requires the emitted manifest to match the
committed one. It then generates a program that runs each instruction between
two `csrr mcycle` reads, four times in a row, from BRAM and from SDRAM. The
cases cover every class, every form and every data region the manifest lists,
plus DIV/REM operand corner cases such as division by zero and signed
overflow. With no SDRAM access in the window, every repeat must equal the
manifest. With SDRAM, the fastest repeat must equal the manifest and none may
exceed it by more than one refresh stall. Three long loops follow. The BRAM-only
loop must match the stall-free sum exactly. The loops with SDRAM must fall
between that sum and the refresh-aware bound.

## Memory and arithmetic

| Byte address | Device |
| --- | --- |
| 0x00000000–0x00001fff | 8 KiB synchronous, read-only boot BRAM |
| 0x10000000 | Status register. The low byte is repeated on USB UART at 115200 8N1 and its low six bits drive the LEDs. |
| 0x10000004 | GPIO_OUT, readable latch, bits 0–4 SCK, MOSI, NSS, NRST, RF_SW. Reset 0x0c. Only writes enabling byte lane 0 change it. |
| 0x10000008 | GPIO_IN, read-only, bits 0–2 MISO, BUSY, DIO1 through two-flop synchronisers. |
| 0x80000000–0x807fffff | 8 MiB onboard SDR SDRAM, executable, with byte write enables and refresh |

Unmapped accesses and writes to boot ROM or GPIO_IN fault. The board drives the CPU and
SDRAM controller at 54 MHz by default, with a selectable 27 MHz setting. Four unsigned 16×16 partial products implement
32-bit multiplication using the 18×18 DSPs. Division takes 32 restoring
steps. The CPU modules are in `components/rv32imac/*.fpr`. They emit RTLIL.
The HDL structural API in `src/structural.fpr` connects their named ports.
`system.fpr` instantiates the PLL, a synchronous ROM initialized from the boot
binary, and the bidirectional SDRAM pads. `sdram.fpr` generates the SDR
initialization, single-word accesses, byte masks, and periodic refresh.

### Wio-SX1262 for XIAO V1.0

With power disconnected, wire the carrier's labelled sockets to Tang header
numbers SCK 25, RST 26, MISO 27, MOSI 28, NSS 29, BUSY 30, DIO1 31 and
RF_SW 77. Connect 3V3 and GND. Leave VIN, D0, D6 and D7 disconnected.
These pins share the LCD interface. Leave the LCD disconnected.

Using the build prerequisites below, run from the repository root:

```sh
sh boards/tangnano20k/rv32imac/build.sh radio-sim
sh boards/tangnano20k/rv32imac/build.sh radio
# Optional volatile SRAM load and USB serial read (adjust port as needed)
openFPGALoader -b tangnano20k build/imac-54-radio/rv32imac.fs
python3 tests/rv32imac/read_status.py --radio /dev/cu.usbserial-20250303171
```

With CLOCK_MHZ=27 the output directory is build/imac-radio.
The getstatus.S boot program resets the SX1262, waits for BUSY low and
clocks C0 00 MSB-first in SPI mode 0 under one NSS assertion. It repeats
the second response byte over UART until reset. FD indicates BUSY timeout,
FE represents a zero response (the reporter suppresses zero), and FF
suggests MISO held high. A chip mode of 2 in bits 6:4 indicates STBY_RC.
This probe never starts an RF transmission.

For a cold-start oscillator check use `build.sh tcxo-sim` and `build.sh tcxo`
from the same board directory. At 54 MHz the latter builds
`build/imac-54-tcxo/rv32imac.fs`. Load to SRAM as above and use
`python3 tests/rv32imac/read_status.py --tcxo /dev/cu.usbserial-20250303171`.
The tcxo.S probe snapshots GetStatus and GetDeviceErrors, sets DIO3 to
1.8 V with a 5 ms delay, clears the flags, selects STBY_XOSC and snapshots
both values again. It loops over the saved results without transmitting RF.
UART high nibbles 1 through C label successive low nibbles of the two
24-bit snapshots (status then errors, MSB first). F1–F5 indicate BUSY
timeouts. On the XIAO V1.0 carrier the measured values were 2A 0020
before and 32 0000 after.

### FP-RISC Builtin SX1262 driver (54 MHz)

`builtin/sx1262.fpr` implements mode-0 SPI, BUSY polling, reset, GetStatus,
GetDeviceErrors, TCXO setup and LoRa TX. The firmware uses the RV32 Builtin
profile with the FP-RISC checkout's existing startup, runtime and machine
primitives. No radio operations are implemented by the runtime.

The firmware links fprisc's `machine/` and `runtime/` sources, which
releases do not ship, so it is built from the fprisc commit in
`fprisc.lock` with that commit's own `fpr`. `tools/fprisc-pin.sh` makes a
worktree of `../fprisc` (`FPRISC_REPO`) at `../fprisc-pin-<commit>` and
builds `fpr` there the first time, which takes several minutes. The
hardware itself uses the `fpr` that `fpr.toml` pins. Set `FPR_HOME` to use
another fprisc tree. Also needed: the RISC-V bare-metal GCC toolchain and
the FPGA tools described below. Run from the hdl root.

```sh
sh boards/tangnano20k/rv32imac/build.sh builtin-tcxo-sim
sh boards/tangnano20k/rv32imac/build.sh builtin-sim
sh boards/tangnano20k/rv32imac/build.sh builtin-tcxo
sh boards/tangnano20k/rv32imac/build.sh builtin
```

The first two run the compiled programs in CXXRTL with an SDRAM model
and simulated radio responses. The last two build `rv32imac.fs` under
`build/imac-builtin-tcxo` and `build/imac-builtin-lora`, respectively.
Building does not program the FPGA.

* `probe.fpr` never transmits. It repeats the same tagged UART snapshots
  as the TCXO probe above, with F1 for any BUSY timeout.
* **Loading the demo starts transmission immediately.** `demo.fpr` uses
  the Australian test settings and antenna described below. It loads
  TANG20K! once, requests 30 transmissions about three seconds apart,
  then holds the last UART count. FD means BUSY timeout and FE means
  invalid payload, device error or TX timeout.
* For another application, call `board Unit`, then `prepare bus payload`
  with a list of 1–255 byte values. On zero, call `send bus` for each
  packet. Both functions return zero on success. The demo's 256 ms
  radio timeout is intended for short packets.

These targets alone use a 32 KiB boot ROM and a read-only 16-bit timer
at `0x1000000c` (core clock divided by 4096, wrapping every 4.97 s).
Use unsigned modular differences over less than one wrap. RV32 Builtin
cannot consume the I64 result of CPU.csrRead. Code and constants execute
in place, with BSS, heap and stack in SDRAM. The linker rejects initialized
writable data because startup only clears BSS.

#### Builtin hardware check (2026-12-14)

Both images met the 54 MHz internal clock constraint in nextpnr at
56.56 MHz. On the Tang Nano 20K with the Wio-SX1262, the SRAM-loaded
probe reported status and device errors of `2A 0020` before TCXO setup
and `32 0000` afterward. The transmitter's UART count reached 30 and held.

The Nooelec NESDR SMArt v5 captured 15 seconds at 1 MS/s tuned to
920.75 MHz. The decoder below recovered five `TANG20K!` packets with
valid CRCs (0x8772), spaced 3.000032–3.000048 s apart.

![Five LoRa packets centered at 921 MHz](builtin/fpr-waterfall.png)

The first packet begins 0.660376 s into the capture. Its 12 preamble
upchirps are followed by the sync symbols, downchirps and encoded data.

![First packet with individual SF7 chirps](builtin/fpr-chirps.png)

### Bounded LoRa transmit test (Australia, 921 MHz)

Use the 915 MHz antenna and check local power and frequency limits before
loading. From the repository root, use the same toolchain as below:

```sh
sh boards/tangnano20k/rv32imac/build.sh lora-sim
sh boards/tangnano20k/rv32imac/build.sh lora
# Loading starts a run immediately. SRAM only.
openFPGALoader -b tangnano20k build/imac-54-lora/rv32imac.fs
rtl_sdr -f 920750000 -s 1000000 -g 10 -n 15000000 capture.cu8
python3 tests/rv32imac/lora_capture.py capture.cu8
```

lora.S sends TANG20K! at SF7, 125 kHz, CR 4/5 with CRC and a -9 dBm
power setting. It stops after 30 packets spaced 3 s apart at 54 MHz (6 s
at 27 MHz). The UART repeats the binary completed count, FD for BUSY
timeout or FE for radio error/timeout. Reloading starts another run.
The NumPy receiver is specific to this packet format and a nearby, strong
signal. It checks payload CRC without forward error correction.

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
python3 tests/rv32imac/wcet_manifest.py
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
