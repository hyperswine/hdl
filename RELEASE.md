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

- **Compositional registers and clock domains.** Previously every register
  assumed a single hardcoded `posedge clk` and synchronous reset, so multi-clock
  designs had no way to catch accidental domain crossings before hardware
  testing. [Registers](README.md#composing-stateful-components) now expose a
  current signal and separate next-state definition, and `H.registerIn` /
  `H.synchronise` attach explicit clock, edge, reset and enable domains so
  `H.validate` rejects un-synchronised crossings (including through clock
  enables or opposite edges) at check time:
  ```fpr
  fast = H.clockDomain "clk_fast" (H.syncReset "rst_fast").
  slow = H.clockDomain "clk_slow" (H.asyncResetLow "rst_slow_n").
  a = H.registerIn fast "a" 4 0.
  b = H.registerIn slow "b" 4 0.
  # Caught by H.validate: "reg b: clocked by clk_slow but reads a register clocked by clk_fast"
  unsafeCrossing = H.elaborateSeq [a.bindNext (H.add a.current (H.constBits 4 1)), b.bindNext a.current] [("b", b.current)].
  ```
- **Direct RTLIL emission (`H.emitRtlil`).** Going through generated Verilog
  added an extra parse/elaborate step in Yosys during board iteration.
  `H.emitRtlil` sends the elaborated, optimised circuit graph straight to Yosys
  while keeping Verilog, JSON netlist and VCD outputs available (see the
  [RTLIL emitter](src/rtlil.fpr) and
  [efficiency review](docs/2026-12-15-EFFICIENCY-REVIEW.md)).
- **GW2A-18C place-and-route slice legality.** In the experimental
  [GW2A-18C place-and-route tool](tools/pnr/pnr.py) (standalone, hybrid and
  nextpnr flows), packing flip-flops with mismatched clock/enable/reset controls
  into the same slice pair—or pinning a LUT whose driven flip-flop sat on a
  carry chain—caused nextpnr to reject or crash on the placed netlist. The
  placer now enforces shared `(CLK, CE, RESET)` per flip-flop pair and leaves
  carry-chain-fed LUTs unpinned ([placement tests](tools/pnr/test_placer.py)):
  ```python
  # Bug fixed in tools/pnr/test_placer.py:
  # Each DFF pair in a slice must share (CLK, CE, RESET), and a LUT feeding
  # an unpinnable carry-chain DFF must be left unpinned so nextpnr does not crash.
  key = (conns["CLK"], conns["CE"], conns["RESET"])
  assert pairs.setdefault((tile, i // 2), key) == key
  ```

### Board changes

| Target | What changed |
| --- | --- |
| [Spectre-32](boards/tangnano20k/spectre32/README.md) | The smaller Tang Nano 20K system combines RV32IMAC with serial and SD boot, GPIO, PWM and I2S. |
| [Spectre-MPU](boards/tangnano20k/spectre-mpu/README.md) | SD boot, QOS graphics streams and an 8 KiB shared instruction and data cache join the tile GPU and 1024×600 HDMI output (QOS fabric now defaults to 72 MHz with a 54 MHz fallback). |
| [Arty S7-50](README.md#run-on-the-arty-s7-50) | The Sol workflow supports building, loading and checking designs. The board check reloads a blank image on completion. |

Uncached SDRAM fetches were the main bottleneck on the Tang Nano 20K QOS
desktop. Adding the 8 KiB direct-mapped shared I/D cache (burst-filling wanted
word first, keeping the top 2 MiB uncached for the GPU) gave a **2.4× speedup**
for unchanged QOS desktop software with no scan misses
([22 December measurement](boards/tangnano20k/spectre-mpu/README.md#qos-profile-with-the-cache-2026-12-22)).
This result applies to that workload and board configuration.

### Earlier milestones

| Date | Change |
| --- | --- |
| 21 December | The [experiment archive](docs/2026-12-21-EXPERIMENTS.md) preserved the older Tang Nano graphics demos and measurements. |
| 2 December | [Direct RTLIL output](https://github.com/hyperswine/hdl/commit/894274b) and [clock domains](https://github.com/hyperswine/hdl/commit/a94ffcc) landed. |
| 1 December | [Bundle 0.1.1](https://github.com/hyperswine/hdl/commit/0c0f307) introduced compositional registers and Tang Nano demos. |
