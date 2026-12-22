# Custom Place & Route Intent (`GW2AR-LV18QN88C8/I7`)

Status: Proposed  
Date: 2026-12-23  
Target: Tang Nano 20K (`GW2AR-LV18QN88C8/I7`, family `GW2A-18C`)  
Current baseline: `boards/tangnano20k/spectre-mpu/build.sh`

## Goal

Own placement and routing for `GW2A-18C` in `hdl` so floorplanning, DSP/BSRAM locality, and SDRAM/HDMI congestion are driven directly from the typed circuit IR, while keeping `gowin_pack` and `openFPGALoader` as the bitstream packer and hardware programmer.

## Why Now

The current `spectre-mpu` build (`boards/tangnano20k/spectre-mpu/build.sh`) runs:

1. `fpr run system.fpr >board.il` and `fpr run core.fpr >cpu.il`
2. `yosys` with `synth_gowin -nodsp -top top -json mapped.json` (asserting 3 `OSER10`, 4 `TLVDS_OBUF`, and 45 or 13 `MULT18X18`)
3. `nextpnr-himbaechel --seed 3 --placer-heap-timingweight 20 --placer-heap-critexp 3 --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=pins.cst --freq 54 --json mapped.json --write routed.json --report timing.json`
4. `gowin_pack -d GW2A-18C -o scene.fs routed.json`

That leaves two structural gaps:

- Primitive boundaries (`$mem_v2`, `tribuf`, `MULT18X18`, `OSER10`, `TLVDS_OBUF`, and submodule instances) cross an untyped string seam in `src/structural.fpr`, so downstream passes cannot reason about port widths, byte lanes, or clock domains.
- `nextpnr-himbaechel` treats the flattened netlist as an opaque sea of cells, requiring brittle seed tuning (`--seed 3 --placer-heap-timingweight 20 --placer-heap-critexp 3`) around known bottlenecks (45/48 `MULT18X18` DSPs, 38/46 BSRAMs, and HDMI + `tile_req` contention around 54 MHz).

## Non-Goals

- Replacing `gowin_pack` (Apicula already encodes the proprietary Gowin `.fs` bitstream format cleanly).
- Replacing `openFPGALoader`.
- Supporting arbitrary non-Gowin FPGA families before `GW2A-18C` is solid.
- Rewriting `yosys` LUT4 synthesis in the initial phases.

## Phased Plan

### Phase 0: Typed Structural Seam (Prerequisite)

Lift first-class structural records into `src/ir.fpr` so every pass sees one canonical checked IR:

- `MemSpec` (ROM, byte-write RAM, word-write RAM, simple dual-port RAM) with explicit address/word/lane widths and read/write clock domains.
- `InstSpec` (submodule graphs and Gowin hard primitives) with typed, directioned `PortBind` entries.
- `PadSpec` (bidirectional I/O `tribuf` boundaries).
- Validation in `src/validate.fpr`: widths, byte-enable lane counts (`wordWidth % 8 == 0`), missing/duplicate names and port bindings, and read/write clock-domain crossings.
- Typed RTLIL emission in `src/rtlil.fpr`, with `src/structural.fpr` delegating to those records while preserving existing helper signatures.

### Phase 1: Domain-Aware Custom Placer (Oracle-Backed)

Keep `nextpnr-himbaechel` as the router and static timing analysis (STA) oracle while owning cell placement:

1. Ingest `mapped.json` (Yosys netlist) plus `pins.cst` and Apicula's `GW2A-18C` tile/BEL coordinate grid.
2. Place hard macros first using domain/hierarchy intent from the IR:
   - Cluster `MULT18X18` DSPs into the exact columns feeding the `stream54` raster/vertex pipeline.
   - Pin BSRAMs (`depth`, `colour`, `atlas`, `fast_ram`, `boot_rom`) next to their owning consumers rather than letting the heap placer scatter them.
   - Keep clock-domain boundaries compact around synchronisers and I/O pads (`OSER10`, `TLVDS_OBUF`, SDRAM DQ).
3. Run timing-driven analytical placement + local simulated-annealing refinement for LUT4/DFF logic around anchored macros.
4. Emit `BEL`/`LOC` placement attributes back into `mapped.json` and run `nextpnr-himbaechel` with `--placer-heap` constrained (routing + STA only).

Exit criteria:

- Zero unroutable placements across `spectre-mpu` (`build` and `qos`).
- Post-route `timing.json` meets or exceeds the 54 MHz baseline (`>= 76.24 MHz` reference ceiling) without manual seed hunting.
- `gowin_pack -d GW2A-18C` packs cleanly and hardware UART/HDMI verification passes.

### Phase 2: PathFinder Router & Basic STA

Replace `nextpnr-himbaechel` routing and emit `routed.json` directly into `gowin_pack`:

1. Load Apicula's `GW2A-18C` routing resource graph (wires, nodes, PIPs, switchboxes, global clock trees).
2. Implement negotiated-congestion routing (PathFinder): iterative Dijkstra/A\* over present + historical congestion costs until overflow reaches zero.
3. Add a lightweight Elmore/LUT-table timing estimator over the routed graph to report critical paths and drive slack-based rip-up/reroute.
4. Emit `routed.json` in the exact schema expected by `gowin_pack -d GW2A-18C`.

Exit criteria:

- `routed.json` passes `gowin_pack` cleanly and matches `nextpnr-himbaechel` pin/BEL legality checks.
- Hardware smoke test boots QOS over UART and drives HDMI output at 54 MHz.
- Clean comparison report against `nextpnr-himbaechel` `timing.json` (Fmax, wirelength, runtime).

### Phase 3 (Optional, Low Priority): Direct Gowin LUT4 Tech-Mapper

Only pursue if Yosys becomes a meaningful bottleneck or hides bugs after Phases 1–2 succeed:

- Map `hdl`'s DAG directly to Gowin `LUT4`/`DFF`/`ALU`/`MUX2_LUT5..8` primitives and `MULT18X18` DSPs, writing `mapped.json` directly from FP-RISC.
