# Tang Nano 20K USB-UART stops responding while JTAG works

The onboard Sipeed debugger can still enumerate, identify the FPGA and
program SRAM while the macOS serial port opens but returns **zero bytes**.
Check this before treating silence as a CPU, PLL or SDRAM failure.

## Keep the serial port open while the FPGA transmits

The [SimpleRisc board experiments](https://github.com/hyperswine/simple-risc/blob/e492387866bce01202ddeba63cf5c5c4f528c211/boards/tangnano20k/README.md#known-issue-the-usb-uart-bridge-stops-working)
reproduced the failure by closing and reopening the port during continuous
output. Keeping one descriptor open worked even while changing baud or
flushing buffers. The specific failure inside the debugger remains unknown.

* Use one client process for the entire sweep. If possible, open the port
  with TX idle and load the transmitting image while the port stays open.
* End transmission and let pending output drain before closing. A protocol
  reset is application-specific. SimpleRisc uses Ctrl-C. The scene monitor
  treats `Q` as a return to a ROM that periodically prints a banner.
  Jumping back to that ROM does **not** silence the transmitter.
* After an interrupted dump or runaway firmware, use JTAG to load a silent
  SRAM design before closing or reopening the port. This reduces the chance
  of triggering the problem. It cannot reliably recover an already stuck
  bridge. See the [single-session scene workflow](gpu/scene/README.md#multicycle-cpu-with-a-21-clock-split).
* For long sweeps, consider a separate USB-UART adapter on spare pins
  with matching constraints.

## Diagnosis and recovery

1. Check the board serial with `openFPGALoader --scan-usb` and use
   `openFPGALoader -b tangnano20k --ftdi-serial "$serial" --detect`.
   Check that no other process owns the UART. The board used here has
   serial 2025030317 and UART `/dev/cu.usbserial-20250303171`.
2. With a single port session at 115200 8N1, load the previously verified
   [27 MHz greeter](../../examples/uart_hello_tn20k.fpr) into SRAM.
   Expect a greeting roughly every 1.2 seconds. If it works, investigate
   the candidate design and baud settings. If even this is silent, stop
   using UART timeouts to rank builds. Load the silent design before closing.
3. When convenient, unplug and reconnect USB, leaving the card in place.
   A power cycle discards the SRAM image and reloads flash. Check the
   serial and greeter again, then rerun the workload. SimpleRisc reports
   recovery after a physical reconnect.

On 2026-12-21 during the castle clock trials, a previously responsive
72/36 MHz image went silent. Reapplying baud and flow settings, resetting
the UART channel, resetting the matched USB device and reloading SRAM
did not restore output. The debugger re-enumerated and JTAG still worked.
With a silent image before and after the greeter in one session, the host
received zero bytes over five seconds. This matches the SimpleRisc symptoms.
After the board owner disconnected and reconnected USB, the same 27 MHz
greeter returned five complete greetings (125 bytes) in five seconds.
The board still enumerated as 2025030317. This confirms recovery on this
board. The exact trigger during the castle trials remains uncertain.
