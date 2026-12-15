# Improved RV32IMAC with buffered stores and four-word lines

This opt-in experiment keeps the non-pipelined core and splits the CPU and
cache (63 MHz) from SDRAM (48 MHz). The single-word comparison is in
`../improved-split`. Both targets share the same UART ROM and host.

## Build, simulate and run

From the hdl root, with the Tang Nano toolchain plus Icarus Verilog on PATH

```sh
target=boards/tangnano20k/rv32imac/improved-lines
sh "$target/build.sh" 12 14
sh "$target/test.sh"
openFPGALoader -b tangnano20k build/improved-lines/default/bench.fs
python3 "$target/../improved-split/host.py" --test "$PORT" "$IMAGE"
```

Set PORT to the board UART and IMAGE to a flat, word-padded static image
linked at 0x80000000 using the benchmark UART API. The host waits for an
FPR EXIT line. Omit IMAGE to run just the destructive 8 MiB SDRAM test.
Reload SRAM first for every independent run. This target uses pin 70 for RX
at 115200 8N1, holds the radio in reset and turns off the LEDs.

The phase tool patches the memory PLL after routing, keeping placement fixed.
Use default/bench.fs (phase step 13, 292.5 degrees). The intermediate
routed.json still has the original 225 degree setting. Extra numeric
arguments to build.sh also generate pN.fs for steps 0..15 in 22.5 degree
increments. Verify the memory patterns and workload on every new route.

## Memory semantics

* cache.v holds two ways of 2048 lines. Each contains four 32-bit words,
  a valid bit and an eight-bit tag. A miss refills one aligned 16-byte line.
  A global alternating victim bit breaks ties between two valid ways.
* burst.fpr sets mode 0x222, sequential burst length four, CAS 2 and single
  writes. It captures four consecutive words per read. The ROM test bypasses
  cache allocation and selects one word from each burst.
* bridge.v holds one posted write in its request register until the memory
  domain acknowledges it. The CPU can retire the store and use cached data
  meanwhile. Matching lines are updated with byte masks on acceptance.
  A store miss does not allocate. A subsequent miss, store or UART access
  waits for the outstanding write. Bypass stores invalidate matching lines.
* The toggle handshake crosses each way through two synchronizer stages.
  The bundled payload stays registered until acknowledged. Reset discards
  pending work. This is a single-master benchmark without DMA, interrupts
  or a general-purpose coherence or fence implementation.
* test.sv runs the actual controller, bridge and cache with a behavioral
  SDRAM model. It checks spatial hits, masked forwarding before write drain,
  set conflicts, bypass invalidation and a randomized reference memory.
  The model checks digital behavior only. It cannot certify pin timing.

## Board evidence, 2026-12-15

On the test Tang Nano 20K the 63/48 MHz build used 5,203 LUT4s, 1,365
flip-flops, four multipliers and 35 block RAMs. The default SRAM image
SHA-256 was b16f35c7a821ed701f11de0238534a7d6338a9ab07d141525e9b08df53d6fcc4.
The 512/128 FP-RISC classifier retired 197,616,247 instructions in about
1.493 billion cycles, or 0.1323 IPC and 8.34 MIPS. Training/test digests
were 354774 and 434626. The earlier 63/48 single-word direct-response
experiment took 1.666 billion cycles. That comparison includes a change
to registered responses, so it measures the complete system.

The original single-word phase failed address-dependent patterns in an
84/48 burst trial. Moving to 292.5 degrees fixed those memory checks, but
84 MHz classifier trials still timed out even on routes meeting internal
timing estimates. A 72 MHz trial also stalled. The physical cause is open.
