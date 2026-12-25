# Spectre-MPU speed suggestions · 26 December 2026

Kind: suggestions, no hardware or software changed. Written against hdl
`main` at [`bc85b2e`](https://github.com/hyperswine/hdl/commit/bc85b2e9fe5c0c53935ebfed871d6e02c76a1c0e)
and checked against QOS `main` at
[`0a81a6e`](https://github.com/hyperswine/qos/commit/0a81a6e762609214a499333b306899b730fdedf4).
It records the next steps suggested to Jack on 26 December 2026. Nothing
here is a decision; each item is for Jack to accept, change or drop. Every
figure below comes from a recorded source, linked where it is used. Figures
worked out from recorded ones are marked as estimates, with the arithmetic.

## Where the Spectre-MPU stands

- **Cache.** [PR #5](https://github.com/hyperswine/hdl/pull/5) put an 8 KiB
  cache between the processor and SDRAM. On the Tang Nano 20K at 54 MHz,
  unchanged QOS software ran 2.4 times as fast (a window drag step went from
  593M to 243M cycles), with no scan misses.
- **72 MHz default.** Commit
  [`0536aa3a`](https://github.com/hyperswine/hdl/commit/0536aa3a552d60e68087ca27c243d83bb6f32265)
  made 72 MHz the default for the QOS fabric, with a 54 MHz fallback. The
  [board README](../boards/tangnano20k/spectre-mpu/README.md) records that at
  72 MHz, seed 3 routed at an estimated 90.04 MHz, and that on 24 December
  two 81 MHz routes passed internal timing but failed on the board.
- **72 MHz on the board.** The
  [QOS board README](https://github.com/hyperswine/qos/blob/0a81a6e762609214a499333b306899b730fdedf4/bsp/spectre-mpu/README.md)
  records two 72 MHz runs that passed the nine desktop scripts. The median
  End/Home latency fell from 282 ms at 54 MHz to 213 and 216 ms. It also
  says that at 81 MHz the desktop failed to start.
- **81 MHz after the timing cuts.** The same QOS README records that on
  25 December, after three timing cuts in the HDL processor,
  `SPECTRE_MHZ=81` builds were run on three placements. One passed the nine
  scripts twice, with zero scan misses in 192 reports and a median repaint
  latency of 191 ms. One booted to the desktop. One refused the first app
  image every time. 81 MHz is accepted by the build, but 72 MHz stays the
  default. That paragraph cites hdl `docs/2026-12-25-SPECTRE-MPU-CLOCK-CEILING.md`,
  which is not on hdl `main`, and was not found on any hdl branch or
  pull-request head, when this page was written. The three timing cuts are
  also not described in hdl `main`; QOS
  [stage times](https://github.com/hyperswine/qos/blob/0a81a6e762609214a499333b306899b730fdedf4/docs/2026-12-25-SPECTRE-MPU-STAGE-TIMES.md)
  says only that they do not change how many clocks an instruction takes.
- **Clocks per instruction.** The stage-times page says the processor takes
  about 6.4 to 7.3 clocks for each instruction it retires, and its table
  gives 6.1 to 6.7 for painting, 6.2 to 7.1 for the graphics service, 7.0 to
  7.4 for the shell and apps, and 5.8 for app loading. The core still runs
  one instruction at a time.

## Hardware suggestions

In the suggested order.

### 1. Count cache misses and store-buffer stalls first

The stage-times page says the processor's state list suggests at least 4
clocks for a register instruction and about 6 for a load or store. That
floor was read from the HDL source and not measured. It also says how much
of the rest is cache misses is not known, because that run had no miss
counter. The cache itself has no counter: [cache.fpr](../boards/tangnano20k/spectre-mpu/cache.fpr)
detects a miss internally but does not expose a count.

The cache header gives the costs on a hit: the next instruction, when
present, takes 1 clock (it is looked up while the last one retires); any
other read that is present takes 2 clocks; a store takes 2 clocks, updates a
present line and waits in a one-entry buffer for SDRAM. A store is answered
when it enters that buffer, but a later store is not accepted while the
buffer is still pending, and a device access waits for the buffered store.

Suggestion: add counters for instruction and data misses, and for clocks
the processor waits on a pending store or a fill, and rerun the stage-times
scripts. The result would say which of the next two items is worth doing:

- If misses and store stalls are rare, the multicycle states are the limit,
  and suggestion 2 is the next step.
- If stores often wait behind the one-entry buffer, a deeper write buffer
  may be the cheaper change. Whether that is so is not known today.

A larger cache looks unpromising on the recorded evidence. PR #5 says the
QOS profile uses 44 of 46 block RAMs, so two are left, and the 72 MHz route
also used 44 BSRAMs. QOS
[desktop speed](https://github.com/hyperswine/qos/blob/0a81a6e762609214a499333b306899b730fdedf4/docs/2026-12-22-SPECTRE-MPU-SPEED.md)
records that in the simulated cache model even a 32 KiB cache gains only
2.4% over 8 KiB. That was a simulation, not a board run.

### 2. Drop a state, or overlap the next fetch with decode

[control.fpr](../components/improved-rv32imac/control.fpr) runs one
instruction at a time. The Spectre-MPU uses the machine and scene profile
(`modulesConfigured True True`). There the states for an ordinary
instruction are fetch, decode, `operandState`, execute and retire, with a
cross state only when a compressed instruction spans two words. Loads and
stores add a data state. Both scene profiles capture the combinational
execution results (`result_q`, `target_q`) before the retirement mux, which
is the registered result path the board README refers to.

Two suggestions, smallest first:

- **Drop one state from the sequence, or overlap the next fetch with
  decode.** For example, the operand state could be folded back into decode
  if the resulting path still meets timing, or the next fetch could start
  during decode. Either would have to keep the timing cuts that made 72 MHz
  reliable. Saving one clock on every instruction would be roughly a 15%
  gain if the processor takes about 6.5 clocks per instruction. This is an
  estimate: 1 / 6.5 is about 0.154, and 6.5 is a round figure inside the
  recorded 6.4 to 7.3 range.
- **A pipeline that overlaps successive instructions.** This is the larger
  possible win, toward about one instruction per clock when accesses hit.
  It would change the cycle model that WCET bounds depend on, so the WCET
  manifest and any bounds built on the current multicycle timing would need
  to be redone. The improved core's README already notes that the baseline
  WCET manifest does not describe this core.

Area: the 72 MHz route used 10,999 LUT4s of 20,736, so about 9,700 LUT4s
were unused (20,736 − 10,999 = 9,737). That is a count, not a timing
margin. Any of these changes would need routing and a board run, because
81 MHz routes have passed internal timing and still failed on the board.

### 3. 81 MHz, only if a placement runs on the board

81 MHz is about 12.5% faster than 72 MHz (81 / 72 − 1 = 0.125). The gain
exists only for a placement that actually runs on the board, and of the
three 81 MHz placements tried on 25 December, one passed the full scripts.
It is a small, placement-dependent gain, not the main bet.

## Software leftovers

From the QOS stage-times page, at 72 MHz, slot 2 apps unless noted.

- A Files End/Home key takes 208 to 210 ms from input consumed to the flip.
  The shell (Main) takes 110 ms of that.
- **Faster layout.** With the faster layout, laying out the Files window
  (73 entities) fell from 46.0 ms to 20.0 ms. That build is card slot 5,
  which also carries the timers. A pack with the faster layout and no
  timers has not been built, and all six card slots are written, so another
  pack needs a card whose slot area is erased, or a way to erase a slot.
- **Taking Files' reply** costs Main about 27 ms, more than Files spends
  producing it.
- **Putting 75 entities into the message** costs about 33 ms. That figure
  is by subtraction, not timed directly.
- **Flatten, bin and compare** cost the same 25 ms whatever changed. They
  walk about 110 KiB of scene memory through the 8 KiB cache, so they are
  bound by memory, not by instruction count. Building the surface driver
  with `-O2` instead of `-Os` did not help.
- **The flip wait** is 22 to 26 ms, longer than one 16.8 ms scan. Why a
  single flip takes more than one scan was not looked into.
- **Launches.** Clock takes 4.71 s and Files 6.02 s. One kernel loader
  actor accounts for 4.32 s (92%) and 5.36 s (89%). The split between
  reading the card and verifying the image inside that actor was not
  measured.
- **Idle.** With Clock open and no input, the processor is idle about 40%
  of the time.

These are recorded costs, not proposals for how to remove them. The
software side still holds most of a key event, so hardware changes alone
would not bring a key close to a frame.

## Already tried and left out

QOS desktop speed (22 December) records four changes that were tried and
left out. They are listed so they are not proposed again without new
evidence:

- Keeping each unchanged window's entities between frames saved about 3% of
  instructions over the test script and raised peak memory by 53 KiB.
- Replacing the shell's `Sys.loop` with recursion and an occasional tidy
  copied more, not less.
- A lookup table for glyph widths gave no gain.
- Moving kernel code to the 16 KiB fast RAM was left out because, in the
  simulated cache model, even a 32 KiB cache gains only 2.4% over 8 KiB.

The later faster layout changed how glyph advances are found, by binary
search instead of up to 95 clauses in order. That is a different change
from the glyph width table above.

## Suggested order

1. Add the miss and store-stall counters and measure.
2. Use that result to choose between dropping or overlapping a processor
   state and a deeper write buffer, keeping 72 MHz timing.
3. Treat 81 MHz as a bonus only if a placement runs on the board.
4. On the software side, the recorded leftovers above are candidates for
   measurement or change, starting with a pack that has the faster layout
   and no timers once a card slot can be written.

## Sources

- hdl [PR #5](https://github.com/hyperswine/hdl/pull/5), 8 KiB cache.
- hdl [board README](../boards/tangnano20k/spectre-mpu/README.md), clock trials and resource counts.
- hdl [cache.fpr](../boards/tangnano20k/spectre-mpu/cache.fpr) and [control.fpr](../components/improved-rv32imac/control.fpr).
- QOS [bsp/spectre-mpu/README.md](https://github.com/hyperswine/qos/blob/0a81a6e762609214a499333b306899b730fdedf4/bsp/spectre-mpu/README.md), 72 MHz and 81 MHz board runs.
- QOS [2026-12-25 stage times](https://github.com/hyperswine/qos/blob/0a81a6e762609214a499333b306899b730fdedf4/docs/2026-12-25-SPECTRE-MPU-STAGE-TIMES.md).
- QOS [2026-12-22 desktop speed](https://github.com/hyperswine/qos/blob/0a81a6e762609214a499333b306899b730fdedf4/docs/2026-12-22-SPECTRE-MPU-SPEED.md).
