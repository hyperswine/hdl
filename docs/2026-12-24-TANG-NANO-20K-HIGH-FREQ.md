# Tang Nano 20K High-Frequency (80–100 MHz) Reliability Analysis

Status: Investigation Notes  
Date: 2026-12-24  
Target: Tang Nano 20K (`GW2AR-LV18QN88C8/I7`, family `GW2A-18C`)  
Applies to: `spectre-mpu`, `spectre32`, and shared `components/tangnano20k/`

## Symptom

Spectre cores run reliably on Tang Nano 20K hardware at **54 MHz** and **72 MHz**, but become unreliable at **80–100 MHz** even when `nextpnr-himbaechel` static timing analysis (STA) reports 87–99 MHz Fmax. On `spectre-mpu` (2026-12-24 trial), two 81 MHz routes passed internal timing yet failed on the board; reclocking the 72 MHz placement to 81 MHz passed memory checks and loaded the kernel before stalling prior to the desktop.

## Root Causes

### 1. External SDRAM I/O timing is invisible to `nextpnr-himbaechel`

`build.sh` passes only `--freq $mhz` to `nextpnr-himbaechel`. That constrains internal FF-to-FF setup only; it does not model SiP SDRAM `tAC`/`tOH`/`tIS`/`tIH`, pad-to-fabric skew, or hold timing.

- **Fabric FFs instead of IOB registers across both die edges**: `IO_sdram_dq[31:0]` and `O_sdram_addr[10:0]` span both sides of the chip (`IOL3`–`IOL39` and `IOR3`–`IOR44` in `pins.cst`). Because `command`, `address`, `bank`, `mask`, `payload`, `drive`, and `result` in `components/tangnano20k/sdram.fpr` are regular fabric FFs rather than IOB registers, routing delay and bit-to-bit skew across 32 DQ pins eat 3–6 ns and shift with every seed.
- **Unregistered `dq_in` fanout (`spectre-mpu`)**: `IO_sdram_dq` feeds both `sdram.fpr` (`read_result`) and `wide_scanout.v` (`lines[{line_row[0], line_col}] <= dq_in`) directly, giving CPU reads and video scanout different arrival times.
- **CL=2 with fixed 225° clock phase (`PSDA_SEL = "1010"`)**: `sdram.fpr` hardcodes CAS Latency 2 (`setMode` writes `11'd32`) and samples `dq_in` 3 core clocks after registering `READ`. With `O_sdram_clk` delayed by 225° (`0.625 T`), both the read window (`1.375 T - t_clk_out - tAC - t_in`) and command/write window (`0.625 T + t_clk_out - tIS`) have ample margin at 54–72 MHz (`T = 18.5–13.9 ns`) but collapse at 81–100 MHz (`T = 12.3–10.0 ns`), especially during back-to-back burst reads.
- **Unconstrained SDRAM pin drive/slew**: `pins.cst` specifies `IO_TYPE=LVCMOS33` on SDRAM pins without explicit `DRIVE` or `SLEW_RATE`.

### 2. `rPLL` runs its PFD at the 3 MHz floor

In `components/tangnano20k/platform.fpr`, `pllIdiv = 8` divides the 27 MHz crystal down to a **3.0 MHz PFD** for every frequency (`FBDIV_SEL = 23` at 72 MHz, `26` at 81 MHz). Sitting at the minimum PFD limit forces a large loop multiplier and increases cycle-to-cycle jitter, which `nextpnr` does not subtract as clock uncertainty.

Note on the earlier 72 MHz trial (`ODIV_SEL = 12` producing no boot banner): Gowin `rPLL` only supports `ODIV_SEL` values in `{2, 4, 8, 16, 32, 48, 64, 80, 96, 112, 128}`; `12` is not a legal hardware divider.

### 3. `nextpnr-himbaechel` / Apicula timing model optimism

Project Apicula's reverse-engineered Gowin timing model is typically **10–20% optimistic** relative to Gowin EDA signoff STA—especially on BSRAM read-to-LUT paths and `MULT18X18` DSP chains—and omits clock uncertainty, hold checks, and voltage-droop derating. With `spectre-mpu` using 44/46 BSRAMs and 13–45 `MULT18X18`s, an estimated 90 MHz in `nextpnr` corresponds to roughly 72–80 MHz of real silicon headroom under full desktop + HDMI + 32-bit SDRAM load.

### 4. Hardcoded `scale = 2` SDRAM cycle counts above 72 MHz

`spectre-mpu/system.fpr` passes `scale = 2` to `Ram.timedController`, fixing `tRCD` at 2 cycles (27.8 ns at 72 MHz, 24.7 ns at 81 MHz, 20.0 ns at 100 MHz). Above ~85–90 MHz, `tRCD` and `tRP` should scale from nanoseconds rather than `scale`.

## Diagnostic Plan

1. **Isolate fabric vs. SDRAM**: Run a BSRAM-only workload (`boot_rom` + `fast_ram`, no SDRAM accesses) at 81–90 MHz. If it passes cleanly, the bottleneck is SDRAM I/O; if it fails, the ceiling is internal BSRAM/LUT Fmax or PLL jitter.
2. **Raise `rPLL` PFD frequency**:
   - 72 MHz: `IDIV_SEL = 2`, `FBDIV_SEL = 7`, `ODIV_SEL = 8` (9 MHz PFD, 576 MHz VCO)
   - 81 MHz: `IDIV_SEL = 0`, `FBDIV_SEL = 2`, `ODIV_SEL = 8` (27 MHz PFD, 648 MHz VCO)
   - 90 MHz: `IDIV_SEL = 2`, `FBDIV_SEL = 9`, `ODIV_SEL = 8` (9 MHz PFD, 720 MHz VCO)
3. **Switch to CL=3 and sweep `PSDA_SEL`**: Set `setMode` to `11'd48` (CL=3), shift `capture` and `sample` in `sdram.fpr` by +1 cycle, and test `PSDA_SEL` across `180°` (`"1000"`), `225°` (`"1010"`), and `270°` (`"1100"`).
4. **Calibrate STA once against Gowin EDA**: Run one routed netlist through Gowin EDA's timing analyzer to measure the exact Apicula-to-Gowin Fmax derating factor for BSRAM/DSP paths.

## Further Mitigations (SDRAM, Internal Fmax, P&R, Power)

### SDRAM I/O & Clocking
- **Register `dq_in` once at the top level** before fanning out to `sdram.fpr` and `wide_scanout.v` so both consumers see one captured word instead of racing on raw pad routing.
- **Duplicate `dq_drive` across left/right I/O banks** (e.g., separate registers for `IOL` and `IOR` byte lanes) to cut high-fanout tri-state enable skew across the 32 `IOBUF`s.
- **Lock SDRAM boundary registers near or inside IOBs**: Pin `command`, `address`, `bank`, `mask`, `payload`, `drive`, and `dq_in` capture registers to IOB/adjacent slices (via Gowin IOLOGIC primitives or explicit BEL constraints in `tools/pnr/placer.py`) to eliminate seed-dependent skew.
- **Compute `tRCD`, `tRP`, and `tRFC` from `mhz`** (`ceil(ns * mhz / 1000)`) instead of tying them to `scale`.
- **Tune `pins.cst` drive/slew**: Start with `DRIVE=8` (and optionally `SLEW_RATE=FAST`) on SDRAM pins; avoid jumping straight to `DRIVE=16/24` on all 32 DQ pins at once to keep simultaneous switching noise (SSN) down.
- **Decouple core and SDRAM clocks (if needed)**: Keep SDRAM at a known-good frequency (e.g., 72 MHz) behind a small async FIFO/handshake while pushing the CPU/GPU clock higher, or source a lower-jitter clock from the onboard MS5351 clock generator.

### Internal Fabric, BSRAM & DSP Fmax
- **Use internal `MULT18X18` output registers in `gpu/scene_mul.v`**: `scene_mul.v` currently ties `.CLK(1'b0)` and registers `p <= product` in fabric FFs. Enabling the DSP's internal `OUT_REG` (`.CLK(clk)`, `.CE(1'b1)`) keeps the same 1-cycle latency, removes the DSP-to-fabric routing hop, and frees 36 FFs per multiplier (468 FFs in QOS, 1,620 FFs in world-space).
- **Pipeline BSRAM read-to-mux paths**: Unregistered `GW2A-18C` BSRAM reads (`READ_MODE = 0`) have long `CLK -> DO` delays. Enabling `OREG` (`READ_MODE = 1`) or adding a pipeline stage after wide BSRAM read muxes (`cache`, `fast_ram`, `wide_scanout`) recovers 2–3 ns of real silicon slack where Apicula is most optimistic.
- **Derate custom P&R STA**: In `tools/pnr/`, apply a ~15–20% timing derate plus ~0.5 ns clock uncertainty so custom placement/routing targets real silicon margin rather than nominal Apicula numbers, and cluster BSRAMs next to their owning consumers.

### Power Integrity & CDC
- **Gate idle BSRAM clock enables (`CE`)**: With 44/46 BSRAMs active alongside HDMI LVDS and 32-bit 3.3 V SDRAM, gating `CE` when a memory isn't accessed reduces dynamic current and core rail droop on the Tang Nano 20K's small regulators. Verify clean 5 V USB power (direct port, short cable) when testing above 72 MHz.
- **Harden `target` CDC in `wide_scanout.v`**: `target_d <= target; target_q <= target_d` synchronizes a 2-bit bus across `clk -> pix` without Gray coding or a toggle handshake; converting it to Gray code or a toggle-qualified latch prevents rare page-flip glitches across arbitrary clock ratios.
