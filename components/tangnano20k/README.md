# Tang Nano 20K shared hardware

Both Spectre boards use the PLL, reset, ROM helpers and SDRAM controller here.

## Source attribution

The earlier Verilog implementation used for the baseline came from simple-risc revision
`3afa0d53eb654aabfe893bed766e4c0b579292a2`. The original controller is
nand2mario/sdram-tang-nano-20k (918ae4143eed676d29b706df6ec7ebcb61e257c1).
The controller's Apache 2.0 license is in `sdram/LICENSE`. The original simple-risc
word adapter and PLL (`memory.v` and `pll.v`) are GPL-3.0-only, with the
license in `sdram/LICENSE-GPL-3.0`. Embedded-memory pad assignments
follow the GW2AR-18 table in [Apicula](https://github.com/YosysHQ/apicula/blob/master/doc/sdram.md).
