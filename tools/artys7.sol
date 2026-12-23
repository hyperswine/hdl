#!/usr/bin/env sol
# tools/artys7.sol -- Digilent Arty S7-50 bitstreams, loading and checks.
#
# Toolchain: yosys (OSS CAD Suite) + openXC7 (nextpnr-himbaechel xilinx, Project
# X-Ray's fasm2frames and xc7frames2bit) + openFPGALoader. openXC7 is found in
# $OPENXC7 or ~/Documents/Libs/openxc7, OSS CAD Suite in $OSS_CAD_SUITE,
# ~/Documents/Libs/oss-cad-suite or PATH.
#
# Usage:
#   fpr sol tools/artys7.sol synthesise <example.fpr>  # a boards/artys7 bundle -> build/artys7/<top>.bit
#   fpr sol tools/artys7.sol demo <name>               # a Tang Nano demo, run at 27 MHz -> build/artys7/<name>/<name>.bit
#   fpr sol tools/artys7.sol load <file.bit>           # SRAM (lost at power-off)
#   fpr sol tools/artys7.sol flash <file.bit>          # SPI flash (persistent: the power-on image)
#   fpr sol tools/artys7.sol check <name> <uart> [--keep]  # compare a demo's UART output with software,
#                                                      # then load the blank image (LEDs off) unless --keep
#   fpr sol tools/artys7.sol blank                     # load the blank image into SRAM now
#
# `demo` reuses the Tang Nano demo netlists (examples/tangnano20k/demo.fpr, the
# board examples, the framed fir/ram_checksum tops) unchanged, so the same
# checkers apply. An MMCM turns the 12 MHz oscillator into exactly 27 MHz
# (x63/28), the clock is held until the MMCM locks, the Tang's active-low
# led[3:0] drive the Arty's four LEDs, and uart_tx is the USB-UART (115200).
# `<uart>` is the Arty's second FTDI port, e.g. /dev/cu.usbserial-<serial>1.
# Set ARTY_FTDI_SERIAL to pick the board when other FTDI devices are attached.


C = use "sol/lib/project".
P = use "sol/lib/proc".

part = "xc7s50csga324-1".

getEnv name =
  case C.observe ["/bin/sh", "-c", "printf '%s' \"${name}\""] of
      ProcessResult 0 out _ -> String.trim out
    | _ -> "".

isExec p =
  case C.observe ["/bin/test", "-x", p] of
      ProcessResult 0 _ _ -> True
    | _ -> False.

pickBin : (candidates : List String | measure candidates) -> String -> String .
pickBin candidates fallback = case candidates of
    Nil ->
      (case C.observe ["/usr/bin/which", fallback] of
          ProcessResult 0 out _ -> String.trim out
        | _ -> error "missing required tool '{fallback}' (set OSS_CAD_SUITE / OPENXC7 or add it to PATH)")
  | p :: rest ->
      if isExec p then p else pickBin rest fallback.

home = getEnv "HOME".

orDefault name fallback = case getEnv name of "" -> fallback | v -> v.

ossBin name =
  base = ["{home}/Documents/Libs/oss-cad-suite/bin/{name}", "/opt/homebrew/bin/{name}", "/usr/local/bin/{name}"];
  pickBin (case getEnv "OSS_CAD_SUITE" of "" -> base | s -> "{s}/bin/{name}" :: base) name.

xc7 = orDefault "OPENXC7" "{home}/Documents/Libs/openxc7".
prjxrayDb = "{xc7}/nextpnr-xilinx/xilinx/external/prjxray-db/spartan7".

fprBin = pickBin (case getEnv "FPR" of "" -> [] | s -> [s]) "fpr". # PATH: fpr.toml's pin

# yosys -> nextpnr -> fasm -> frames -> .bit, in `dir`; `reads` loads the design.
bitstream reads top xdc freq dir name =
  json = "{dir}/{name}.json";
  fasm = "{dir}/{name}.fasm";
  frames = "{dir}/{name}.frames";
  bit = "{dir}/{name}.bit";
  _ = C.command [ossBin "yosys", "-q", "-l", "{dir}/yosys.log", "-p",
                 "{reads}; synth_xilinx -flatten -abc9 -nosrl -arch xc7 -top {top}; write_json {json}"];
  _ = C.passed "yosys synth_xilinx {json}";
  _ = C.command ["{xc7}/nextpnr/build/nextpnr-himbaechel", "--device", part, "-o", "xdc={xdc}",
                 "--json", json, "-o", "fasm={fasm}", "--router", "router2", "--freq", freq,
                 "--log", "{dir}/nextpnr.log"];
  _ = C.passed "nextpnr-himbaechel {fasm} ({freq} MHz)";
  _ = C.command ["/usr/bin/env", "PYTHONPATH={xc7}/prjxray", "{xc7}/venv/bin/python", "-W", "ignore",
                 "{xc7}/prjxray/utils/fasm2frames.py", "--part", part, "--db-root", prjxrayDb, fasm, frames];
  _ = C.command ["{xc7}/prjxray/build/tools/xc7frames2bit", "--part_file", "{prjxrayDb}/{part}/part.yaml",
                 "--part_name", part, "--frm_file", frames, "--output_file", bit];
  C.passed "bitstream {bit}".

# ---- native boards/artys7 bundles ------------------------------------------------------

moduleName : (ls : List String | measure ls) -> String .
moduleName ls = case ls of
    Nil -> "top"
  | l :: rest ->
      t = String.trim l;
      if String.startsWith "module " t then
        (case String.words t of
            _ :: name :: _ ->
              n = if String.startsWith (String.fromCode 92) name then String.slice name 1 (String.len name) else name;
              i = String.indexOf "(" n;
              if i >= 0 then String.slice n 0 i else n
          | _ -> "top")
      else moduleName rest.

synthesise src =
  raw = C.command [fprBin, "run", src];
  rtlil = String.startsWith "=== RTLIL ===" raw;
  mark = if rtlil then "=== RTLIL ===" else "=== VERILOG ===";
  vi = String.indexOf mark raw;
  xi = String.indexOf "=== XDC ===" raw;
  _ = C.check "{src} printed no boards/artys7 bundle (=== VERILOG/RTLIL === ... === XDC ===)" (vi >= 0 and xi > vi);
  rtl = "{String.trim (String.slice raw (vi + String.len mark) xi)}\n";
  xdc = "{String.trim (String.slice raw (xi + String.len "=== XDC ===") (String.len raw))}\n";
  top = moduleName (String.lines rtl);
  dir = "build/artys7";
  _ = C.setupDirs [dir];
  ext = if rtlil then "il" else "v";
  rtlPath = "{dir}/{top}.{ext}";
  _ = C.writeText rtlPath rtl;
  _ = C.writeText "{dir}/{top}.xdc" xdc;
  _ = C.passed "emit {rtlPath} and {dir}/{top}.xdc";
  reader = if rtlil then "read_rtlil" else "read_verilog";
  bitstream "{reader} {rtlPath}" top "{dir}/{top}.xdc" "12" dir top.

# ---- Tang Nano demos at 27 MHz ---------------------------------------------------------

ledKind = ["fulladder", "rippleadder", "counter", "shiftreg", "trafficlight", "alu", "pwm", "uart", "rv32cpu", "blinky_tn20k"].
framedKind = ["fir", "ram_checksum"].
boardKind = ["uart_hello_tn20k", "rv32_tn20k", "gray_tn20k", "johnson_tn20k", "rule30_tn20k", "bcd_hours_tn20k", "lfsr_tn20k"].
isIn x xs = List.any (fn y -> y == x) xs.
uartChecked = ["fir", "ram_checksum", "uart_hello_tn20k", "rv32_tn20k"].

# The same emitter tools/tang-demo.sh writes for a hardware build, with
# portable RTLIL in place of Gowin primitives for the framed examples.
demoEmitter name =
  up = "../../..";
  if isIn name ledKind then
    circuit = if name == "rippleadder" then "(Example.circuitOf 4)" else "Example.circuit";
    "Demo = use \"{up}/examples/tangnano20k/demo\".\nExample = use \"{up}/examples/{name}\".\nmain = print (Demo.board \"{name}\" {circuit} 21).\n"
  else if isIn name framedKind then
    "H = use \"{up}/hdl\".\nExample = use \"{up}/examples/{name}\".\nmain = print (Example.board H.emitRtlil 234).\n"
  else if isIn name boardKind then
    uartDemo = name == "uart_hello_tn20k" or name == "rv32_tn20k";
    graph = if uartDemo then "Example.circuitOf 234 25"
            else if name == "gray_tn20k" then "Trace.demoOf 22 Example.advance Example.gray"
            else "Trace.demoOf 22 Example.advance (fn q -> q)";
    btn = if uartDemo then " + [(\"btn_s2\",\"1'0\")]" else "";
    "Demo = use \"{up}/examples/tangnano20k/demo\".\nExample = use \"{up}/examples/{name}\".\nTrace = use \"{up}/examples/led_trace\".\nT = use \"{up}/src/structural\".\ngraph = {graph}.\ntop = T.moduleText \"demo\" [(\"clk\",1)] [(\"led\",6),(\"uart_tx\",1)] Nil Nil\n  [Demo.startup \"rst\" \"clk\",T.instanceOf \"system\" \"dut\" Nil (T.pins [\"clk\",\"rst\",\"led\",\"uart_tx\"]{btn})].\nmain = print (top + Demo.emit \"system\" graph).\n"
  else error "unknown demo '{name}' (one of: {strJoin " " (ledKind + framedKind + boardKind)})".

wrapper hasLeds =
  ledPin = if hasLeds then " .led(led6)," else "";
  ledValue = if hasLeds then "~led6[3:0]" else "4'b0";
  strJoin "\n" [
    "// Arty S7-50 shell for a Tang Nano demo: 12 MHz * 63 / 28 = 27 MHz.",
    "module top(input wire CLK12MHZ, output wire [3:0] led, output wire uart_rxd_out);",
    "  wire feedback, clk27, clk, locked;",
    "  wire [5:0] led6;",
    "  MMCME2_BASE #(.CLKIN1_PERIOD(83.333), .DIVCLK_DIVIDE(1), .CLKFBOUT_MULT_F(63), .CLKOUT0_DIVIDE_F(28), .CLKOUT0_PHASE(0.000))",
    "    mmcm (.CLKIN1(CLK12MHZ), .CLKFBIN(feedback), .CLKFBOUT(feedback), .CLKOUT0(clk27), .LOCKED(locked), .PWRDWN(1'b0), .RST(1'b0));",
    "  BUFGCE gate (.I(clk27), .CE(locked), .O(clk));   // no clock edges until the MMCM locks",
    "  demo dut (.clk(clk),{ledPin} .uart_tx(uart_rxd_out));",
    "  assign led = {ledValue};   // Tang LEDs are active low, the Arty's active high",
    "endmodule", ""].

demoXdc = strJoin "\n" [
  "set_property -dict \{ PACKAGE_PIN F14 IOSTANDARD LVCMOS33 } [get_ports \{ CLK12MHZ }]",
  "create_clock -add -name sys_clk_pin -period 83.333 -waveform \{0 41.667} [get_ports \{ CLK12MHZ }]",
  "set_property -dict \{ PACKAGE_PIN E18 IOSTANDARD LVCMOS33 } [get_ports \{ led[0] }]",
  "set_property -dict \{ PACKAGE_PIN F13 IOSTANDARD LVCMOS33 } [get_ports \{ led[1] }]",
  "set_property -dict \{ PACKAGE_PIN E13 IOSTANDARD LVCMOS33 } [get_ports \{ led[2] }]",
  "set_property -dict \{ PACKAGE_PIN H15 IOSTANDARD LVCMOS33 } [get_ports \{ led[3] }]",
  "set_property -dict \{ PACKAGE_PIN R12 IOSTANDARD LVCMOS33 } [get_ports \{ uart_rxd_out }]", ""].

demo name =
  emitter = demoEmitter name;
  dir = "build/artys7/{name}";
  _ = C.setupDirs [dir];
  _ = C.writeText "{dir}/emit.fpr" emitter;
  netlist = C.command [fprBin, "run", "{dir}/emit.fpr"];
  _ = C.writeText "{dir}/demo.il" netlist;
  _ = C.passed "emit {dir}/demo.il";
  hasLeds = String.contains "wire width 6 output" netlist and String.contains "led" netlist;
  _ = C.writeText "{dir}/top.v" (wrapper hasLeds);
  _ = C.writeText "{dir}/top.xdc" demoXdc;
  bitstream "read_rtlil {dir}/demo.il; read_verilog {dir}/top.v" "top" "{dir}/top.xdc" "27" dir name.

# ---- board -----------------------------------------------------------------------------

loader extra bit =
  board = ["-b", "arty_s7_50"] + (case getEnv "ARTY_FTDI_SERIAL" of "" -> Nil | s -> ["--ftdi-serial", s]);
  _ = C.live ([ossBin "openFPGALoader"] + board + extra + [bit]);
  Unit.

isFile path = case C.observe ["/bin/test", "-f", path] of ProcessResult 0 _ _ -> True | _ -> False.

# The quiet image: every LED off, the UART idle. Built once, then reused.
blankBit = "build/artys7/blank_artys7.bit".
loadBlank u =
  _ = if isFile blankBit then "" else synthesise "examples/blank_artys7.fpr";
  _ = loader Nil blankBit;
  C.passed "loaded {blankBit}: LEDs off".

# Compare the running demo with software, then (unless keep) load the blank
# image so the board does not stay busy, whether or not the check passed.
check name port keep =
  script = if isIn name uartChecked then "tools/check-demo-uart.py" else "tools/check-demo.py";
  code = C.need (Proc.inheritNow (P.spec ["python3", script, name, "--port", port]));
  _ = if keep then "" else loadBlank Unit;
  _ = C.check "{name}: the board check failed (exit {code})" (code == 0);
  Unit.

>! case args Unit of
    ["synthesise", src] -> _ = synthesise src; Unit
  | ["demo", name] -> _ = demo name; Unit
  | ["load", bit] -> _ = loader Nil bit; _ = C.passed "loaded {bit} into the Arty S7's SRAM"; Unit
  | ["flash", bit] -> _ = loader ["-f", "--verify"] bit; _ = C.passed "flashed {bit} to the Arty S7's SPI flash"; Unit
  | ["check", name, port] -> check name port False
  | ["check", name, port, "--keep"] -> check name port True
  | ["blank"] -> _ = loadBlank Unit; Unit
  | _ -> print "Usage: fpr sol tools/artys7.sol synthesise <example.fpr> | demo <name> | load <file.bit> | flash <file.bit> | check <name> <uart> [--keep] | blank".
