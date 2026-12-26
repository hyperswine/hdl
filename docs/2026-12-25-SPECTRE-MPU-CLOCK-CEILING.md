# Spectre-MPU clock ceiling on the Tang Nano 20K

Date: 2026-12-25. Board: Tang Nano 20K (`GW2AR-LV18QN88C8/I7`), serial
2025030317. Design: [Spectre-MPU](../boards/tangnano20k/spectre-mpu/README.md),
QOS screen-space profile.

This record replaces the ranking of causes in
[2026-12-24-TANG-NANO-20K-HIGH-FREQ.md](2026-12-24-TANG-NANO-20K-HIGH-FREQ.md).
That note put SDRAM pad timing first. The board results below put the core's
own logic first, and show that the nextpnr estimate does not rate the whole
machine.

## Summary

* The machine is qualified at 72 MHz. At 81 and 90 MHz it fails before it
  touches SDRAM: the ROM rejects an upload, or a program in fast RAM prints
  nothing.
* At 72 MHz the placement decides pass or fail. The same logic passes with
  placement seeds 1 and 2 and fails with seed 3.
* The nextpnr estimate covers register-to-register paths only. It leaves out
  every path that starts or ends at a block RAM pin, every path through a
  multiplier, and every pad path. A placement rated 87.9 MHz failed at 72 MHz
  and one rated 83.4 MHz passed.
* Gowin's own place and route of the same 72 MHz netlist closes at 59 to
  70 MHz at its slow corner, across its five placements. That is another
  placement and a worst-case model, so it is a lower bound and not a
  prediction. (A first run gave 45.9 MHz, which step 1 below shows was an
  artefact.)
* Three cuts in the processor, made the same day, raise that to about
  80 MHz. With them the board passes the diagnostic at 72, 81 and 90 MHz and
  fails at 99 MHz.
* One 81 MHz placement then refused QOS apps. The cause was an untimed path
  into the register file's block RAMs. The register file is now distributed
  RAM read from the instruction register, and three 81 MHz placements pass
  the diagnostic and all nine QOS desktop scripts. Gowin still does not
  close 81 MHz on its own placements.
* SimpleRisc runs a RISC-V core at 84 MHz on this same board. The part is not
  the limit.
* The 90 MHz trial made after cuts 4 and 5 splits by placement again: seed 2
  passes, seed 1 fails only once the display shares SDRAM, and seed 3
  prints nothing. So those cuts recovered 81 MHz but did not extend the
  90 MHz ceiling. See the 2026-12-26 follow-up.

## Board results

[diag.py](../tools/spectre-mpu/diag.py) uploads
[diag.c](../boards/tangnano20k/spectre-mpu/firmware/diag.c) through the UART
ROM. It checks, in order: CPU, multiplier and fast RAM without SDRAM; SDRAM
patterns through the cache and past it; the display reading a known page;
SDRAM patterns while the display runs; one tile copy. It does not touch the
SD card. Three runs each unless noted.

| Build | Clock | nextpnr estimate | Result |
| --- | --- | --- | --- |
| Committed design, seed 3 | 72 MHz | 83.35 MHz | pass (two runs) |
| New PLL dividers, seed 3 | 72 MHz | 83.35 MHz | pass |
| New PLL dividers, seeds 1, 2 | 72 MHz | 82.28, 85.23 MHz | pass (two runs) |
| New PLL dividers and `DRIVE=8`, seed 3 (the default build) | 72 MHz | 83.35 MHz | pass |
| New PLL dividers and registered multiplier outputs, seed 3 | 72 MHz | 87.94 MHz | fails at the first SDRAM pattern with the display on |
| The same, seeds 1, 2 | 72 MHz | 89.62, 85.02 MHz | pass (two runs) |
| Registered pins, `DRIVE=8`, registered multiplier outputs, seed 3 | 72 MHz | 80.76 MHz | pass |
| The same | 81 MHz | 85.84 MHz | fails: the uploaded program prints nothing |
| The same | 90 MHz | 90.81 MHz | fails: the uploaded program prints nothing |
| Direct pins, CAS 3, `DRIVE=8`, registered multiplier outputs | 81 MHz | 100.90 MHz | fails: the ROM rejects the upload |

## What the estimate leaves out

Each point was checked with a small design of its own.

* **Block RAM paths.** nextpnr reports "no interior timing paths" for a block
  RAM that feeds forty levels of logic into a register, and for a register
  that feeds logic into a block RAM data pin. Spectre-MPU has 44 block RAMs:
  the CPU register file, the boot ROM, fast RAM, the cache and the line
  buffers.
* **Multiplier paths.** A register that feeds a MULT18X18 and then a register
  is untimed. Gowin's figure for the multiplier alone is 3.63 ns. The design
  has 13.
* **Pad paths.** With direct pins the SDRAM write data passes three levels of
  logic after its register: 6.2 to 7.4 ns to the pad buffer across four
  placements. The budget (0.625 clocks less 1.5 ns) is 7.18 ns at 72 MHz and
  6.22 ns at 81 MHz. `SPECTRE_PINS=registered` removes that logic. It passes
  at 72 MHz and does not rescue 81 MHz.

A walk over the routed design with nextpnr's own delays gave these worst
untimed paths at 72 MHz. The walk came out 20% pessimistic on a test design,
so the figures rank paths and do not rate them.

| Path kind | Worst case across placements | Where |
| --- | --- | --- |
| Register to block RAM | 13.0 to 14.6 ns | instruction register to the register file's write data |
| Register, multiplier, register | 10.9 to 12.7 ns | instruction register to the product register |
| Block RAM to register | 3.9 to 6.6 ns | line buffers and texel memories |

No one of these separates the failing placement from the passing ones. Which
path fails on the board is not yet known.

## Comparison with SimpleRisc

| | SimpleRisc (fprisc-81, fprisc-84) | Spectre-MPU |
| --- | --- | --- |
| Timing sign-off | Gowin, every path, positive slack at the slow corner | nextpnr, register-to-register paths only |
| Block RAM paths | timed; the cache port was pipelined to close them | untimed; instruction to register-file write is 8 to 15 logic levels |
| SDRAM clock | 48 MHz on its own clock behind a FIFO bridge | the core clock, 72 MHz |
| Pad paths | off the CPU clock | on the core clock; write data is at its limit at 72 MHz |
| Placement | chosen from several, with a floorplan | one seed, no floorplan |

* The two "passes" are different claims. SimpleRisc's 84 MHz covers every
  path at the slow corner. Spectre-MPU's figure covers part of the machine.
* The clock split removes the second limit, not the first. At 48 MHz the
  write-data pad path would have about 11.5 ns in place of 7.2 ns, and the
  SDRAM clock phase would stop moving with the core clock. Spectre-MPU fails
  in the fabric before SDRAM matters.
* The split costs Spectre-MPU more. Its SDRAM also feeds the display and the
  GPU, so 48 MHz in place of 72 MHz is a third less memory bandwidth.
* Spectre-MPU already runs the SDRAM faster than SimpleRisc qualified.
  SimpleRisc kept 48 MHz as the only clock with measured margin on both
  sides. Spectre-MPU's 72 MHz passes patterns with no measured margin.

## Changes made with this work

* 90 and 99 MHz build: SDRAM counter widths and the row-to-column delay
  follow the clock.
* CAS latency 3 is modelled by the test benches. The suite passes at 54, 72,
  81, 90 and 99 MHz.
* The tile write stream sent its data one column early when the row-to-column
  delay is three clocks (99 MHz). Fixed.
* The PLL phase detector runs at 9 MHz in place of 3 MHz, the lowest value
  Gowin's tools accept.
* Registered multiplier outputs and the Gray-coded page target were removed.
* Trial settings of `build.sh`: `SPECTRE_MHZ`, `SPECTRE_CAS`, `SPECTRE_PSDA`,
  `SPECTRE_PINS`, `SPECTRE_SEED`, `SPECTRE_BUILD`.
* Later the same day, after the 81 MHz desktop trial: the register file
  moved to distributed RAM, the cache's look-ahead address lost its decode
  logic, the diagnostic gained a `compact` stage, and `hidden_paths.py` was
  added. See "The path that failed on `cut2-81`" and "Cuts 4 and 5".

## Plan

1. Use Gowin's timing analysis as the judge for Spectre-MPU, since it times
   every path.
2. Pipeline the block RAM and multiplier paths it names, starting with the
   register-file write.
3. Measure whether the display keeps up with a 48 MHz SDRAM, then decide on
   a clock split.

The three steps were carried out the same day. Their results follow, and the
board results with them are in the last section.

## Step 1: Gowin as the timing judge

[gowin_timing.py](../tools/spectre-mpu/gowin_timing.py) hands Gowin the yosys
netlist that nextpnr places, lets Gowin place and route it once for each of
its five placement options, and prints the core clock's closing frequency at
the slow corner (0.95 V, 85 C) with the worst paths grouped by where they
start and end. A run takes about 30 seconds and the five go side by side.

```sh
python3 tools/spectre-mpu/gowin_timing.py build/spectre-mpu/qos --mhz 81
```

The placement is Gowin's, not the one nextpnr loads onto the board. The
figures judge the logic, not one bitstream.

The first run's 45.9 MHz was wrong. Gowin took the netlist's ground
net for a clock, because it reaches block RAM data pins, and reported 4,273
hold violations against it, which its router then tried to repair. With that
net excluded the design before this work closes as follows.

| Asked for | Placements 0 to 4 | Median |
| --- | --- | --- |
| 72 MHz | 59.9, 70.3, 70.3, 64.6, 59.2 MHz | 64.6 MHz |
| 81 MHz | 58.8, 66.6, 66.6, 63.7, 64.1 MHz | 64.1 MHz |

So no placement closed 72 MHz at the slow corner, and the board ran on
margin. Gowin named these worst paths, each 10 to 15 logic levels with
about two thirds of the delay in routing:

* The one-clock bus round trip. The bus address was worked out from the
  program counter in the same clock it was used: an adder for the second half
  of a split fetch, a mux, then the address decoders, the cache compare, the
  read-data mux and back into the processor. The boot ROM, the fast RAM and
  the cache's block RAMs took their address from the end of that logic, which
  nextpnr does not time.
* The register-file write: instruction register, the choice of result, then
  the block RAM's data pins. Also untimed by nextpnr.
* The store-conditional check: the address adder, a 32-bit compare with the
  reservation, then the choice of the next state and of the next bus request.

The multiplier paths and the paths out of block RAMs were not among the
worst.

## Step 2: three cuts in the processor

All three are in `components/improved-rv32imac`, and none changes how many
clocks an instruction takes.

1. **Registered bus address.** The program counter moves only at retirement
   or on a trap. The fetch address, and the address of the second half of a
   split fetch, are worked out then and held in registers. The bus address is
   now one of two registers, chosen by a registered flag.
2. **Registered write-back.** The register file is written in the clock after
   retirement, from a registered copy of the value. The next read is at
   decode, at least one clock later still, and the instruction register that
   supplies the destination does not change before then.
3. **Store-conditional compares rs1.** An atomic's address is rs1 itself, so
   the check compares that and not the output of the address adder.

The simulation suite passes at 54, 72, 81, 90 and 99 MHz, with CAS latency
2 and 3 and with direct and registered pins.

| Design | Asked for | Gowin, placements 0 to 4 | Median | nextpnr estimate (seed 3) |
| --- | --- | --- | --- | --- |
| Before | 72 MHz | 59.9, 70.3, 70.3, 64.6, 59.2 | 64.6 | 83.35 |
| Cuts 1 and 2 | 72 MHz | 62.6, 71.3, 71.3, 64.3, 65.5 | 65.5 | 80.80 (router failed) |
| All three | 72 MHz | 72.0, 72.0, 72.0, 72.4, 72.1 | 72.0 | 105.46 |
| All three | 81 MHz | 76.1, 80.6, 80.6, 79.9, 73.6 | 79.9 | 92.11 (81 MHz build) |
| All three | 90 MHz | 74.6, 80.0, 80.0, 78.5, 76.1 | 78.5 | 99.93 (90 MHz build) |

Gowin stops improving once it meets what it was asked for, so the 72 MHz row
shows that every placement closes, not where the ceiling is. The ceiling is
about 80 MHz at the slow corner, up from about 65 MHz. nextpnr's estimate at
seeds 1 and 2 is 99.67 and 99.45 MHz.

What remains at 80 MHz is a broad set of paths of 9 to 12 levels, within
0.2 ns of each other: the bus round trip from the address registers, the
instruction decode into the next state, the CSR file, the SDRAM controller's
choice among its requesters, and the geometry engine's bin words. Going well
past 81 MHz needs most of them cut, and some of those cuts cost a clock per
instruction.

nextpnr's router failed on two of the builds with these cuts (seed 3 with
cuts 1 and 2 at 72 MHz, and seed 3 with registered pins at 90 MHz): "Failed
to find a route", then an abort. Seed 1 built both registered-pins trials
(81 MHz: 98.51 MHz estimated).

Bitstreams waiting for the board, under `build/spectre-mpu`: `cut2`,
`cut2-s1`, `cut2-s2` (72 MHz, seeds 3, 1, 2), `cut2-81`, `cut2-90` (direct
pins) and `cut2r-81`, `cut2r-90` (registered pins, seed 1).

## Step 3: the display and a 48 MHz SDRAM

A display line is one burst of 256 words, about 262 clocks with its
overhead. A line lasts 1,312 pixel clocks at 48.6 MHz, which is 27.0 us:
1,944 system clocks at 72 MHz and 1,296 at 48 MHz. So the line read takes
13% of the SDRAM's time at 72 MHz and 20% at 48 MHz.

The frame test renders two full frames with tile transfers while the display
scans, and fails on any missed line. It used to run at the 54 MHz ratio
whatever clock was under test. It now takes the ratio from that clock. With
the whole machine slowed:

| System and SDRAM clock | Missed lines | Frame 1 raster and transfer |
| --- | --- | --- |
| 54 MHz | 0 | 770,954 clocks |
| 48 MHz | 0 | 773,286 clocks |
| 40 MHz | 0 | 779,705 clocks |
| 32 MHz | 0 | 799,765 clocks |
| 24 MHz | 0 | 822,514 clocks |

The display is no obstacle to a 48 MHz SDRAM. The cost is elsewhere: the
tile transfers and cache fills take the same number of SDRAM clocks, so they
take half as long again in time at 48 MHz as at 72 MHz.

**Decision: no clock split now.** The fabric fails before the SDRAM does, and
the three cuts moved the fabric's ceiling from about 65 to about 80 MHz with
one clock. A split needs a bridge on four interfaces (the cache, the display
line, the tile stream and the geometry bins), which is a larger change than
all of the above. The order to follow once the board answers again:

1. Run the diagnostic on the 72 MHz builds with the cuts (seeds 1, 2, 3).
2. Run it on the 81 MHz build, then the 90 MHz build.
3. If 81 MHz passes the fabric lines and fails the SDRAM lines, try
   registered pins and the SDRAM clock phase, then CAS latency 3.
4. Split the clocks only if the SDRAM still fails and the fabric has room
   above it.

## Board results with the cuts

The same diagnostic, after the USB cable was connected again. All builds
have the new PLL dividers and `DRIVE=8`; pins are direct and CAS latency is
2 unless noted.

| Build | Clock | nextpnr estimate | Result |
| --- | --- | --- | --- |
| Seeds 3, 1, 2 | 72 MHz | 105.46, 99.67, 99.45 MHz | pass (three runs each) |
| Seed 3 | 81 MHz | 92.11 MHz | pass (13 runs, 156 lines) |
| Seed 3 | 90 MHz | 99.93 MHz | pass (13 runs, 156 lines) |
| Registered pins, seed 1 | 81 MHz | 98.51 MHz | pass (three runs) |
| Registered pins, seed 1 | 90 MHz | 97.50 MHz | fails: no answer from the ROM (two loads) |
| Seed 3 | 99 MHz | 100.28 MHz | fails: no answer from the ROM |
| Seed 1 | 99 MHz | 100.69 MHz | fails: the uploaded program prints nothing |

So the SDRAM, with direct pins, CAS latency 2 and the 225-degree clock, runs
at 90 MHz, and the clock split is not needed for it. The limit is still the
fabric: 99 MHz fails before SDRAM is touched, and at 90 MHz one placement
passes and another does not, as at 72 MHz before the cuts. Gowin's slow
corner figure for this design is about 80 MHz, so 81 MHz is the clock with
a timing argument behind it and 90 MHz runs on margin.

## QOS desktop at 81 MHz

QOS was built for 81 MHz (its board build and `qualify.py` now accept 81; the
SD card runs at 6.75 MHz as at 54 MHz) and run from the UART ROM against
card slot 2, as in the 72 MHz qualification. Three 81 MHz placements of the
desktop fabric were tried, all with the cuts:

| Placement | nextpnr estimate | Probe | Desktop |
| --- | --- | --- | --- |
| `cut2-81`: seed 3, direct pins, Homebrew yosys 0.72 | 92.11 MHz | pass, twice | **fails**: the kernel boots, then refuses the first app image, every time |
| `qos-81`: seed 3, direct pins, OSS CAD suite yosys | 101.10 MHz | not run | boots to the desktop; scripts not run |
| `cut2r-81`: seed 1, registered pins | 98.51 MHz | not run | **passes all nine scripts, twice** |

On `cut2r-81` both runs of the four retained-test and five handoff-test
scripts passed, with zero scan misses in all 192 reports. The median input
latency of a scene repaint was 191 ms in both runs (213 and 216 ms at
72 MHz, 282 ms at 54 MHz).

The failure on `cut2-81` is in the fabric and not in the software: the
kernel built for 72 MHz fails the same way on it, and the kernel built for
81 MHz boots on the 72 MHz fabric. That placement passed the diagnostic 13
times, so the diagnostic does not reach the path that fails. The app image is
the first code to run from the paged region, which the diagnostic never
uses.

(Both of the steps below were done the same day; see the next two
sections.)

**Verdict: 81 MHz works but is not qualified as the default.** One placement
in three fails, which is what a design with its slow-corner ceiling at about
80 MHz should be expected to do. 72 MHz stays the default. Before 81 MHz
can replace it:

1. Find the path that fails on `cut2-81` and add a line for it to the
   diagnostic, so a placement can be judged in 20 seconds.
2. Cut the next group of paths, so Gowin closes 81 MHz on all five
   placements as it now does at 72 MHz.

A particular 81 MHz bitstream that has passed the scripts, such as
`cut2r-81`, can be used as it is.

## The path that failed on `cut2-81`

A kernel with extra prints showed that the app image in memory was correct
and that the app's entry code refused it. The first lines of that code are
`c.lw a4,40(s0)` and `c.beqz a4`, and the branch was taken although the
loaded word was not zero. A 40-line program uploaded through the UART ROM
reproduced it in two seconds, from fast RAM as well as from SDRAM, and
narrowed it down:

* A compressed branch (`c.beqz`, `c.bnez`) directly after a compressed
  `c.mv` or `c.lw` reads a wrong value, usually zero.
* The same pairs with either instruction uncompressed are correct. So are
  compressed arithmetic after a compressed write, and `c.li` or `c.nop`
  before the branch.
* `cut2r-81` runs the same program correctly.

The register file was two block RAMs read in the decode state. Their
address pins took `rs1` and `rs2` from the output of the compressed
expander, so the path was instruction register, expander, register-file
address mux, block RAM address pin: 10 levels of logic on `cut2-81`, the
deepest path into any block RAM in the design, and one that nextpnr does not
time. For a compressed instruction the expander is on the path, and on that
placement it was too slow. The diagnostic was built without compressed
instructions (`-march=rv32im`), which is why it passed 13 times.

Two things came out of this besides the fix:

* `firmware/diag.c` has a `compact` stage: 200,000 rounds of compressed
  instruction pairs with a sum the host also computes. It fails on
  `cut2-81` and passes on `cut2r-81` and on the 72 MHz build.
* [hidden_paths.py](../tools/spectre-mpu/hidden_paths.py) reads a build's
  `mapped.json` and lists the logic levels before every block RAM and
  multiplier input and after every output. These are the paths nextpnr
  leaves out. It counts levels, not delays.

  ```sh
  python3 tools/spectre-mpu/hidden_paths.py build/spectre-mpu/qos --least 6
  ```

## Cuts 4 and 5

**The register file is distributed RAM** (`components/improved-rv32imac/
registers.fpr`). Its two copies are read without a clock at `rs1` and `rs2`
of the instruction register, which holds the expanded instruction, and the
operand registers capture the result as before. The whole read is now a
register-to-register path that nextpnr times, and the expander is no longer
in front of it. No instruction gains a clock: the frame test takes the same
728,087 and 758,422 clocks. It costs 32 `RAM16SDP4` cells and frees two
block RAMs (7,374 LUTs against 7,811 before, by yosys's count).

A first attempt kept the block RAMs and filled two address registers from
the arriving instruction at the fetch acknowledge. It passed simulation and
failed on the board on all three seeds, before or during the upload. It put
the expander behind the cache's block RAM outputs instead (23 levels from
the tag RAM to the processor), which is the same kind of untimed path. It
was dropped.

**The cache picks its look-ahead address by `bus_valid`** and not by
`ram_req`, which came through the address decode and the protection check.
That was the next group on the list: 9 levels into the address pins of the
five cache RAMs. A request for something other than SDRAM now reads a cache
line that nobody uses.

Levels of logic in front of block RAM pins, from `hidden_paths.py` at
81 MHz:

| Path into | `cut2-81` | With cuts 4 and 5 |
| --- | --- | --- |
| Register file address | 10 and 8 | not a block RAM any more |
| Cache data and tag address | 9 | under 6 |
| Fast RAM write enable | 8 | 9 |
| Texel RAM write enable | 6 | 6 |

Behind block RAM outputs the deepest are still the cache tag compare to the
bus (13 to 14 levels to `bus_valid` and the fetch address, 11 to the
processor). Gowin times those, and they are in its list below.

### Results

`SPECTRE_MHZ=81`, QOS profile, direct pins, CAS latency 2, Homebrew yosys:

| Build | Seed | nextpnr | Diagnostic, 3 runs | QOS desktop, nine scripts |
| --- | --- | --- | --- | --- |
| `cut5-81` | 3 | 106.42 MHz | 39 of 39 lines pass | pass, zero scan misses in 97 reports |
| `cut5-81-s1` | 1 | 103.66 MHz | 39 of 39 | pass, zero in 97 |
| `cut5-81-s2` | 2 | 89.57 MHz | 39 of 39 | pass, zero in 97 |

Seed 3 is the seed of `cut2-81`, the placement that failed. The desktop
scripts were run once on each placement, not twice. The simulation suite
passes at 54, 72, 81 and 90 MHz (18 tests each), and `fpr run -- test`
passes.

Gowin does not agree that the design got faster. Asked for 81 MHz:

| Design | Five placements, MHz | Median |
| --- | --- | --- |
| Three cuts (`cut2-81`), run again | 76.3, 78.0, 78.0, 80.0, 67.4 | 78.0 |
| Cut 4 only | 67.7, 74.7, 74.7, 74.9, 76.9 | 74.7 |
| Cuts 4 and 5 (`cut5-81`) | 74.5, 71.3, 71.3, 74.0, 60.0 | 71.3 |

No register-file path is among Gowin's 400 worst in any placement. Its
worst paths are the same families as before (the SDRAM requester mux to the
address pins, the bus round trip, decode to next state) at 10 to 12 levels,
and they are 3 to 4 ns of logic and 11 to 14 ns of wire. So what Gowin
measures here is how well its placer packs this netlist, and the spread
between its own placements of one design (60 to 80 MHz) is as large as the
difference between designs. Which of the two it is has not been settled.

### Where this leaves 81 MHz

* The fault that stopped 81 MHz is found and removed, and the diagnostic now
  catches it in 20 seconds.
* Three placements out of three pass everything that was run. That is
  stronger than before, but it is three placements, and each ran the desktop
  scripts once.
* The second target, Gowin closing 81 MHz on all five placements, is not
  met. Its paths are wire, so the next gain is more likely from placement
  (keeping the bus, cache and SDRAM requester together) or from a register
  on the bus round trip, which costs a clock, than from another cut of this
  kind.
* 72 MHz is still the default in `build.sh`. Nothing here changes it.

### State of the work

* Nothing in `hdl` is committed. The processor, cache, SDRAM and test bench
  changes, the diagnostic, `gowin_timing.py`, `hidden_paths.py` and this
  document are all in the working tree on `main`.
* In `qos`, the board build accepts `SPECTRE_MHZ=81` and the SD card rate
  follows it (6.75 MHz). That is uncommitted too. The prints added to
  `loader/process.c` to find the fault are removed.
* The 81 MHz builds that passed are `build/spectre-mpu/cut5-81`,
  `cut5-81-s1` and `cut5-81-s2`. `cut2-81` is kept as the placement that
  shows the fault: the `compact` stage fails on it.
* What has not been done: a second run of the desktop scripts on each
  placement, registered pins with cuts 4 and 5, and anything that would
  settle whether Gowin's lower figure is noise. The 90 MHz build with cuts
  4 and 5 was run on 2026-12-26; see the follow-up below.

## Follow-up, 2026-12-26: 90 MHz after cuts 4 and 5

The 90 MHz build left open above was made and run on the attached board,
and the default clock was re-run with the same sources. All four builds
use the QOS profile, direct pins and CAS latency 2, and their `cpu.il` is
byte-identical to `cut5-81`.

| Build | Seed | nextpnr | Diagnostic, 3 runs |
| --- | --- | --- | --- |
| `cut5-72` | 3 | 91.51 MHz | pass, 39 of 39 lines, 3 runs |
| `cut5-90` | 3 | 107.49 MHz | fails: no answer after the upload (two attempts, one run each) |
| `cut5-90-s1` | 1 | 108.28 MHz | fails the first `shared` sweep on all 3 runs: 1245, 1731, 1873 bad words |
| `cut5-90-s2` | 2 | 104.53 MHz | pass, 39 of 39 lines, 3 runs |

The default clock was re-checked with the same sources: `cut5-72` (seed 3)
passed 39 of 39 lines in each of three runs. So cuts 4 and 5 keep the
default qualified at 72 MHz; only the 90 MHz result is placement-dependent.
No 72 MHz build with these two cuts existed before this run.

The seed-1 failure is the first time the diagnostic has placed a failure
inside the shared memory stage. `fabric`, `compact`, both `cached`, `direct`,
both `page` and the first `scan` all pass. The first `shared` sweep (the
SDRAM pattern at 0 while the display scans) then reports many bad words at
a different first address each run; the second `shared` sweep (the direct
range) passes. Its first faults were
`0x80012860` (1245 words), `0x800124e0` (1731) and `0x800125e0` (1873), so
the first bad word moves between runs. The seed-3 failure prints nothing
after the upload, as the 81 MHz failures did before cut 4.

Before cuts 4 and 5, `cut2-90` (seed 3) passed the diagnostic 13 times.
After them only one of three placements passes 90 MHz, so the two cuts
that recovered 81 MHz did not extend the 90 MHz ceiling. nextpnr rates all
three above its 90 MHz figures for `cut2` (104.53 to 108.28, against
99.93), and does not order them: its lowest, seed 2, is the one that
passes. This is the same lesson as at 72 MHz, now at 90.

Gowin's slow corner for this netlist asked for 90 MHz
(`build/spectre-mpu/cut5-81/gowin`) is 63.9, 72.3, 72.3, 73.3 and 76.3 MHz,
median 72.3. The passing 90 MHz placement is 18 MHz above that closure.
90 MHz after cuts 4 and 5 is a placement that happened to work, not a
timing closure, and it is not a candidate for the default.

The same `cut5-81` bitstream was run once on the same board that day and
passed, so the board was not the cause of the 90 MHz failures. The logs
are kept beside the builds (`diag.log`, and `diag2.log` for seed 3).
