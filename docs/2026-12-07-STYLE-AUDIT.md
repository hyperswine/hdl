# Style and safety audit · 7 December 2026

Kind: catalogue only. No code was changed in the audit, and this pull request adds documentation only. It is the per-repo extract of a survey of the hyperswine fpr/Sol trees (ARI-53), measured against fprisc's own style docs.

Scanned from this repo's origin default branch at `3989de353ed5` (`3989de353ed5acfd8fbfe02dd9ca925282b0141f`), 6–7 December 2026, Australia/Sydney (AEDT, UTC+11).

## Summary

HDL produced **23** findings (2 high, 13 med, 8 low) across 66 `.fpr` files. There are **no** blanket `unsafe …` headers and **no** explicit `: unsafe` signatures in the scan — consistent with the current main tip, which already proved tool recursion and removed blanket unsafety. The tree is relatively measured (**94** measures, **76** preconditions).

The two high items are duplicate-helper names defined in six files each (`mux` and `circuit`). Other findings are long functions (`rv32Core` 68 lines, `circuit` 76), a few hand-rolled loops and list walks, and 5 lines of bare HAL names in `src/validate.fpr`.

| severity | findings |
|---|---|
| high | 2 |
| med | 13 |
| low | 8 |
| **total** | **23** |

| category | high | med | low | total |
|---|---|---|---|---|
| `hand-recursion` | 0 | 0 | 3 | 3 |
| `hand-loop` | 0 | 0 | 2 | 2 |
| `effects-coverage` | 0 | 0 | 1 | 1 |
| `duplicate-helper` | 2 | 8 | 0 | 10 |
| `long-function` | 0 | 5 | 1 | 6 |
| `hal-names` | 0 | 0 | 1 | 1 |

Scanner totals for this repo (line or file counts, not finding rows):

| measure | count |
|---|---|
| `.fpr` files | 66 |
| `.sol` files | 6 |
| `measure` lines | 94 |
| Precondition lines | 76 |
| `error` calls | 25 |
| Bare HAL name lines | 30 |
| Headerless `.fpr` files | 66 |

## Style basis

The ideal style is taken from fprisc's own docs and from its best-written modules (`core/prelude.fpr`'s blessed list schemes, `std/list.fpr`'s measured range schemes). These pages live in [hyperswine/fprisc](https://github.com/hyperswine/fprisc):

| Source | Rule |
|---|---|
| [`docs/archive/2026-09-02-DESIGN_PATTERNS.md`](https://github.com/hyperswine/fprisc/blob/main/docs/archive/2026-09-02-DESIGN_PATTERNS.md) §5 | Recursion schemes and `\|>` wherever possible. Explicit recursion is the exception and should be justifiable on the spot. Prefer builtin composition; do not spam helpers. |
| DESIGN_PATTERNS §2–§4, §6 | Data-last argument order so values pipe; one config record with `Module.defaults`; MVU, with effects as data returned from `update`; `Str.*` over bare HAL names (D1, proposed); one spelling per operation (D2). |
| [`docs/2026-11-29-STYLE-SWEEP.md`](https://github.com/hyperswine/fprisc/blob/main/docs/2026-11-29-STYLE-SWEEP.md) | Receive loops belong on `Sys.loop`; two-arm Bool `case` becomes `if`; drop blanket `unsafe module.` headers; replace prelude aliases with std. |
| [`docs/2026-09-19-PROFILES.md`](https://github.com/hyperswine/fprisc/blob/main/docs/2026-09-19-PROFILES.md) | `unsafe base.` is the blanket marker; `profile base, effects.` turns on effects and coeffects; a file with no header is Base. |
| [`docs/2026-11-29-PRECONDITIONS-SWEEP.md`](https://github.com/hyperswine/fprisc/blob/main/docs/2026-11-29-PRECONDITIONS-SWEEP.md) | Turn argument-validation `Err` into preconditions; replace `unsafe` structural walks with `measure`. |
| [`docs/2026-12-02-SURFACE-ERGONOMICS-IMPACT-ANALYSIS.md`](https://github.com/hyperswine/fprisc/blob/main/docs/2026-12-02-SURFACE-ERGONOMICS-IMPACT-ANALYSIS.md) | Prefer measured `List.foldRange` / `mapRange` / `buildRange` (and the planned `Int.foldRange` / `Int.times`) over hand loops. |
| [`docs/2026-11-25-STDLIB-DEPRECATIONS.md`](https://github.com/hyperswine/fprisc/blob/main/docs/2026-11-25-STDLIB-DEPRECATIONS.md), `compiler/Infer/Builtins.hs:86` | Deprecated std module aliases were removed in v0.17.0. `intMax` / `intMin` are refused in new commits (Int is arbitrary-precision in v1.0). |

## Findings

Findings are grouped by category, then by severity. A category with 40 or fewer rows is shown in full; larger ones give the count and the highest-severity examples. Every count below was taken from the audit tables; nothing was invented.

### `hand-recursion` (3: 3 low)

A list walked by explicit recursion (`Nil` / `::`) where a fold, map, filter or measured scheme fits (DESIGN_PATTERNS §5).

Default suggested fix: Express as `List.fold`/`List.map`/`filter` (or a measured scheme); keep explicit recursion only when justified

| file:line | severity | what's wrong | suggested fix | effort |
|---|---|---|---|---|
| `tests/run_all.fpr:99` | low | `repeatItem` walks a list by explicit recursion (Nil / ::) | Express as `List.fold`/`List.map`/`filter` (or a measured scheme); keep explicit recursion only when justified | S |
| `tests/run_all.fpr:103` | low | `sumList` walks a list by explicit recursion (Nil / ::) | Express as `List.fold`/`List.map`/`filter` (or a measured scheme); keep explicit recursion only when justified | S |
| `tests/test_boards.fpr:40` | low | `makeStim` walks a list by explicit recursion (Nil / ::) | Express as `List.fold`/`List.map`/`filter` (or a measured scheme); keep explicit recursion only when justified | S |

### `hand-loop` (2: 2 low)

A hand-rolled counting loop (`i + 1` against a bound). Prefer measured `List.foldRange`/`mapRange` or the planned `Int.foldRange`.

Default suggested fix: Use `List.foldRange`/`mapRange` (measured) or the planned `Int.foldRange`

| file:line | severity | what's wrong | suggested fix | effort |
|---|---|---|---|---|
| `components/memory.fpr:14` | low | `awGo` is a hand-rolled counting loop (i + 1 against a bound) | Use `List.foldRange`/`mapRange` (measured) or the planned `Int.foldRange` | S |
| `components/uart.fpr:20` | low | `divWGo` is a hand-rolled counting loop (i + 1 against a bound) | Use `List.foldRange`/`mapRange` (measured) or the planned `Int.foldRange` | S |

### `effects-coverage` (1: 1 low)

How many files opt into `profile base, effects.` and how many effect, coeffect or pure annotations exist.

Default suggested fix: Move libraries to the effects profile and annotate effects/coeffects, narrowest first

| file:line | severity | what's wrong | suggested fix | effort |
|---|---|---|---|---|
| (repo) | low | 0 of 66 .fpr files are on `profile base, effects.`; 0 effect/coeffect/pure annotations in total | Move libraries to the effects profile and annotate effects/coeffects, narrowest first | L |

### `duplicate-helper` (10: 2 high, 8 med)

The same top-level name is defined in three or more non-test files. Some hits are sibling modules that share an API name (`open`, `stop`); treat the raw count as an upper bound.

Default suggested fix: Keep one definition in a shared module (or use the std/prelude one) and import it

| file:line | severity | what's wrong | suggested fix | effort |
|---|---|---|---|---|
| `boards/tangnano20k/rv32imac/report.fpr` | high | `circuit` is defined in 6 files: boards/tangnano20k/rv32imac/report.fpr, boards/tangnano20k/rv32imac/sdram.fpr, components/rv32imac/compressed.fpr, components/rv32imac/control.fpr, components/rv32imac/divide.fpr … | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `boards/tangnano20k/rv32imac/sdram.fpr` | high | `mux` is defined in 6 files: boards/tangnano20k/rv32imac/sdram.fpr, components/rv32imac/control.fpr, components/rv32imac/execute.fpr, components/rv32imac/signals.fpr, hdl.fpr … | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `boards/tangnano20k/demo.fpr` | med | `emit` is defined in 4 files: boards/tangnano20k/demo.fpr, boards/tangnano20k/frame.fpr, boards/tangnano20k/rv32imac/hardware.fpr, components/rv32imac/core.fpr | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `boards/tangnano20k/rv32imac/sdram.fpr` | med | `both` is defined in 4 files: boards/tangnano20k/rv32imac/sdram.fpr, components/rv32imac/control.fpr, components/rv32imac/execute.fpr, components/rv32imac/signals.fpr | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `components/rv32imac/control.fpr` | med | `either` is defined in 3 files: components/rv32imac/control.fpr, components/rv32imac/execute.fpr, components/rv32imac/signals.fpr | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `components/rv32imac/signals.fpr` | med | `bit` is defined in 3 files: components/rv32imac/signals.fpr, hdl.fpr, src/signal.fpr | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `hdl.fpr` | med | `add` is defined in 3 files: hdl.fpr, src/elaborate.fpr, src/signal.fpr | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `hdl.fpr` | med | `defaultDomain` is defined in 3 files: hdl.fpr, src/ir.fpr, src/signal.fpr | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `hdl.fpr` | med | `elaborateSeq` is defined in 3 files: hdl.fpr, src/elaborate.fpr, src/elaborate_exact.fpr | Keep one definition in a shared module (or use the std/prelude one) and import it | M |
| `hdl.fpr` | med | `elaborate` is defined in 3 files: hdl.fpr, src/elaborate.fpr, src/elaborate_exact.fpr | Keep one definition in a shared module (or use the std/prelude one) and import it | M |

### `long-function` (6: 5 med, 1 low)

A function whose definition spans 60 lines or more.

Default suggested fix: Split into named steps / a `|>` pipeline of smaller functions

| file:line | severity | what's wrong | suggested fix | effort |
|---|---|---|---|---|
| `components/rv32core.fpr:90` | med | `rv32Core` spans 68 lines | Split into named steps / a `\|>` pipeline of smaller functions | M |
| `components/rv32imac/control.fpr:21` | med | `circuit` spans 76 lines | Split into named steps / a `\|>` pipeline of smaller functions | M |
| `components/rv32imac/execute.fpr:26` | med | `circuit` spans 64 lines | Split into named steps / a `\|>` pipeline of smaller functions | M |
| `components/uart.fpr:23` | med | `uartTx` spans 60 lines | Split into named steps / a `\|>` pipeline of smaller functions | M |
| `examples/rv32_tn20k.fpr:41` | med | `circuitOf` spans 63 lines | Split into named steps / a `\|>` pipeline of smaller functions | M |
| `tests/run_all.fpr:315` | low | `main` spans 81 lines | Split into named steps / a `\|>` pipeline of smaller functions | M |

### `hal-names` (1: 1 low)

Bare HAL string names (`strlen`, `charAt`, `substr`, `chr`, `strcat`) instead of `Str.*` (DESIGN_PATTERNS §6 D1, proposed).

Default suggested fix: Use `Str.*` (DESIGN_PATTERNS §6 D1, proposed)

| file:line | severity | what's wrong | suggested fix | effort |
|---|---|---|---|---|
| `src/validate.fpr` | low | 5 lines use bare HAL string names (strlen/charAt/substr/chr/strcat) | Use `Str.*` (DESIGN_PATTERNS §6 D1, proposed) | S |

## Cross-repo items that affect this repo

- This tree is ahead of most application repos on unsafety: the current main tip already removed blanket headers and proved tool recursion. Remaining work is mostly duplication, long functions and a few hand-rolled loops.
- No deprecated std import or stale toolchain pin was found.

## Suggested pre-v1 fix order

This is a suggested order only. Nothing in this pull request implements it.

1. **Consolidate repeated names (M).** `mux` (6 files) and the other helpers defined in three or more files; some may be intentional sibling APIs.
2. **Split long functions (M).** `circuit` (76 lines), `rv32Core` (68), and the four other 60-line functions.
3. **Schemes and cosmetics (S).** The remaining hand-rolled loops and list walks, and 5 bare HAL lines in `src/validate.fpr`.

## What was not checked

This catalogue is a mechanical scan plus a sampled fpr 0.18.0 (`84102710`) `--editor-json` pass, and a read of the sites that scan highlighted. It is not a proof, and it is not a runtime test.

**Out of scope for every repo in the survey**

- Mac-only code paths and macOS launchers.
- Native, QEMU and hardware runtime behaviour.
- The Playground archive (652 files, counted only, not catalogued).
- Haskell sources (the fprisc compiler, neomusic, NeoProlog, simple-risc) and other non-fpr/Sol languages.
- Docs snapshots and generated store blobs under `.fpr/`.

**Limits of the scan itself**

- `duplicate-helper` counts any name defined in three or more non-test files, so sibling modules that share an API name (`open`, `stop`, `build`) inflate the total. Treat it as an upper bound.
- List-walk and counting-loop checks match code patterns (a self-recursive definition with `Nil`/`::`, or `+ 1` against a bound). They do not understand when a function is the scheme layer itself (prelude primitives are marked as such where they appeared).
- Dead-code sampling looked only at qos `programs/mods` + `std/` and terra-ii `src/`. A name used from another repo would show up as unreferenced here.
- Compiler type errors from the audit harness were discarded as unreliable (`fpr --stdcheck` still passes those std modules). Only SafetyError results from a root check of fprisc `std/` are reported, and only 53 of 86 std modules returned results in that pass.

- Hardware / Tang Nano runtime behaviour was not exercised.

---

Effort key used in the tables: **S** = minutes to an hour, **M** = a focused session, **L** = a multi-PR change. Severity is scaled by file role (library and app code higher; tests, benches and examples lower).
