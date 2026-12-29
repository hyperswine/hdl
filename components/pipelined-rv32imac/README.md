# pipelined-rv32imac

Intent: the RV32IMAC processor of `improved-rv32imac` with a fetch unit that
reads ahead, so that an instruction no longer waits for its own fetch. It is
the processor of milestones 2 and 3 of
`docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md`. It has the same ports and
the same behaviour as the multicycle core: every register write, data access,
fault and trap happens in the same order with the same values. Only the
number of clocks differs.

It is a build option of the Spectre-MPU board (`SPECTRE_CPU`), not the
qualified processor.

## Processor profiles

| `SPECTRE_CPU` | What it adds | Clocks for an instruction that follows the last |
|---|---|---|
| `multicycle` (default) | `improved-rv32imac` | 4, and 1 or more for its fetch |
| `pipe` | a queue of four halfwords filled ahead of the program | 3: operand, execute, retire |
| `pipe2` | a decode slot: the next instruction is expanded early and reads its operands while the one before retires | 2: execute, retire |
| `pipe3` | a guess where the slot's instruction goes: JAL, and branches by a table of 64 two-bit counters | 2, and no refill after a right guess |
| `pipe4` | execute-edge retirement and forwarding for simple arithmetic | 1 for ADD/SUB, AND/OR/XOR, their legal immediate forms and LUI, 2 for other ordinary instructions |
| `pipe5` | eight return addresses, filled at retirement | same as pipe4, with target verification on predicted returns |
| `pipe6` | registered fetch/data request address | same as pipe5 |
| `pipe7` | shorter combinational path for early arithmetic writes | same as pipe6 |

Loads, stores, atomics, multiplies and divides keep their explicit completion
states. The table assumes an available, correct-path instruction.
An unpredicted redirect, trap, incorrect prediction or store into
already fetched code empties the fetch unit and waits for the first
word from the new address.

## Rules the fetch unit keeps

The bus has one master and these rules come from the fabric and the cache
(`boards/tangnano20k/spectre32/fabric.fpr`, the board's `cache.fpr`):

- One request at a time, held until it is answered, and one idle clock
  between requests. A fetch that turns out to be on the wrong path is not
  withdrawn: its answer is thrown away.
- A data access of the running instruction goes before the next fetch.
- A fetch is never sent to a device: the fabric refuses it without selecting
  the device, so a wrong-path fetch has no effect. Its fault is kept beside
  the halfword and becomes a trap only if the program reaches that halfword.
- A store into a word the fetch unit may hold (the last four words that
  arrived) empties it once the store's instruction has retired.
- A WFI stops new requests, as the multicycle core does.
- Nothing that decides a request depends on what the queue holds, except the
  guess of `pipe3`, which is the point of it. On the wrong path the queue can
  hold anything.

## Execute-edge retirement and returns

The decode slot classifies legal short-path operations after compressed
expansion. Only those operations can assert execute and retire together.
The ALU output feeds both the pending write and the retirement bypass for
the next operands. The following PC advances by the original instruction
length. An interrupt still takes priority over issuing the next instruction.
A faulting operation, CSR change or long operation cannot take this path.

The return predictor tracks calls through x1. It takes a snapshot for a
canonical return when that instruction leaves the queue. A prediction
does not push or pop. A matching direction with the wrong destination
still causes a refill. Verified hardware limits are in the proposal.

## Registered address (`pipe6`)

The address register selects a data request only when its matching
access flag will be set. While an earlier fetch is waiting it keeps
the outstanding address, even if a redirect discards the eventual
response. An ALU address delayed by that fetch remains in the saved
address register until the data operation can issue. The selector
projects the state transition onto data and AMO write states. Keep it
in sync with fault, SC failure and AMO transitions in `nextStage`.

## Short arithmetic result (`pipe7`)

The write and operand bypass for an early retirement use only the
operations admitted by `shortAlu`. The full execute result remains
available for comparison. The reduced decoder relies on the earlier
opcode check. When extending the early set, update both decoders and
the legal input set in `tests/spectre-mpu/short_alu.v` together.
The retirement schedule and the interrupt boundary remain unchanged.

## The guess (`pipe3`)

As an instruction leaves the queue for the slot, `target.fpr` reads from its
own bits whether it is a JAL or a branch and by how much it jumps, and the
target is added up and kept. In the slot's first clock a JAL is sent to that
target, and a branch is sent there if the upper bit of its counter is set.
The counter is found by bits 6 to 1 of the branch's address. The queue is
then filled from the target and the instruction is marked. When it executes,
the guess was right exactly when a marked instruction redirects or an
unmarked one does not. The guessed address itself is not compared, so
`target.fpr` must agree with the expander and the execute unit for every
word: `tests/spectre-mpu/target_tb.v` checks all 65,536 halfwords and two
million four-byte words. JALR, traps and returns are never guessed. Counters
start at "weakly not taken" and move at each branch that retires.

## Delivery (`pipe3`, 2026-12-27)

Four rules that only this step has. They change when a word arrives, never
which.

* **No idle clock after an answer.** A data access may start in the clock
  after a fetch was answered, and a fetch in the clock after anything was.
  The cache, the boot ROM and the devices need no gap; fast RAM loses its own
  look-ahead on such a request and takes two clocks.
* **`bus_ahead`.** The cache looks up `fetch_pc` instead of the request's
  address in a clock where this is set. It is a register here, set in the
  first clock of a fetch that the cache already looked up (the bus was idle,
  or `bus_ahead` was set, in the clock before, and `fetch_pc` named this
  fetch), and from then on in every second clock of any request. `fetch_pc`
  is where the next fetch will go: the guessed target, the word after the
  fetch on the bus (`fetch_after`, a register), or the word the queue wants.
  So a fetch that follows another, a guess or a data access is answered in
  its first clock when its line is in the cache. The cache trusts none of
  this: it answers only when the address it looked up is the one on the bus.
  Where a redirect goes is not offered, and the fetch after a redirect is
  answered in its second clock. That is on purpose: `fetch_pc` goes to the
  address pins of the cache's memories, nextpnr times nothing that ends at
  a memory pin, and a redirect is known only at the end of the execute
  clock. Everything offered comes from a register through two multiplexers.
* **A fetch behind a fetch** begins only when the queue will be empty but
  for the word arriving, and not across the end of a cache line. That is
  how the queue catches up after it ran dry.
* **Past the queue.** While nothing is running (`waiting`), a word that
  arrives for an empty queue and an empty slot is also written to the slot.
  It counts there if it is a four-byte instruction that is neither JAL nor
  a branch, and the queue then drops its copy a clock later. This saves a
  clock after a redirect. It is not done behind a running instruction: a
  read-ahead word can be memory nobody wrote, and nothing the queue keeps
  may depend on such a word.

## Counters

With `SPECTRE_PERF=1` the core has the sixteen counters of
`improved-rv32imac/perf.fpr` at the same CSR numbers. Two of them mean
something else here, because a fetch overlaps the instruction before it:

| CSR | Multicycle | Here |
|---|---|---|
| `0xB03` | clocks in fetch | clocks with nothing to run: the fetch unit had not delivered |
| `0xB09` | fetches that needed two words | times the fetch unit was emptied (redirects that were not guessed, traps) |

A cache fill for a fetch on the wrong path counts in `0xB06` and `0xB0F`.

## Checks

- `SPECTRE_CPU=pipe sh boards/tangnano20k/spectre-mpu/build.sh sim` (also
  `pipe2`, `pipe3`, each with or without `SPECTRE_PERF=1`) runs the board's
  whole simulation suite on the core, and compares the probe's retirement
  trace with the multicycle reference `tests/spectre-mpu/probe.trace`.
- `sh tests/spectre-mpu/pipe-compare.sh` runs random programs
  (`tests/spectre-mpu/torture.py`) on the multicycle core and on each of
  these, and requires equal traces. The programs live in SDRAM and do, in a
  random order: chains where each instruction uses the last result, loads
  that feed the next instruction, branches and loops, jumps and calls,
  compressed and misaligned code, multiplies and divides (also by zero),
  LR/SC/AMO with failing SC, CSR access, ecall, ebreak, illegal instructions,
  misaligned and unanswered data accesses, stores into the next
  instructions, jumps to devices and to nothing, and code that runs off the
  end of fast RAM. The bench raises an interrupt after chosen numbers of
  retired instructions, so each core takes it after the same instruction.

## Measured

The board's README (`boards/tangnano20k/spectre-mpu/README.md`, "Processors
that fetch ahead") has the board results, sizes and timing of each step, and
`docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md` reads them against the
proposal's gates. In short, at 72 MHz on the QOS desktop: 6.85 clocks an
instruction in the Main application on the multicycle core, 5.21, 4.58 and
4.43 on the three steps, and 4.16 on the third with the delivery rules above
(3.25 over a whole run of four scripts, from 3.87). None closes 72 MHz at
Gowin's slow corner on every placement yet.

## Files

- `control.fpr`: the state machine and the fetch unit (`build`,
  `buildWith perf deep predict`).
- `target.fpr`: whether a word is a JAL or a branch and its offset, from
  the word's own bits, for the guess.
- `registers.fpr`: the register file's read stage with forwarding of the
  value that is on its way in.
- `core.fpr`: the shell with the ports of `improved-rv32imac`.
- The expander, divider, multiplier, execute stage and CSR file are those of
  `rv32imac` and `improved-rv32imac`.
