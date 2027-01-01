# Suggestions: using Sol effects and handlers in HDL scripts

30 December 2026

The HDL repository has 7 `.sol` scripts (`project.sol` and
`tools/{artys7,build,flash,synthesise,test,verify}.sol`), all written
against `sol/lib/project` with direct `C.command`, `C.observe`, and
`C.live` calls. None currently use `profile sol, effects.` or
`sol/lib/ops.sol`.

Because `hdl` is small and hardware-facing—mixing synthesis,
place-and-route, multi-board toolchains (Tang Nano 20K / OSS CAD Suite
and Arty S7-50 / openXC7), and persistent SPI flashing—a thin effect
and coeffect layer would remove real duplication and add safety
guardrails without complicating the scripts.

## Summary of opportunities

| Area | Candidate files | Effect / coeffect | Concrete payoff |
|---|---|---|---|
| Duplicated tool discovery | `tools/artys7.sol`, `tools/flash.sol`, `tools/synthesise.sol` | Coeffects: `OssCadSuite`, `OpenXc7`, `FprBin` | Delete 3 copy-pasted `getEnv`/`isExec`/`pickBin` implementations; uniform CLI/env overrides |
| Hardware loading & flashing | `tools/flash.sol`, `tools/artys7.sol` (`load`, `flash`, `check`, `blank`) | `Ops.Process` + `with managed` cleanup | `--dry-run` before touching SPI flash; guaranteed `blank` reload even if UART `check` fails |
| Synthesis & P&R pipelines | `tools/synthesise.sol`, `tools/artys7.sol` (`synthesise`, `demo`) | `Ops.Process` + timing/caching handler | Per-stage wall-clock timings (`fpr`, `yosys`, `nextpnr`, `gowin_pack`); skip unchanged stages |
| Test & verification suites | `tools/test.sol`, `tools/verify.sol` | `Check` / `Ops.Process` | Run all 9 test files or all 10 Verilog examples and report every failure instead of stopping on the first |

## 1. Replace copy-pasted tool discovery with coeffects

`tools/artys7.sol`, `tools/flash.sol`, and `tools/synthesise.sol` each
repeat the same `getEnv`, `isExec`, `pickBin`, and hardcoded
`/Users/jasonqin/Documents/Libs/oss-cad-suite/bin/...` discovery logic
(shelling out to `/bin/sh`, `/bin/test`, and `/usr/bin/which`).

A single shared module (`tools/env.sol`) can declare toolchain
coeffects and resolve them once at entry:

```sol
profile sol, effects.

OssCadSuite = Coeffect String.
OpenXc7     = Coeffect String.
FprBin      = Coeffect String.
Board       = Coeffect String.
```

Then `tools/synthesise.sol`, `tools/flash.sol`, and `tools/artys7.sol`
just `get OssCadSuite` / `get OpenXc7` instead of re-probing paths, and
`project.sol` can bind overrides once (`with ... as OssCadSuite in { ... }`)
for every subcommand.

## 2. Dry-run and guaranteed cleanup for board flashing and UART checks

Hardware commands have real side effects:

- `tools/flash.sol --flash` and `tools/artys7.sol flash` overwrite
  persistent SPI flash.
- `tools/artys7.sol check <name> <uart>` loads a demo bitstream, checks
  UART output against software, and then loads the blank image unless
  `--keep` is passed.

Routing `openFPGALoader` and synthesis steps through `Ops.Process.run`
(with a `Run.dry` handler) gives:

- **`--dry-run` for flashing and synthesis**: prints the exact
  `openFPGALoader` / `yosys` / `nextpnr-himbaechel` invocations,
  selected FTDI serial, and bitstream path without touching the board.
- **Scoped cleanup for `artys7.sol check`**: wrapping the board session
  in a managed resource / handler guarantees the blank image is loaded
  even when the UART comparison fails or times out, instead of leaving
  the board running the failed demo.
- **Offline command-line tests**: verify Tang Nano 20K and Arty S7
  argument assembly (`-b tangnano20k`, `-f`, MMCM/FASM steps) with a
  stub `Ops.Process` handler without a board plugged in.

## 3. Collect-all reporting and timing for `test.sol` and `verify.sol`

Currently:

- `tools/test.sol` chains 9 `C.live ["fpr", "run", ...]` calls with
  `>>`, stopping at the first failing suite.
- `tools/verify.sol` runs `emitAll`, `checkIverilog`, and `checkYosys`
  across 10 examples and aborts on the first syntax or lint failure.

With a `Check` effect (or an `Ops.Process` handler that records exit
codes and durations):

```sol
Check = Effect {
  step : String -> List String -> Unit
}.
```

- **Default / audit handler** runs all 9 test files (or all 10 examples
  through `fpr`, `iverilog`, and `yosys`), prints a pass/fail table with
  per-step timings, and exits non-zero at the end if any failed.
- **CI / fail-fast handler** keeps the current stop-on-first-failure
  behaviour using the exact same script body.

## 4. Stage timing and caching for `synthesise.sol` and `artys7.sol`

FPGA synthesis and place-and-route (`fpr run` → `yosys` →
`nextpnr-himbaechel` → `gowin_pack` / `fasm2frames` + `xc7frames2bit`)
are the slowest steps in the repo. Running each stage through
`Ops.Process.run` lets an outer handler:

- Print a timing breakdown per stage (useful when tracking P&R
  bottlenecks on Tang Nano 20K or Arty S7).
- Cache unchanged stage outputs (e.g., skip re-running `yosys` if the
  elaborated `.v`/`.il` hash hasn't changed while iterating on `.cst`
  constraints or `nextpnr` seeds).
- Capture stdout/stderr into `build/<top>.log` automatically while
  keeping terminal output concise.

## Suggested rollout order

1. **Add `tools/env.sol`** with `OssCadSuite`, `OpenXc7`, `FprBin`
   coeffects plus `Run.live` / `Run.dry` wrappers over `sol/lib/ops.sol`.
2. **Migrate `tools/flash.sol` and `tools/synthesise.sol`** first—this
   immediately deletes the duplicated `getEnv`/`isExec`/`pickBin`
   helpers and adds `--dry-run` + stage timing.
3. **Migrate `tools/test.sol` and `tools/verify.sol`** to collect-all
   reporting, then fold `tools/artys7.sol` onto the same shared
   `tools/env.sol` harness.
