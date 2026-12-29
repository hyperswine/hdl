# Spectre-MPU: what FP-RISC code asks of the core

28 December 2026. Tang Nano 20K, 72 MHz. Nothing here is built.

This page follows the
[staged pipeline plan](2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md). It
asks which microarchitecture changes suit the code FP-RISC emits, in two
steps: a count of code shapes on traces, then the schedule model of the plan
extended with four ideas.

**In short.**

* Taking a line for a store without filling it holds up, but is smaller
  than the first count suggested: 1.4 to 1.8 points on top of stores kept in
  the cache, on two traces of three.
* A return stack, 1,024 counters and 64 targets get about 70% of what a
  perfect guess would give: 1 to 5%.
* An instruction cache apart from the data cache pays only as a second
  8 KiB, and one two-way cache of the same total size does better still
  (19%, 6% and 27% at 16 KiB). Halving the present cache is a loss of up to 22%. One cache with a
  port each for fetch and data gets 2 to 3% for no memory.
* Fetching the next line early, as modelled, makes every trace slower.
* Joining instruction pairs in decode gives 13% on one trace and under 1%
  on the others. Most of it is integer tagging, which the compiler could
  remove.
* A short path from a load to its use, and a target table for indirect
  jumps, matter less than expected.
* The four ideas that fit the board, together: 12 to 15% fewer clocks an
  instruction than the five-stage core with a better guess.

All figures are from three FP-RISC example programs under QEMU. They are
not the desktop.

## The traces

The three traces are those of the plan: `numeric` (107 thousand
instructions), `collections` (12.4 million) and the first 200 million of
`classifier`, from the FP-RISC example ELFs of manifest `b63ab5a2`, taken
with [trace.c](../tools/spectre-mpu/issue/trace.c).

## Step 1: a count of code shapes

[mix.cpp](../tools/spectre-mpu/issue/mix.cpp) counts retired instructions by
shape. Its only timing is one 8 KiB direct-mapped data cache with 32-byte
lines, used to class store misses. Full output is in
[mix-results.txt](../tools/spectre-mpu/issue/mix-results.txt).

Percent of retired instructions unless said:

| Shape | numeric | collections | classifier |
|---|---:|---:|---:|
| Loads / stores | 12.5 / 11.1 | 5.3 / 3.9 | 15.5 / 14.6 |
| Branches | 12.9 | 11.5 | 11.5 |
| Branches at sites never taken in the trace | 20% of branches | 52% | 18% |
| Fuel check (`addi s11` then `bgtz s11`) | 0.2 | 6.6 | 0.2 |
| Compare into a register, then branch on it | 0.2 | 4.2 | 0.1 |
| Load used by the very next instruction | 2.6 | 3.8 | 2.3 |
| Load that is the address of the next load | 0.0 | 0.1 | 0.1 |
| Calls / returns | 2.3 / 2.3 | 0.3 / 0.3 | 2.4 / 2.4 |
| Indirect calls and jumps | 0.04 | 0.02 | 0.01 |
| Stores through `sp` or `s0` | 54% of stores | 16% | 56% |
| Store misses per 1,000 instructions | 2.76 | 0.58 | 4.92 |
| Load misses per 1,000 instructions | 1.67 | 2.05 | 7.76 |
| Store-miss fills whose old words were never read | 96% | 99% | 90% |
| The same, with all 8 words overwritten | 53% | 57% | 37% |

What the count says about each idea:

* **A store to a missing line.** Store misses are 40 to 60% of data misses
  on two traces, and 90% or more of the fills they would cause fetch words
  nobody reads before the line leaves the cache. In about half the program
  overwrites the whole line. Over half of all stores go through the stack
  pointer, so new stack frames are a large part of this, not only the heap.
* **Load to use.** A load is used by the next instruction 2 to 4% of the
  time, and a load feeding a load's address is almost absent. Two memory
  stages would cost about 0.03 to 0.06 clocks an instruction.
* **Indirect jumps.** Under 0.05% of instructions, and 97% or more go where
  that site went last on the two long traces (78% on the short one). A
  16-entry return stack matches every return.
* **Fuel check.** 6.6% of instructions in the loop-heavy trace, 0.2% in the
  others. The branch falls through to the refill about once in 10,000
  checks, so its cost is the two instructions, not the guess.
* **Guard branches.** 18 to 52% of branches are at sites never taken, which
  any table of counters learns.
* **A compiler fix.** In `collections`, 4.2% of instructions are a branch on
  a compare result put in a register first (`xor`, `snez`, `bne`), where one
  `bne` on the two operands would do.

## Step 2: the schedule model, extended

[study.cpp](../tools/spectre-mpu/issue/study.cpp) is
[staged.cpp](../tools/spectre-mpu/issue/staged.cpp) with the same rules and
figures, five stages only, and four additions. Its header says what each
is. With the additions off it gives the plan's rows exactly (2.479 and 2.359
clocks an instruction on `numeric` for A1 and B3). All rows are in
[study-results.txt](../tools/spectre-mpu/issue/study-results.txt).

* **Caches.** An instruction cache apart from the data cache, of a given
  size. A next-line fetch: when a fetch fills line L, or first uses a line
  fetched ahead, line L+1 is filled when SDRAM is next free.
* **Guess.** More counters, counters indexed with branch history, more
  targets, a deeper return stack, and a perfect guess as a bound.
* **Claim.** With stores kept in the cache, a store to a missing line takes
  the line without a fill. The "oracle" row claims only when the trace shows
  every word of the line is then written by whole-word stores before any
  word not yet written is read. That is what the compiler could say with
  `cbo.zero` at a new frame or allocation. Only 1.9 to 3.8% of stores start
  such a run.
* **Joins.** A pair that decode runs as one instruction, when the second's
  word is already fetched: the fuel check; `lui` then `addi`; a compare then
  a branch on its result; `slli` then an add, or, or shift right on the same
  register.

### Guess

Clocks an instruction, and the change against the first row:

| Shape | numeric | collections | classifier |
|---|---:|---:|---:|
| Five stages with `pipe3`'s fetch and guess | 2.519 | 1.184 | 2.101 |
| 8 return addresses | −1.6% | −0.4% | −1.6% |
| plus 1,024 counters | −2.3% | −0.6% | −2.5% |
| 4,096 counters instead | −2.3% | −0.6% | −2.5% |
| 4,096 counters and 8 bits of history | −2.2% | −0.8% | −3.4% |
| 1,024 counters and 64 targets | −4.3% | −1.1% | −4.8% |
| 1,024 counters and 512 targets | −4.8% | −1.1% | −5.4% |
| A perfect guess (bound) | −6.4% | −1.5% | −6.8% |

The targets help because they give a taken branch's address at fetch, not
because they predict indirect jumps. History halves or better the wrong
guesses on two traces and still gains less than 64 targets do.

The rows below are against "1,024 counters, 64 targets, 8 return addresses":
2.409, 1.171 and 1.999 clocks an instruction.

### Caches

| Shape | numeric | collections | classifier |
|---|---:|---:|---:|
| One 8 KiB cache, a port each for fetch and data | −2.1% | −0.2% | −2.8% |
| the same with next-line fetch | +5.0% | +0.3% | +2.1% |
| 4 KiB instructions + 4 KiB data | +0.8% | +0.3% | +22.1% |
| the same with next-line fetch | +10.9% | +1.0% | +36.1% |
| 2 KiB instructions + 8 KiB data | +14.9% | −0.2% | +31.8% |
| 4 KiB instructions + 8 KiB data | −0.1% | −2.6% | +20.6% |
| 8 KiB instructions + 8 KiB data | −11.0% | −5.4% | −12.7% |
| the same with next-line fetch | −6.5% | −5.4% | −9.0% |

* A 4 KiB instruction cache cannot hold the classifier's code: fetch fills
  go from 14.6 to 42.6 per 1,000 instructions.
* Only a second 8 KiB pays, and the larger builds already use 45 of the
  board's 46 block RAMs.
* Next-line fetch does halve fetch fills. But each early burst holds SDRAM
  for 23 clocks, and stores and data fills queue behind it. It would need a
  better trigger than "every line", or a memory that serves two requests.

### A larger cache

The plain `pipe3` build uses 41 of the board's 46 block RAMs, and a block
holds 2 KiB of cache data, so 16 KiB of cache is within reach of the plainer
builds. Against the same row as above:

| Shape | numeric | collections | classifier |
|---|---:|---:|---:|
| One 8 KiB cache, two ports (from above) | −2.1% | −0.2% | −2.8% |
| One 8 KiB cache, two ports, two-way | −11.0% | −3.9% | −15.5% |
| 8 KiB instructions + 8 KiB data (from above) | −11.0% | −5.4% | −12.7% |
| One 16 KiB cache, shared port | −4.3% | −2.9% | −17.6% |
| One 16 KiB cache, two ports | −6.5% | −3.1% | −20.6% |
| One 16 KiB cache, two ports, two-way | −18.7% | −5.9% | −26.9% |
| 16 KiB instructions + 16 KiB data | −14.0% | −6.5% | −24.5% |
| One 32 KiB cache, two ports | −16.5% | −4.3% | −26.4% |

* At 16 KiB, split against single has no one answer when both are direct
  mapped: the split wins on `numeric` and `collections`, the single cache
  on `classifier`.
* Two-way settles it. One 16 KiB two-way cache beats the split on every
  trace, and beats a direct-mapped cache of twice its size on every trace.
  What the split buys is that instructions and data stop pushing each
  other out, and two ways buy the same for every pair of lines.
* An 8 KiB two-way cache already equals or nearly equals the 8 + 8 KiB
  split, for half the memory.
* With kept stores, claim and the joins added, the 16 KiB direct-mapped
  cache gives −16.9%, −18.5% and −34.5%, and the 8 + 8 KiB split −22.8%,
  −20.8% and −25.7%. The two-way cache was not crossed with those.

### Stores

| Shape | numeric | collections | classifier |
|---|---:|---:|---:|
| Stores stay in the cache; a missing line is filled first | −5.6% | +4.0% | −3.9% |
| Stores stay only when the line is there | −5.6% | +1.7% | −6.7% |
| the same, with claim (oracle) | −7.0% | +1.6% | −8.5% |
| Fill first, with claim (oracle) | −6.5% | +3.5% | −5.0% |
| Claim on every store miss (bound, not safe to build) | −8.0% | +1.6% | −9.0% |

* "Only when the line is there" is the board's `keep-hit`, and it is the
  better base here as it was on the board.
* The oracle claim gets most of what the unsafe bound would.
* Every kept-store row is slower on `collections`: lines with stores in them
  cost 14 clocks to push out, and that program gains little from keeping
  them.

### Joined pairs

| Pair | numeric | collections | classifier |
|---|---:|---:|---:|
| Fuel check | 0.0% | −2.8% | 0.0% |
| `lui` then `addi` | −0.1% | 0.0% | −0.1% |
| Compare then branch | 0.0% | −3.5% | 0.0% |
| Shift then add, or, or shift right | −0.5% | −8.0% | −0.2% |
| All four | −0.6% | −12.9% | −0.3% |
| Instructions joined, all four | 2.2% | 16.9% | 1.5% |

Almost all of the gain is one program. In `collections` 11% of instructions
are the second half of a shift pair, which is how integers are tagged and
untagged (`slli` then `ori`, `slli` then a shift right). The compiler could
remove most of these and the compare-then-branch pairs itself; Zba and Zbb
cover some of the rest. Only the fuel check has no fix in the compiler.

### Together

| Shape | numeric | collections | classifier |
|---|---:|---:|---:|
| One 8 KiB cache with two ports, stores stay when the line is there, claim, all four joins | −12.3% | −14.5% | −15.3% |
| clocks an instruction | 2.113 | 1.001 | 1.693 |
| the same with next-line fetch | −7.2% | −14.1% | −11.0% |
| 4 KiB + 8 KiB caches, next-line fetch, the rest the same | −6.1% | −18.7% | +12.0% |
| If memory never waited (bound, no joins) | −33.0% | −10.2% | −40.2% |

The first row needs no block RAM beyond what the fetch port of step S1
used.

## What this changes

Against the ranking given before the count was taken:

| Idea | Before | After |
|---|---|---|
| A store takes a line without a fill | Best candidate | Worth doing with kept stores: 1.4 to 1.8 points on two traces. Needs `cbo.zero` from the compiler. |
| Short path from a load to its use | Likely important | Small: loads are rarely used at once, and almost never as an address. |
| Target table for indirect jumps | Likely useful | Not for indirect jumps. 64 targets are worth 1 to 2 points for giving taken branches their address at fetch. |
| Return stack | Wanted | Confirmed: 0.4 to 1.6%, and 8 entries are enough. |
| Separate instruction cache | First pick after the staged core | Only as a second 8 KiB, which the board has no block RAM for. Two ports on one cache instead. |
| Next-line fetch | With the instruction cache | A loss as modelled. |
| Joined pairs | Cheap extras | Large on one program, and mostly a compiler matter. The fuel check is the one for decode. |

## Suggested order

1. The guess: 8 return addresses, 1,024 counters, 64 targets.
2. Stores kept when the line is there, already a trial on the board as
   `SPECTRE_STORES=keep-hit`.
3. In the FP-RISC compiler: branch on the operands directly, and look at the
   tagging shifts.
4. The fuel-check join in decode.
5. `cbo.zero` in the cache and in the compiler's frame and allocation
   code.
6. Two ports on the one cache, inside the staged front end, as the plan
   already says for the fetch port.

## Not done

* No desktop trace. Main and the graphics service were not counted or
  modelled; the desktop fixture under QEMU needs a QOS build that was not
  at hand.
* Wrong-path fetches, interrupts and scanout are not in the model, as in
  the plan.
* The model's data cache in step 1 holds data only; the board's holds
  instructions too.
* "Never read" in step 1 is measured up to the line leaving the cache.
* Two-way caches were crossed with size only, not with kept stores, claim
  or the joins.
* Nothing was sized in LUT4 or timed. A join lengthens decode, and 64
  targets need a memory read at fetch; neither cost is known.
* Next-line fetch was tried with one trigger only.

## Reproduce

```sh
cd tools/spectre-mpu/issue
cc -O3 -shared -fPIC $(pkg-config --cflags glib-2.0) trace.c -o plugin.so $(pkg-config --libs glib-2.0)
c++ -std=c++17 -O2 mix.cpp -o mix
c++ -std=c++17 -O2 study.cpp -o study
start=$(riscv64-unknown-elf-nm base.elf | awk '$3=="fpr_fn_main"{print $1}')
qemu-system-riscv32 -M virt -bios none -kernel base.elf -m 256M -smp 1 -nographic -monitor none \
  -plugin ./plugin.so,o=trace.bin,s=$start,n=200000001
./mix name <trace.bin
./study trace.bin
```

On macOS the plugin is built with `-dynamiclib -undefined dynamic_lookup`
and the Homebrew include path, as [run.sh](../tools/spectre-mpu/issue/run.sh)
does. The classifier trace is 2.4 GB.
