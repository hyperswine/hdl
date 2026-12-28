# Spectre-MPU: a staged pipeline, studied and planned

28 December 2026. Tang Nano 20K, 72 MHz, QOS Native.

This page answers two questions asked after the
[M4–M7 report](2026-12-28-SPECTRE-MPU-M4-M7-REPORT.md): would two
instructions a clock pay, and what would a real staged pipeline look like in
place of `pipe7`, which is the multicycle state machine with a fetch queue,
a decode slot and one overlap. Nothing here is built. Two studies were run
and the plan follows from them.

**In short.** Build one instruction a clock in seven stages, with a
register on both sides of every memory, and rebuild the memory system
first: on the traces, memory costs more clocks than the pipeline shape
does. Two instructions a clock is worth 5 to 6 percent with today's memory
and 9 to 14 percent with a better one, for roughly 1,350 LUT and 98
RAM16 more in the execute loop alone. Leave it until the single pipeline is
measured on the board.

## Study 1: a schedule model on traces

[staged.cpp](../tools/spectre-mpu/issue/staged.cpp) gives every instruction
of a trace the clock its words are fetched in and the clock it executes in.
It has the board's cache (8 KiB, 32-byte lines, a burst that answers words
as they arrive, 15 clocks to the first word of a fetch fill and 17 of a data
fill, one burst or store on SDRAM at a time), a fetch of one 32-bit word a
clock into a small buffer, a guess (two-bit counters, a return stack, an
optional target table), forwarding with a load's value late, a store buffer
that drains at 6 clocks a store, and the pairing rule of the earlier
[replay tool](../tools/spectre-mpu/issue/replay.cpp). Its header lists what
each figure is and what is left out. It was checked on two hand-made loops
with known answers.

The traces are the three FP-RISC examples under QEMU that the earlier
dual-issue section used. They are not the desktop. All 20 shapes are in
[staged-results.txt](../tools/spectre-mpu/issue/staged-results.txt).

Clocks an instruction:

| Shape | numeric | collections | classifier |
|---|---:|---:|---:|
| A1. Five stages, fetch and data share the cache port | 2.479 | 1.179 | 2.067 |
| A2. Five stages, a port each | 2.416 | 1.175 | 1.998 |
| B1. A2 without the return stack | 2.463 | 1.180 | 2.039 |
| B3. A2 with 1,024 counters and 64 targets | 2.359 | 1.169 | 1.943 |
| C1. B3 with four stores buffered | 2.331 | 1.166 | 1.896 |
| C2. B3 with a two-way cache | 2.143 | 1.125 | 1.688 |
| C3. B3 with stores kept in the cache | 2.174 | 1.210 | 1.803 |
| C4. C3 with a two-way cache | 1.950 | 1.149 | 1.460 |
| C5. B3 if memory never waited | 1.505 | 1.042 | 1.057 |
| D2. Seven stages, otherwise B3 | 2.434 | 1.213 | 2.004 |
| D3. Seven stages, otherwise C4 | 2.034 | 1.195 | 1.541 |
| E1. B3, two a clock, one word fetched a clock | 2.294 | 1.104 | 1.881 |
| E2. B3, two a clock, two words | 2.246 | 1.100 | 1.838 |
| E3. C4, two a clock, two words | 1.778 | 1.050 | 1.276 |
| E5. Two a clock if memory never waited | 1.334 | 0.942 | 0.884 |

What the rows say:

* **Memory is the largest item.** In the classifier, shape B3 spends 0.34
  clocks an instruction on missing data lines, 0.28 on a full store buffer
  and 0.15 with nothing fetched, out of 1.94. With no memory waits the same
  pipeline runs at 1.06.
* **Stores are the surprise.** The classifier stores 146 times per 1,000
  instructions and each store holds SDRAM for 6 clocks: 0.88 SDRAM clocks
  an instruction before a single line is filled. A cache that writes every
  store through cannot pass about 1.1 instructions a clock on such code
  whatever the pipeline is. Keeping stores in the cache and writing a line
  back when it leaves (C3) removes that; it needs the two-way cache beside
  it (C4), because lines that hold stores must be written out before they
  can be replaced and a direct-mapped cache replaces too often
  (collections is slower in C3 than in B3).
* **The guess.** The return stack is worth 2 percent (less in collections). A larger counter table
  and 64 targets are worth 3 percent more in the classifier and nearly
  nothing in collections. 512 targets add nothing over 64.
* **Seven stages cost 3 to 8 percent in clocks** against five (D2 against
  B3: 3 percent in the classifier, 4 in collections, 8 with no memory
  waits). The two extra fetch stages cost a clock more at each guess made
  in decode and each wrong guess; the second memory stage costs a clock at
  each load whose value is used at once. Seven stages pay if they buy more
  than that in clock rate, or if five cannot be placed reliably at all.
* **Two a clock** gains 6 percent in the classifier and collections and 5
  in numeric with today's memory (E2 against B3), 9 to 14 percent with the
  better memory (E3 against C4) and 11 to 20 percent with no memory waits
  (E5 against C5). The classifier is the high figure each time.
  13 to 17 percent of instructions run as the second of a pair. Fetching
  one word a clock is nearly enough for it (E1 against E2): instructions
  average 2.86 bytes.
* **A shared cache port** costs up to 3 percent (A1 against A2).

Limits. The absolute figures are optimistic: no wrong-path fetches, no
interrupts, no scanout traffic beyond the measured SDRAM wait. The model
was not checked against the board, because no core of this shape exists and
`pipe7` was not run on these traces. Read the differences between rows.

### What this suggests for the desktop

Arithmetic only, from the board's counters. `pipe7` ran the four scripts
at 2.97 clocks an instruction, of which 0.90 were data clocks and 0.48 had
nothing fetched. `pipe3` counted 7 cache fills per 1,000 instructions over
the whole run and 51 in Main. A staged pipeline pays about 16 clocks a fill
and overlaps the rest of a data access with other work. That puts the whole
run near 1.5 clocks an instruction and Main near 2.3, against 2.97 and 3.66
now. Main stays slow because of its fills, which is what the two-way cache
is for. Treat both figures as rough: they assume the event rates do not
change and nothing new stalls.

## Study 2: the execute loop on this FPGA

[probe.v](../tools/spectre-mpu/issue/stage-probe/probe.v) is the loop a
staged pipeline closes every clock: read the register file (distributed
RAM), forward from the two results ahead, run the ALU, register. One
instruction a clock, and two with a register file of four reads and two
writes. Gowin's own synthesis, placement and slow-corner timing, three
placements, nothing else in the device
([results](../tools/spectre-mpu/issue/stage-probe/results.txt),
[run.sh](../tools/spectre-mpu/issue/stage-probe/run.sh)).

| Shape | MHz | LUT + ALU | RAM16 | Registers |
|---|---|---:|---:|---:|
| One a clock | 84.4, 87.5, 87.1 | 885 | 32 | 194 |
| One, forwarding chosen a clock early | 115.0, 110.6, 108.3 | 854 | 32 | 198 |
| The same, shifter out of execute | 121.8, 117.6, 114.1 | 582 | 32 | 198 |
| Two a clock | 72.2, 74.5, 72.1 | 2,308 | 130 | 426 |
| Two, forwarding chosen a clock early | 103.7, 100.4, 106.5 | 2,205 | 130 | 442 |
| The same, shifter out of execute | 101.2, 99.6, 104.6 | 1,895 | 130 | 442 |

* **Choose what to forward a clock early.** Comparing register numbers in
  the same clock as the ALU holds the loop to 85 MHz alone in the device,
  too close to 72 once the rest of the design is around it. The numbers an
  instruction will meet in execute are known while it reads its operands,
  so the comparison can be registered. That gives 108 to 115 MHz.
* **Two a clock is not ruled out by this loop**: 100 to 106 MHz with early
  forwarding, about 7 percent under one a clock. It is ruled by size and by
  the gain above. The loop alone grows by about 1,350 LUT and 98 RAM16, and
  a second expander, a second decoder and a wider fetch come on top;
  `pipe7` already uses about 14,800 of the 20,736 LUT.
* Moving the shifter out of execute gains a few MHz for one a clock and
  nothing for two. Not worth a late result.

Limit. A loop alone in the device says what the loop cannot exceed, not
what a full design reaches. The cores that exist reach 61 to 75 MHz at this
corner in the full design.

## The plan

### Shape

One instruction a clock, seven stages. The count comes from one rule, the
one the last three days of board failures taught: **a register on both
sides of every memory, and at most a multiplexer or two between a memory
and its registers.** nextpnr times nothing that passes through a block RAM
or a distributed RAM, and logic left there was the cause of every
placement-dependent failure found (27 December, and seed 1 on 28 December).

| Stage | Work | Memory it touches |
|---|---|---|
| F1 | Next address from a register: the guess, the redirect or the address after. Send it to the cache data, the tags, the counters and the target table. | Address pins only |
| F2 | Memory outputs into registers. Tag comparison between registers. | Outputs only |
| D | Put the word in the buffer, cut out one instruction (16 or 32 bits, across a word boundary too), expand, decode, add the target of a JAL or branch, make the guess. | None |
| R | Read both operands, take the value being written this clock, work out what execute will forward. | Register file read |
| X | Forward, ALU, branch decision, data address. Redirect on a wrong guess. | None |
| M1 | Send the data address to the cache. A store joins the store path. | Address pins only |
| M2 | Data and tag outputs into registers, comparison, byte selection. | Outputs only |
| W | Write the register file. Retire: counters, trace, the guess tables. | Register file write |

W is the write at the end of M2's clock, so there are seven clocks from
fetch to result. In the model this is `front 4, taken 2, load 2`: shapes D2
and D3.

### Memory system first

These three changes are worth more than the pipeline shape on the traces.
(As first written this section said the existing cores gain from all three
and that each can be measured with `multicycle`. Step S1 showed that is
wrong for the first one; see "Step S1, as built" below.)

1. **Two cache ports.** Fetch gets its own way into the cache, with its
   own copy of the tags, so a data access no longer waits behind a fetch.
   The block RAMs have one read address each, so this also needs a second
   copy of the data lanes: 41 to 45 of 46 block RAMs.
2. **Two ways.** Already built and measured as `SPECTRE_CACHE=two`.
3. **Stores stay in the cache.** A store marks its line; a marked line is
   written to SDRAM as one burst when it has to make room. A store to a
   missing line fills it first. This needs care that the present design
   does not: scanout and the graphics engines read SDRAM directly, so
   anything they can read must not sit unwritten in the cache. Either such
   regions keep writing through, or the kernel flushes before handing a
   buffer over. Decide this before building; it is the riskiest item here.

### The core

A new component beside the two that exist, with the same ports, selectable
as `SPECTRE_CPU=staged`. The multicycle core stays the default and the
reference for traces.

* **Precise state.** Nothing changes machine state before W except a store
  entering the store path in M1, and a store waits there until every older
  instruction is past the point where it can trap. An interrupt is taken at
  the instruction in X when nothing older can still fault. CSR writes,
  MRET, WFI, FENCE.I, atomics and graphics commands run alone: the pipeline
  drains ahead of them.
* **Forwarding** from M1, M2 and W into X, chosen in R as the probe does.
  A load's value is ready after M2, so an instruction that needs it at once
  waits two clocks. A multiply takes the same two stages. A divide holds X.
* **The guess.** 1,024 two-bit counters and 64 targets read in F1 and F2, a
  return stack of 8, all trained at W. A JAL or branch the target table
  does not know is redirected from D. X compares the address it would go to
  with the address that followed, as `pipe5` does for returns.
* **The fetch rules of the present cores stay**: a fetch is never sent to a
  device, a wrong-path answer is thrown away with its fault, and a store
  into words already fetched empties the front end.
* **Stalls** are one enable a stage, registered where it crosses more than
  two stages. A global stall wire through seven stages would be the next
  long path.

### Steps and gates

| Step | What | Gate |
|---|---|---|
| S0 | The two studies on this page | Done |
| S1 | Two cache ports on `pipe3` (built 28 December; gate not met, see "Step S1, as built") | Board: data wait an instruction falls; three placements pass; `hidden_paths.py` shows no logic beside a memory |
| S2 | Stores kept in the cache, with the two-way cache (built 28 December; gate met with the direct cache only, see "Step S2, as built") | The scanout question answered in writing first. Board: desktop scripts clean on three placements; a soak with the graphics engines running |
| S3 | Back end R X M1 M2 W behind the present fetch queue (built 28 December; gate met, see "Step S3, as built") | Retirement traces equal to `multicycle` on the directed and random programs, interrupts included |
| S4 | Front end F1 F2 D with the guess | The same traces; the model's wrong-guess and taken counts within a few percent of the simulation's on one program |
| S5 | Timing | 72 MHz at Gowin's slow corner on all five placements, and the clock sweep of 28 December passed at 81 MHz on three nextpnr placements |
| S6 | Board A/B on the four desktop scripts | Faster than `pipe7` by more than run-to-run spread, nine scripts and the soak clean |

Stop and report at any gate that fails. S1 and S2 are useful even if S3 to
S6 never happen.

### Two instructions a clock

Not in this plan. Reconsider after S6 if, on the board, memory waits have
become the smaller part: the model says 9 to 14 percent then, and the probe
says the loop can be placed. The loop alone would take about a quarter of
the LUT that are left, before the second decoder and the wider fetch.

## Step S1, as built (28 December 2026): gate not met

**What was built.** A fetch port on the direct-mapped cache
(`SPECTRE_CPU=pipe3-split` or `pipe7-split`; cache options `split` and
`queue-split`). The core sends fetches of cached RAM to the port and
everything else (boot ROM, fast RAM, bank 3, devices) to the bus as before.
The port answers from a second copy of the four data lanes and of the tags,
written by the same fills and stores. One fill machine serves both sides.

**What the plan had wrong.**

* `multicycle` cannot gain: it fetches only when the bus is idle, so no
  data access ever waits behind a fetch. It is the unchanged reference.
* The second port is not free. One block RAM has one read address, so the
  port needs its own copy of lanes and tags: 45 of 46 block RAMs, and 16,270
  LUT4 against 14,284 for `pipe3` (78% of the device against 68%).
* It cannot be combined with the two-way cache as built, which already uses
  46 of 46.

**Checks that pass.**

| Check | Result |
| --- | --- |
| Circuits of every existing core and cache option | Byte for byte as before |
| Cache bench with a second requester on the port | 60,000 bus requests; 30,545 port answers, 8,969 in one clock, 22,327 while a line was arriving |
| Thirteen random programs, trace against `multicycle` | `pipe3-split` and `pipe7-split` equal on all |
| Full `build.sh sim` on `pipe3-split` | Passes |
| Two rules removed in turn (freshness after a store; a fetch in flight over a stored word) | Bench or random programs fail, as they should |
| `diag.py`, three runs, three placements at 72 MHz | 39 PASS each |

In simulation the random programs take 1.2% fewer clocks (`pipe3` 749,749
to 740,941; `pipe7` 727,327 to 718,166 over thirteen programs).

**Board, four desktop scripts, placement 1, 72 MHz** (clocks an
instruction; `pipe3` was the same to 0.02 on three placements):

| | All | Main | Files | Clock |
| --- | ---: | ---: | ---: | ---: |
| `pipe3` | 3.25 | 4.16 | 4.26 | 4.56 |
| `pipe3-split` | 3.22 | 4.07 | 4.17 | 4.48 |
| Data clocks an access, `pipe3` | 3.64 | 5.55 | 5.49 | 5.80 |
| Data clocks an access, `pipe3-split` | 3.57 | 5.04 | 5.06 | 5.31 |

So data wait does fall, about half a clock an access in the applications,
but the whole run gains 0.9% and the applications 2%. One run each; the
three `pipe3` runs show the spread is below 0.5%.

**The gate fails on placements.** Placements 2 and 3 of `pipe3-split` pass
the diagnostic but do not start the desktop at 72 MHz (twice each). With
only the PLL changed both start at 63 MHz, and placement 3 at 67.5. That is
a timing fault, not a logic one. Gowin's slow corner agrees:

| | Worst | Median | Best |
| --- | ---: | ---: | ---: |
| `pipe3` | 63.04 | 69.48 | 72.00 |
| `pipe3-split` | 60.17 | 64.56 | 66.40 |

The slowest new paths run from the port's address register through the tag
compare and the answer into the core's control (12 levels), the same shape
as the bus path that already sits at the limit. `hidden_paths.py` shows no
new deep logic beside a memory (the worst on either build is an old one,
into fast RAM's write enable and out of the boot ROM).

**Reading.** On `pipe3` a fetch port costs 5 MHz and 2,000 LUT4 for 1 to 2%.
It is not worth qualifying there. In the staged pipeline it is still wanted,
because that fetch never shares the bus, but its answer must end in a
register (F2) rather than in the core's control, which is what the plan's
stage list already asks for. S1 should be folded into S4 (the front end),
not done ahead of it. The order of the memory work becomes: stores kept in
the cache (S2) first, since stores cost the most.

Not done: no nine-script run or soak on the split build; `pipe7-split` was
not built for the board; placements 2 and 3 gave no desktop counters.

## Step S2: the scanout question, answered (28 December 2026)

The question was what reads SDRAM behind the cache, because a store kept in
the cache is not in SDRAM until its line is written.

| Reader or writer behind the cache | Where | Source |
| --- | --- | --- |
| Scanout, one 256-word row at a time | Bank 3 only: the controller fixes the bank | `sdram.fpr`, `fetch` |
| Raster lanes, 20-word commands | Wherever the driver points them: the lane takes any bank. QOS points them at `0x807a0000`, bank 3 (`DESC` in the QOS board support) | `gpu/pipeline.fpr` |
| QOS geometry engine, records | `0x80796000` to `0x8079c000`, bank 3; the launch refuses any other base | `gpu/qos_stream.v` |
| QOS geometry engine, bins | `0x807a0000` or `0x807a8000`, bank 3 | the same |
| Tile writer | Bank 3 only | `sdram.fpr`, `bankWrite` |
| Scene profile geometry engine, vertices | `0x8005xxxx`, **bank 0** | `gpu/triangle_stream.v` |

**Rule chosen.** Stores stay in the cache for banks 0 to 2 only. A store to
bank 3 goes to SDRAM at once, exactly as today, including the cached tail of
bank 3's first page, and a device access still waits for it, so a launch
sees finished commands. No line of bank 3 is ever marked. The kernel needs
no flush and no change. The hardware does not rely on "nothing is scanned
in the tail": the tail is written through too.

**What this does not cover.** A driver that pointed the raster lanes at
commands in banks 0 to 2 would launch on stale words; QOS does not, and the
hardware does not check. The scene profile reads vertices from bank 0
behind the cache, so `build.sh` refuses kept stores for a scene bitstream.
A power-on reset clears the tags, marks included; the boot ROM loads memory
again after one, and a processor restart does not reset the cache.

## Step S2, as built (28 December 2026): gate met with the direct cache, not with the two-way cache

Two variants were built, both behind `SPECTRE_STORES` in `build.sh`
(default off; the circuits of every existing option are byte-identical to
before).

* `keep`: a store to a line the cache does not hold reads the line in
  first, then stays.
* `keep-hit`: only a store that finds its line stays; any other goes to
  SDRAM as today. This is the better one and the one the gate was run on.

In both, a line holding kept stores is marked in its tag, and a marked line
chosen as a victim is written back first, as one 8-word write in one open
SDRAM row (`sdram.fpr`, `lineWrites`), ahead of the tile and bin writers and
behind the processor's single accesses and fills.

**Simulation.** The cache bench passes for `keep`, `two-keep`, `keep-hit`
and `two-keep-hit`; under these options it also pushes every line out at the
end and compares the whole chip with the model, and checks at every device
launch that bank 3 is in the chip. Five mutations (side lookups during a
line write, victim tag from the wrong way, bank 3 kept, a kept store that
does not mark its line, a miss that does not wait for a late mark) are each
caught. The full suite passes with `keep` and with `keep-hit` on the
multicycle core, and with the two-way cache and each variant on `pipe3`.
Thirteen random programs give traces equal to the multicycle reference for
`pipe3` with each variant on each cache, and for `pipe7` with `two-keep`.

On the random programs kept stores are **slower** (they store to lines once
and move on): `pipe3`, direct cache, 749,749 clocks plain, 768,880
`keep-hit`, 788,923 `keep`. The desktop is the other way round.

**Board, `pipe3`, direct cache, 72 MHz, three placements of `keep-hit`.**
All three pass the diagnostic (39 PASS, three runs each), the four desktop
scripts (0 misses, 0 dropped) and the soak with the graphics engines (8,192
frames, 0 wrong). Clocks an instruction, the same on all three placements
to within 0.03:

| | All | Other kernel | Scheduler | Graphics service | Main | Files | Clock | Clocks a store |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `pipe3` plain | 3.25 | 2.87 | 3.70 | 3.64 | 4.16 | 4.26 | 4.56 | 6.08 |
| `keep` (placement 1, before the fixes below) | 3.21 | 2.83 | 3.71 | 3.35 | 4.10 | 4.15 | 4.50 | 4.10 |
| `keep-hit` | 3.19 | 2.81 | 3.72 | 3.32 | 3.97 | 3.99 | 4.35 | 3.51 |

So 1.8% overall, 4.6 to 6.3% in the applications and 9% in the graphics
service. Reads get a little slower in the applications (Main 4.10 to 4.53
clocks a read) because a miss may now wait for a line write. Size: 14,169
LUT4 against 14,284 plain, 41 block RAMs both.

**Two faults found on the way, both untimed paths beside memories.** The
first builds failed on one placement in three (and a second attempt on
another); all started the desktop at 63 MHz. `hidden_paths.py` showed why:

1. The tag memory's write enable stood behind the whole decision that a
   store is kept: 11 to 12 levels into a distributed RAM. The mark is now
   written a clock later from registers; a miss in that one clock waits.
2. The line write asked the cache for each word as the tile writer asks,
   so the SDRAM controller's count ran into the lanes' address and the
   lanes' output ran straight into the register behind the pins. The cache
   now counts the words itself and hands them over from a register; the
   controller refuses the option outside 54 to 90 MHz, where its count
   would no longer fit.

**Gowin, slow corner, five placements:** 64.35 worst, 66.34 median, 67.57
best, against 63.04, 69.48, 72.00 for plain `pipe3`. The worst paths are
the core's own (`cpu.control`, `bus.pc`), not the cache's, but kept stores
do not help here and may cost a little.

**Two-way cache: gate not met, and not because of kept stores.** `pipe3`
with the two-way cache does not start the desktop at 72 MHz on this board
with or without kept stores (plain: one placement tried; `two-keep-hit`:
three placements, one of which also fails the diagnostic). All that were
tried start it at 63 MHz. So the plan's "with the two-way cache" needs the
two-way cache made to hold 72 MHz on `pipe3` first, which is its own piece
of work. The desktop scripts were not run at 63 MHz.

**Not verified.** `keep` (fill first) was not rebuilt for the board after
the two fixes. `pipe7` was not run on the board with kept stores. The
multicycle core was simulated but not run on the board.

## Step S3, as built (28 December 2026): gate met

A new component, `components/staged-rv32imac`, selected with
`SPECTRE_CPU=staged`. It is `pipe3`'s fetch queue, decode slot and guess
with a new back end; the expander, execute unit, divider and CSR file are
the multicycle core's. The header of its `control.fpr` gives the rules.

| Stage | What it does here |
| --- | --- |
| R | The decode slot. Both operands are read, with the value W is writing. |
| X | Execute. Operands forwarded from M1, M2 and W. An instruction changes machine state only on the edge it leaves X. |
| M1 | On the bus if it reads or writes memory, and waits there. It retires in its last clock here: the last trap, the interrupt, a wrong guess and a store into fetched words are all settled in this stage. |
| M2 | The answer cut to bytes; a product finished. |
| W | The register file written. |

M2 and W never wait and cannot trap. SYSTEM, FENCE, the atomics, graphics
commands and illegal instructions run alone: they wait in X until M1 is
empty, and nothing enters X while one is in M1. A load, a product, and an
atomic's or a CSR's old value are forwarded only from W, so an instruction
that needs one at once waits two clocks, as planned.

**Gate: retirement traces equal to `multicycle`.** All equal:

* 14 programs (12 random, the predictor's directed program, and a new
  directed program, below) with the direct cache, with the direct cache
  and `keep-hit`, and with the two-way cache and `keep-hit`: 42 traces.
  Interrupts are raised by retirement count in 13 of the programs.
* The probe (CSRs, traps, CLINT, WFI, UART, PLIC, graphics commands)
  against its kept trace, and the whole of `build.sh sim` passes with
  `SPECTRE_CPU=staged`.

Eight rules of the back end were broken one at a time, and the random
programs caught seven: a load treated as ready in M1; no forwarding from W;
an operand not kept while its source drains; an instruction entering X
behind a serial one; an interrupt that does not stop the instruction in X;
a store into fetched words not looked for in the slot and X; and not
refetched at all. The eighth was a rule that held a device access in M1 one
clock more, so that an interrupt the access raises would be taken where
`multicycle` takes it. Nothing told the difference, with or without a new
directed program written for it (`TORTURE_SEEDS=device`: stores to the
CLINT's software interrupt bit in front of ordinary instructions, a taken
branch, a load, a store and a divide, 120 interrupts). The line is already
up in the clock the store is answered. The rule was taken out; the program
stays.

**Speed in simulation**, clocks for the 14 programs, direct cache:
`pipe3` 766,089, `pipe7` 743,462, `staged` 728,714. These programs live in
SDRAM and miss the cache a great deal, so this is not the desktop's number;
that is step S6.

**One build, not run on a board.** 13,593 LUT4 against 14,088 for `pipe3`
without counters, 41 block RAMs both. nextpnr's estimate is 72.29 MHz
against 88.59: the build passes 72 by a hair, which on this board means it
would not hold. That is step S5, and these are known to be in it:

* The sources of an operand are chosen in X by comparing register numbers,
  not a clock earlier in R as planned.
* `fire` (X to M1) waits for the bus's answer and the interrupt request,
  and enables every X and M1 register.
* The multiplier's inputs are the forwarded operands.

**Not done in this step.** No counters (`SPECTRE_PERF`), so no board
measurement is possible yet. The fetch port of S1 is not wired to it.
(Counters and a first board run are in the next section. That section also
shows the 72.29 MHz above was far too kind.)

## The back end's share of S5 (28 December 2026): runs on the board at 63 MHz, not at 72

The aim was to cut the three slow paths listed above, add the counters,
and run `staged` on the board against `pipe3`.

**The estimate above was wrong.** nextpnr times nothing through a memory.
Gowin's place and route, at its slow corner, put the S3 core at 45 to
52 MHz, not 72. The worst paths were not forwarding either. They ran from
the bus's answer, through "the instruction in M1 retires", "X fires", "the
decode slot refills", into the shift of the fetch queue.

**What changed in `components/staged-rv32imac/control.fpr`** (its header
gives each rule):

1. The source of each operand is chosen in R and kept in two bits a
   stage, which follow the producer down the pipe. X selects with those
   bits and compares no register numbers.
2. A misaligned access traps from M1 and never goes to the bus.
3. Serial instructions wait in X until their first operand has come to
   rest in its register. The CSR file and the store-conditional test read
   that register.
4. Everything that depends on the bus's answer is computed both ways and
   chosen by the answer at the end: retire, fire, the slot's refill and
   the queue's next state.
5. "This store wrote into words already fetched" is compared a clock
   ahead, against the address going to the bus, and registered.
6. A second execute unit decodes the slot's instruction in R. X holds
   flags (load, store, atomic, divide, serial, writes a register) and no
   longer decodes for control.
7. Counters, with `SPECTRE_PERF=1`: the same eighteen `pipe3` reports.

**Timing, Gowin's slow corner**, 72 MHz asked, five placements each, worst
/ median / best in MHz. Every row's traces equal `multicycle`'s on the 14
programs (direct cache, `keep-hit`).

| Build | Worst | Median | Best | Clocks, 14 programs |
| --- | ---: | ---: | ---: | ---: |
| S3 core, no counters | 45.29 | 48.38 | 51.71 | |
| changes 1 to 3, counters | 42.13 | 49.95 | 50.11 | 746,164 |
| and 4 | 53.20 | 57.67 | 58.41 | 746,164 |
| and 5, registered | 57.13 | 61.17 | 62.39 | 748,932 |
| and 6 | 58.43 | 62.04 | 63.34 | 758,521 |
| current source | 48.53 | 56.80 | 59.88 | 754,791 |
| current source, route option 1 | 54.08 | 60.70 | 60.70 | |
| `pipe3`, `keep-hit`, counters | 64.35 | 66.34 | 67.57 | 785,114 |

The current source differs from the row above it by one OR gate (a serial
instruction may fire a clock sooner). The drop is placement, not logic:
two netlists that close apart by this much is what Gowin's placer does
here (about 3 MHz either way). Gowin's option to copy high fan-out
registers changed no placement's result.

**On the board, with Gowin's own bitstreams** (`impl/pnr/top.fs` of a
placement; synthesis is yosys):

| Core | Clock | Bitstream | Diagnostics, 3 runs | Desktop start | Four desktop scripts |
| --- | ---: | --- | --- | --- | --- |
| `pipe3` `keep-hit` | 72 | placement 1 | 39 PASS | yes | 22 reports, no missed frame, nothing dropped |
| `staged` | 72 | current source, placement 1 (59.9) | 15 PASS, RAM tests fail | no | |
| `staged` | 72 | row "and 6", placement 3 (63.3) | 39 PASS | no, the loader's RAM check fails | |
| `staged` | 63 | current source, placed for 63 (59.1) | not run | yes | 21 reports, no missed frame, nothing dropped |

So the board agrees with Gowin's report and not with nextpnr's. The staged
core is correct on the board at 63 MHz and not at 72. The 63 MHz run needs
the loader and the script host told the serial speed (100,800 baud); both
were scratch copies and are not in the tree.

**Speed.** On the 14 trace programs `staged` takes 754,791 clocks and
`pipe3` 785,114: 3.9% fewer. At 63 against 72 MHz that is about 9% slower
by the wall clock. The desktop scripts are paced by time, so the two cores
did different amounts of work and the totals are a hint only: `staged`
2.64 clocks an instruction (3.23 thousand million clocks, 1.22 thousand
million instructions), `pipe3` 3.19 (3.64, 1.14). If the mix were the
same, that would be 23.8 against 22.6 million instructions a second. It
was not measured on equal work.

**Size.** With counters and `keep-hit`, yosys's default mapping: `staged`
11,566 LUTs and 6,312 flip-flops, `pipe3` 9,808 and 6,065. 41 block RAMs
both.

**What is left, by name.** A scratch tool walked the mapped netlist and
counted logic levels between named registers. `pipe3`'s deepest is 9.7.
`staged` has these above 10:

| Levels | From | To |
| ---: | --- | --- |
| 11.7 | the cache's tag for the fetch | the fetch queue's halfwords |
| 11.5 | the boot ROM's word | the next fetch address |
| 10.9 | the instruction in M1 | the CSR file (`mepc`, `mtval`, the counters) |
| 10.9 | the instruction in X | the registered overwrite check |
| 10.8 | the cache's tag for the fetch | the decode slot (`rs1`, `rs2`, flags) |
| 10.3 | the instruction in X | the value entering M1 |

The first, second and fifth are the fetch unit, which this core shares
with `pipe3` but loads more heavily: its queue update now also waits on
the data answer. They are step S4's to fix (a fetch port of its own and a
registered slot). The third is the trap decision made in M1 from the
instruction word; flags set in X would shorten it.

**Checks on the current source.** `build.sh sim` passes plain (20 PASS
lines, probe equal) and with counters and `keep-hit` (25). The 14 traces
equal `multicycle`'s with the direct cache (737,960 clocks), the direct
cache and `keep-hit` (754,791) and the two-way cache and `keep-hit`
(712,834). Ten of the new rules
were broken one at a time in a scratch copy and run on eight of the
programs. Nine were caught: the forwarding source not following its
producer (two ways), a serial instruction not waiting for its operand, the
overwrite check reading only the early compare, no refetch after an
overwrite, a misaligned access sent to the bus, no misaligned trap, a
serial instruction firing without its predecode, and X firing without the
bus's answer. One was not: the overwrite check reading only the late
compare (the saved address) and never the early one. Either the early
compare is not needed, because a store is on the bus for more than one
clock, or no program has a store answered in its first clock into words
just fetched. Not settled.

**Not done.** No build with nextpnr of the current source. The other
cores were not rebuilt; only the staged component, the core dispatcher's
`staged perf` line and the trace generator changed.

## Step S4, as built (28 December 2026): traces equal; faster a clock; still not 72 MHz

The front end of `components/staged-rv32imac/control.fpr` was rebuilt as
F1, F2 and D. It still fetches over the shared bus.

**No fetch port.** The plan gives fetch a port of its own into the cache.
That port (step S1) does not combine with stores kept in the cache (step
S2) as the cache is built, and S2 is worth more. So this step registers the
fetch answer and leaves the bus shared. The port is still open.

| Stage | What it does here |
| --- | --- |
| F1 | The fetch address is on the bus. A table of 64 learnt jumps (three 64 by 32 distributed RAMs in `core.fpr`: tag, instruction, target) is read at that address. |
| F2 | The answer is in a register (`in_word`), with "the table says a taken jump ends in this word" beside it. With that bit, fetch turns to the learnt target in this clock. |
| D | The queue (six halfwords now) and the F2 word are read as one row. The head is cut out, expanded and checked against the guess; it goes to the decode slot, or to a second slot behind it (`skid`) when the first is full. |

What each piece is for:

* **F2's register** takes the bus answer off the queue's shift.
* **The second slot** means leaving the queue depends on registers only,
  not on whether X takes the slot in this clock (which hangs on the data
  answer).
* **The table** pays for the clock F2 adds. A jump D has to find costs
  three clocks now (two before). One the table knows costs two, as before.
* **A guess is checked by bits, not by adding.** The entry holds the
  instruction itself and the full address of the word it ends in. D
  compares the head with it: same place and same bits means same target.
  An entry that fails the check is replaced or dropped, and fetch is
  turned again a clock later. A mark that lands on the first half of a
  long instruction is a stale entry: the instruction is fetched again and
  the entry dropped.
* The fast lane from the bus straight into an empty slot is gone.

**Gate: the same traces.** Met. The 14 programs equal `multicycle`'s with
the direct cache, with `keep-hit`, and with the two-way cache and
`keep-hit`. `build.sh sim` passes with counters and `keep-hit` (25 PASS
lines). One fault was found on the way by those programs: a guess that
arrived while the back end was stalled started its fetch without asking
for room, and the queue lost a halfword.

**Gate: the model's wrong-guess and taken counts against the simulation's.**
Not done.

**Clocks for the 14 programs** (simulation):

| | Direct | Direct, `keep-hit` | Two-way, `keep-hit` |
| --- | ---: | ---: | ---: |
| `pipe3` | | 785,114 | |
| `staged` before this step | 737,960 | 754,791 | 712,834 |
| `staged` with this front end | 703,456 | 718,916 | 676,249 |

**Timing, Gowin's slow corner, 72 MHz asked** (worst / median / best):
51.35 / 61.67 / 64.63, and after one more cut (the back end's flush taken
off "a word arrives") 55.31 / 60.69 / 62.00. `pipe3` with counters is
64.35 / 66.34 / 67.57. The two staged rows are the same logic within what
placement does here.

**On the board, Gowin's bitstreams.** At 72 MHz it fails: placement 3 of
the current source passes 30 of 39 diagnostic lines and the loader's RAM
check fails; placement 1 of the build before the last cut passes 8. At
63 MHz (current source, placed for 63, 63.0 MHz at the slow corner) the
desktop starts and the four scripts run clean: 21 reports, no missed
frame, nothing dropped. Diagnostics were not run at 63.

**Counters from those runs.** The scripts are paced by time, so the cores
did not do the same work; clocks an instruction is the fair number, and it
is a hint, not a measurement on equal work.

| | Clock | Clocks an instruction, all reports | Typical report |
| --- | ---: | ---: | ---: |
| `pipe3`, `keep-hit` | 72 MHz | 3.19 | 3.3 to 3.6 |
| `staged` before this step | 63 MHz | 2.64 | 2.8 to 3.1 |
| `staged` with this front end | 63 MHz | 2.61 | 2.6 to 2.9 |

At these numbers the staged core at 63 MHz does 7 to 10% more
instructions a second than `pipe3` at 72. Waiting on data is now the
largest single part: 0.90 clocks an instruction.

**What holds it under 72.** By the level count between named registers,
`pipe3`'s deepest is 9.7 and this build's are about 11: the bus answer
into the fetch address registers and into "a guess is pending"; the data
address into the registered overwrite check; and the instruction in M1
into the CSR file. The first of these is the shared bus again: one answer
line serves fetch and data, and both sides hang logic on it.

**Rules broken on purpose.** Twelve of the front end's rules were broken
one at a time in a scratch copy and run on eight of the programs. Seven
were caught: the upper half kept behind a guess that ends in the lower
half; a guess starting its fetch without room; the table read without its
tag; the second slot forgetting it is full; the head's address not
following a guess; D's event surviving a flush; F2's word surviving a
flush. Five were not, and that is a gap in the programs, not proof the
rules are idle:

* a guess believed without comparing the instruction, and a mark on the
  first half of a long instruction not treated as stale. No program
  rewrites a jump the table has learnt. QOS does load code over old code,
  so these two need a directed program before this core is trusted;
* a second guess taken while one is pending;
* a guess for the lower half of a word entered at its upper half;
* only the last arrived word, not the last four, compared with a store's
  address.

**Not done.** The model comparison above. A directed program for the five
rules. Diagnostics at 63 MHz. `build.sh sim` without counters on this
front end. No nextpnr build.

## Not done

* The model was not run on a desktop trace. The earlier desktop fixture
  under QEMU needs a QOS build that was not at hand.
* The model has no interrupts, so it says nothing about interrupt latency.
* The probe has no stall logic, no CSR file and no data path to the cache.
* No size estimate for the whole core. S3 gives the first real one.
* How stores kept in the cache meet scanout is an open design question, as
  said above.
