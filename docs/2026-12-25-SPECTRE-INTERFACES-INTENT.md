# Named configurations and hardware interfaces for Spectre-MPU

Intent document for hdl at `1f816c7`, 25 December 2026. The changes below are proposed.

## What should be easy

A board author should be able to see which SDRAM clients are enabled and follow a tile from producer to consumer in one place. Adding a field to a bus should either connect it everywhere or give a diagnostic that names the endpoint and field.

Today [system.fpr](../boards/tangnano20k/spectre-mpu/system.fpr) calls `Ram.timedController True True 2 True True mhz`. Some pin lists already follow the wire list. [Structural RTLIL](../src/structural.fpr) also connects matching graph ports automatically. Those are useful foundations, but the positional switches obscure intent and matching names alone cannot establish width or direction.

## First change

- Give the [SDRAM controller](../components/tangnano20k/sdram.fpr) a configuration record with geometry, cache fills, scale, video, pipelining and clock frequency. Keep the existing entry points as adapters. A board selects a profile and overrides named fields.
- Describe tile transfer and scanline fetch relative to one endpoint. For example, the memory consumes a 14-bit tile address and returns a five-bit column. Derive wire declarations and the scanout pin list from the same description. Check these fields against the actual memory graph.
- Keep renamed pins, constants, slices and foreign Verilog explicit. A graph check cannot verify a handwritten Verilog declaration. Check that boundary separately during integration.

## Evidence to require

Compare emitted RTLIL before and after with the same ROM at 54 and 72 MHz. Exercise a wrong width, swapped direction, duplicate name and missing port. Preserve the existing arbiter, display and CPU simulations. A route or physical qualification needs its own evidence.

## Later decisions

Should a connection own its clock domain or inherit it from each endpoint? Require an explicit crossing for asynchronous links. Decide how to represent shared consumers before enforcing one driver across the whole design. Only then consider deriving decode, interrupt assignments, firmware constants and documentation from a common SoC description.
