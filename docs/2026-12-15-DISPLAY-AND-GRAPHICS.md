# A display, graphics hardware and games on fpgalora: intent

Date: 15 December 2026.

Status: intent only. Nothing here is built, simulated or measured. Figures
marked *estimate* are worked by hand from datasheet values as remembered,
not rechecked; check them against the datasheets before relying on them.
The board itself (`docs/fpgalora.md`) has not been built either.

The question: could `fpgalora` drive a small screen well enough for a
responsive UI and simple games, using the pipelined RV32IM core that met
timing on the Tang Nano 20K (81 MHz, IPC 0.380, 30.8 MIPS), with the rest of
the FPGA as helper hardware? And could its radio carry keyboard and mouse
input fast enough?

## 1. The screen and its link

| | SPI | 8080 parallel |
| --- | --- | --- |
| Pins | 5-6 (SCK, MOSI, CS, DC, RESET, backlight) | 12-21 (8 or 16 data, WR, RD, CS, DC, RESET) |
| Speed | 10-60 MHz clock, by controller | several times SPI |
| Typical panels | SSD1306 128x64 mono, SSD1351 128x128 colour OLED, ST7789 240x240 / 320x240 | 320x240 and larger |

**Choice: SPI**, to a 128x128 SSD1351 or a 240x240 / 320x240 ST7789.
Bandwidth for a full frame at 16 bits a pixel and 30 frames a second:
128x128 needs about 16 Mbit/s, 240x240 about 55 Mbit/s, 320x240 about
37 Mbit/s at 30 fps. The ST7789 accepts an SPI clock of about 60 MHz
(*estimate*).

MIPI DSI is out: as far as is known the GW2AR has no MIPI hard block, and
emulating one is a project of its own.

**The panel keeps the frame.** These controllers hold the whole picture in
their own memory and accept a window (a column range and a row range)
followed by just its pixels. So the FPGA needs no frame buffer, and only
changed rectangles cross the link. A full-screen change costs about
20-30 ms on the link (*estimate*); a button or a line of text well under a
millisecond.

## 2. What would change on the board

Without any change, an SPI module can be wired to any six socket pins plus
3V3 and GND on J4; the socket pins are plain 3.3 V FPGA pins. Jumper wires
are fine to a few tens of MHz.

A dedicated connector, in `src/designs/fpgalora.fpr`:

1. A connector part: a 1x8 2.54 mm socket for a module (VCC, GND, SCK, MOSI,
   CS, DC, RESET, backlight), or a 0.5 mm FPC socket for a bare panel.
2. Take 6-7 pins out of `topPins` / `rightPins` / `bottomPins` and add nets
   from them to the connector; pick pins near the connector's edge.
3. An `at` entry, a reroute and the usual checks.
4. Its LCSC number for the BOM, and its rotation checked in JLCPCB's
   preview and recorded in `src/fab/rotations.fpr`.
5. **TE (tearing effect):** wire the ST7789's TE output to a spare FPGA
   pin, so updates can wait for the panel's refresh (section 5). Cheap
   modules often leave TE off their header; it is a reason to prefer the
   FPC connector or a module that brings it out.
6. A pull-up on RESET, so the panel is not reset while the FPGA loads and
   its pins float.

Power: a module draws about 10-40 mA from 3V3 (*estimate*), within U3's
budget (`docs/fpgalora.md`). A bare OLED panel also needs its pixel supply,
7-15 V, from the controller's booster circuit (a few capacitors, sometimes
an inductor and diode, from its reference design); modules have this
built in.

## 3. Compute: why the CPU alone is not enough

320x240 at 30 fps is about 2.3 million pixels a second. At 30.8 MIPS that
leaves about 13 instructions a pixel before any program logic. A tight
fill or copy is 3-5 instructions a pixel; blending, transparency, glyph
drawing or anything per pixel in FP-RISC (calls, allocations, boxed values)
is well over 13. A 16-bit frame is 150 KB, more than the GW2AR-18's
block RAM (about 100 KB in all, *estimate*), so a frame buffer would live
in the in-package SDRAM (48 MHz behind the core's 64 KiB cache) and compete
with the program.

So: a full software redraw every frame does not fit; partial updates do,
with room; and the pixels themselves belong in hardware.

A fallback for full software drawing: draw at 160x120 and let the streamer
double each pixel. That is 4x fewer pixels (about 52 instructions each),
and the frame (38 KB at 16 bits, 19 KB at 8) fits in block RAM.

## 4. Graphics hardware beside the core

```
actors --messages--> display actor (CPU) --commands--> [command FIFO, BSRAM]
                                                            |
                          +---------------------------------+------------+
                          v                                              v
            2D engine: fill, glyph, blit, blend                DMA: SDRAM <-> BSRAM
                          |
                 [strip buffers, BSRAM, x2]
                          |
                  SPI streamer --> panel (window, pixels)
```

- **The CPU.** One display actor owns the screen. Other actors send it
  messages ("label 3 now reads X"); it turns them into commands of a few
  words each, written to a FIFO: about 10-30 instructions a command
  whatever the rectangle's size. A completion flag or interrupt reports a
  finished batch. The core stays free for the other actors.
- **The 2D engine**, commands in order of payoff for a UI:
  1. fill a rectangle with a colour;
  2. glyph expansion: 1-bit font bitmaps to two-colour pixels (an 8x16
     ASCII font is 2 KB of block RAM). Text is most of a UI;
  3. blit an image from SDRAM or block RAM with a transparent colour key
     (icons, sprites);
  4. alpha blend, on the DSP multipliers (a few multiplies a channel, one
     pixel a clock): anti-aliased text, shadows, fades;
  5. later: lines, gradients, scaling.
- **Strip buffers.** The engine draws into a strip, for example 240x16
  pixels (7.5 KB), while the streamer sends the previous one. Two strips
  reach any screen size without a frame buffer.
- **DMA** fetches images from SDRAM into block RAM ahead of the engine,
  through an arbiter that gives the CPU's cache misses priority.
- **The SPI streamer** sends window commands and pixels, and can wait for
  TE.

Throughput: at one pixel a clock and 48 MHz the engine makes about
48 Mpixel/s, 15-20x what the link carries (*estimate*). The link is the
limit; the CPU's cost is per command, not per pixel.

Size, against a GW2AR-18 of about 20,000 LUT4, 46 x 18 Kbit block RAMs and
48 multipliers (*from memory; check Gowin's datasheet*); all *estimates*:

| Block | LUTs | Block RAMs | Multipliers |
| --- | --- | --- | --- |
| SPI streamer and panel commands | a few hundred | - | - |
| Command FIFO | small | 1 | - |
| Fill, glyph and blit engine | 1,000-2,500 | 1-2 (font) | - |
| Alpha blend | a few hundred | - | 3-6 |
| Strip buffers (x2) | - | 4-8 | - |
| DMA and SDRAM arbiter | 500-1,000 | - | - |

Under a third of the chip in logic. The open check is the core's own
footprint and its caches' block RAM, from its synthesis report.

## 5. Games: a tile-based top-down RPG

Mostly static tiles with a few moving things suits partial updates. A
frame redraws the tiles under each sprite's old place, the sprites at
their new places, and any animated tiles: perhaps 6-20 tiles of 16x16,
1,500-5,000 pixels, a few milliseconds on the link. Tiles are pre-drawn
and held in block RAM or SDRAM; the map is a grid of tile numbers; the CPU
sends "redraw tile (x, y)" and "sprite n at (x, y)".

Frame rate:

| Rate | Feel |
| --- | --- |
| 8-12 fps | fine for walk cycles, grid-step and turn-based movement |
| 15-20 fps | smooth enough for free movement at walking pace |
| 30 fps | comfortable; reachable for everything but constant full scrolling |

What is felt is input latency more than frame rate: read input every frame
and show its effect on the next one, and 15 fps (about 66 ms at most)
still feels responsive.

Scrolling is the hard case, since every pixel changes. Choices, best first
for this hardware:

1. flip-screen rooms: leaving a room redraws the next once (about 25 ms);
2. tile-step scrolling: jump 16 pixels near the edge, one full redraw per
   step;
3. the ST7789's own vertical scroll (its scroll start address): send only
   the newly exposed rows. Vertical only;
4. smooth scrolling every frame: full redraws, about 25-35 fps at 320x240
   by the link, with no headroom.

A mix fits: flip-screen or tile-step outdoors, single screens indoors.

Tearing: SPI panels refresh on their own clock, so a sprite can be half
drawn as the refresh passes. Waiting on TE (section 2) before sending a
frame's updates avoids it for small updates.

Game logic is light. At 20 fps the core has about 1.5 million instructions
a frame for collisions, NPCs and actors, even with FP-RISC's allocation
overhead.

## 6. Keyboard and mouse over the SX1262

Airtime of an 8-byte packet, from Semtech's airtime formula by hand
(*estimate*):

| Mode | Airtime | Under 50 ms |
| --- | --- | --- |
| LoRa SF12, 125 kHz | about 1 s | no |
| LoRa SF9, 125 kHz | about 140 ms | no |
| LoRa SF7, 125 kHz | about 36 ms | only just, no retry |
| LoRa SF7, 500 kHz | about 9 ms | yes |
| LoRa SF5, 500 kHz | about 3 ms | yes |
| GFSK 250 kbit/s | under 1 ms | yes |

Across a room or a house, use SF5-SF7 at 500 kHz or GFSK. The FPGA adds
microseconds (SPI load, switch to transmit under a millisecond); batching
reports every 10 ms adds up to 10 ms; a retry doubles a packet's delay.
Aim for under about 20 ms, not 50: 50 ms is noticeable on a mouse.
Wireless gaming mice manage 1-8 ms, ordinary Bluetooth mice about 7-15 ms.

The other end needs another SX1262. If it must appear to a computer as a
keyboard and mouse, it needs a USB device that can act as one (a small
microcontroller); fpgalora's USB chip offers only JTAG and a serial port.

Regulation: the board is matched for 915 MHz. US rules there limit dwell
time per channel, not total airtime, so mouse traffic fits; EU 868 MHz
bands mostly allow 1% duty cycle, which constant mouse traffic would
break. No emission has been measured (`docs/fpgalora.md`).

## Order of work

1. Board: the display connector with TE and a RESET pull-up (section 2).
2. Hardware, each step usable on its own: SPI streamer, command FIFO and
   fill; then glyph expansion; then blit and DMA; then alpha on the DSPs.
3. Software: a display actor in FP-RISC that turns UI messages into
   commands and tracks changed rectangles.
4. A tile and sprite layer on the same engine, and a flip-screen demo.
5. Measure: link time per full and partial update, engine pixel rate,
   CPU instructions per command, logic and block RAM used.

## Open questions

- The core's own LUT and block RAM use on the GW2AR-18, which decides how
  much of the engine fits.
- Whether the in-package SDRAM's bandwidth, shared with the core's cache,
  is enough for blits from SDRAM, or whether assets must sit in block RAM.
- Which panel: 240x240 (less to send, square) or 320x240, and whether it
  brings TE out.
- How the display actor and the FIFO meet: a memory-mapped device the
  actor owns, and how completion is signalled to it.
