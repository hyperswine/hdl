# Tang Nano experiment archive

On 21 December 2026 the `experiments` branch captured the complete HDL
tree at `1ad6e88274b0fda3713922e12575fb9f3e2ce9c4`, including the first
Spectre-MPU integration, Harbor and Terra II. The files retain their
original paths, build scripts, tests and measurement notes together.

Use a separate worktree to reproduce a run without switching the active
checkout. Run these commands from a clone with the archive branch.

```sh
git worktree add --detach ../hdl-experiments 1ad6e88
cd ../hdl-experiments
sh boards/tangnano20k/gpu/scene/build.sh sim stream54
```

To continue work on the branch instead, use
`git worktree add ../hdl-experiments experiments`. Inspect the original
board notes without a worktree with
`git show experiments:boards/tangnano20k/gpu/scene/builtin/README.md`.

## Where to find each experiment

Paths in this table are relative to `boards/tangnano20k/` on the archive branch.

| Archive path | What it preserves |
| --- | --- |
| `rv32imac/` | Original 27/54 MHz board, cycle counters, SDRAM diagnostics, radio firmware and measurements |
| `rv32imac/wcet/` | Baseline timing manifests, generated with `fpr sol project.sol manifest` and checked by `tests/rv32imac/wcet_manifest.py` |
| `rv32imac/improved-split/` | Separate CPU and SDRAM clocks, classifier, cache experiments and phase sweeps |
| `rv32imac/improved-lines/` | Four-word lines, buffered stores and memory checks |
| `gpu/` and `gpu/boxes/` | Early vector MACs, dual and quad rasterizers, texture lanes, box rendering and queue comparisons |
| `gpu/scene/` | STL loading, HDMI, scalar and pipelined renderers, split clocks, 72/36 MHz repack and the original client |
| `gpu/scene/builtin/` | The 54 MHz streaming renderer, on-board camera sweeps, timings, CRCs and validation procedures |
| `gpu/scene/{landscapes,harbor,terra2}.py` | Forest, village, mountain, harbor complexity sweep and Terra II Blackpine scene generators |

The WCET manifests describe the original single-master memory system.
Spectre-MPU has a different CPU pipeline and shared SDRAM. Re-derive
bounds before using it for admission decisions. FP-RISC's separate
`tests/wcet/board.sol` reproducer still pins HDL commit `c611f76`.

## What the measurements mean

The archived `stream54` notes report these physical Tang Nano 20K runs
at 1024×600, with a 59.363 Hz display and 54 MHz logic and SDRAM.

* Harbor detail 47 sustained one refresh per frame with 3,488 input
  triangles. Detail 76 reached 31.53 FPS with 5,055 triangles, the pack
  limit for that layout. Triangle coverage and bin occupancy also matter.
* The default Blackpine stand-in used 2,548 triangles and maintained
  59.363 FPS for two ordered laps and one shuffled lap. It excluded game
  logic, HUD, weather and combat animation.

These measurements belong to the archived firmware and FPGA image.
[The MPU verification record](../boards/tangnano20k/spectre-mpu/README.md#verification)
covers simulation and routing separately.

## Main tree

[Assemble Spectre-32](../boards/tangnano20k/spectre32/README.md) for the
serial and SD boot system or [Spectre-MPU](../boards/tangnano20k/spectre-mpu/README.md)
for HDMI and graphics. Their build scripts are self-contained entry points.
Shared clock and memory logic lives in [components/tangnano20k](../components/tangnano20k/README.md).
The MPU host client and castle fixture live in `tools/spectre-mpu/`,
and simulation fixtures live in `tests/spectre32/` and `tests/spectre-mpu/`.
The public Arty S7 and Tang Nano board imports remain available. Introductory
demo wiring lives with the examples in `examples/tangnano20k/`.
