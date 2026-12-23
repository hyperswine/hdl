# HDL release notes

## Unreleased · 24 December 2026

The [project manifest](fpr.toml) and [public module](hdl.fpr) both report
**0.1.1**. This is a source snapshot at [`ffdfda2`](https://github.com/hyperswine/hdl/commit/ffdfda2).
There is no corresponding GitHub release. Pin the commit when reproducing
a board build, since the bundle version has stayed the same through several changes.

### Updating a checkout

The host project now requires **exactly FP-RISC 0.24.0**. Run these from
the repository root to check the library without programming a board.

```sh
fprmeta install 0.24.0
fpr --version
fpr run -- test
```

`fpr run -- verify` also checks generated Verilog with Icarus Verilog and
Yosys when installed. For the Spectre-MPU boot ROM and scene monitor,
use the separate firmware compiler revision in [fprisc.lock](fprisc.lock).
The [firmware setup](tools/fprisc-pin.sh) prepares that checkout.

### Library and synthesis

- [Registers](README.md#composing-stateful-components) expose a current
  signal and a separate next-state definition. Clock domains describe the
  clock, edge, reset and enable for each register.
- `H.emitRtlil` sends a circuit directly to Yosys. The existing Verilog,
  JSON netlist and VCD outputs remain available. See the
  [RTLIL emitter](src/rtlil.fpr) and [efficiency review](docs/2026-12-15-EFFICIENCY-REVIEW.md).
- The experimental [GW2A-18C place-and-route tool](tools/pnr/pnr.py)
  offers standalone, hybrid and nextpnr flows. The standalone path packs
  and places logic, then routes it with PathFinder. The latest placement
  change keeps incompatible slice controls apart. See the
  [placement tests](tools/pnr/test_placer.py) for the constraints.

### Board changes

| Target | What changed |
| --- | --- |
| [Spectre-32](boards/tangnano20k/spectre32/README.md) | The smaller Tang Nano 20K system combines RV32IMAC with serial and SD boot, GPIO, PWM and I2S. |
| [Spectre-MPU](boards/tangnano20k/spectre-mpu/README.md) | SD boot, QOS graphics streams and an 8 KiB shared instruction and data cache join the tile GPU and 1024×600 HDMI output. |
| [Arty S7-50](README.md#run-on-the-arty-s7-50) | The Sol workflow supports building, loading and checking designs. The board check reloads a blank image on completion. |

The [22 December board measurement](boards/tangnano20k/spectre-mpu/README.md#qos-profile-with-the-cache-2026-12-22)
reports a **2.4× speedup** for the QOS desktop with the cache and no scan
misses. This result applies to that workload and board configuration.

### Earlier milestones

| Date | Change |
| --- | --- |
| 21 December | The [experiment archive](docs/2026-12-21-EXPERIMENTS.md) preserved the older Tang Nano graphics demos and measurements. |
| 2 December | [Direct RTLIL output](https://github.com/hyperswine/hdl/commit/894274b) and [clock domains](https://github.com/hyperswine/hdl/commit/a94ffcc) landed. |
| 1 December | [Bundle 0.1.1](https://github.com/hyperswine/hdl/commit/0c0f307) introduced compositional registers and Tang Nano demos. |
