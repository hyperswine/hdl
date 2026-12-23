#!/usr/bin/env sol
# tools/synthesise.sol -- Synthesise an HDL example to a Tang Nano 20K bitstream (.fs).
#
# Toolchain: yosys + nextpnr-himbaechel + gowin_pack (OSS CAD Suite)
# Auto-discovers OSS CAD Suite in $OSS_CAD_SUITE, ~/Documents/Libs/oss-cad-suite/bin,
# or PATH, and splits self-contained Verilog/RTLIL + CST bundles emitted by
# `boards/tangnano20k.fpr` (falling back to constraints/tangnano20k.cst).
#
# Usage:
#   fpr sol tools/synthesise.sol [<example.fpr> [<top_module> [<constraints.cst>]]]


C = use "sol/lib/project".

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
        | _ -> error "missing required tool '{fallback}' (set OSS_CAD_SUITE or add to PATH)")
  | p :: rest ->
      if isExec p then p else pickBin rest fallback.

findOss name =
  envSuite = getEnv "OSS_CAD_SUITE";
  base = [
    "/Users/jasonqin/Documents/Libs/oss-cad-suite/bin/{name}",
    "/opt/homebrew/bin/{name}",
    "/usr/local/bin/{name}"
  ];
  cs = case envSuite of "" -> base | s -> "{s}/bin/{name}" :: base;
  pickBin cs name.

findFpr =
  envFpr = getEnv "FPR";
  base = []; # fpr on PATH: the launcher picks fpr.toml's pin
  cs = case envFpr of "" -> base | s -> s :: base;
  pickBin cs "fpr".

extractTop : (ls : List String | measure ls) -> String .
extractTop ls = case ls of
    Nil -> "top"
  | l :: rest ->
      t = String.trim l;
      if String.startsWith "module " t then
        ws = String.words t;
        case ws of
            _ :: name :: _ ->
              i = String.indexOf "(" name;
              if i >= 0 then String.slice name 0 i else name
          | _ -> "top"
      else extractTop rest.

splitBundle raw =
  rtlil = String.startsWith "=== RTLIL ===" raw;
  vMark = if rtlil then "=== RTLIL ===" else "=== VERILOG ===";
  cMark = "=== CST ===";
  vi = String.indexOf vMark raw;
  ci = String.indexOf cMark raw;
  if vi >= 0 and ci > vi then
    vStart = vi + String.len vMark;
    cStart = ci + String.len cMark;
    vt = String.trim (String.slice raw vStart ci);
    ct = String.trim (String.slice raw cStart (String.len raw));
    ("{vt}\n", Some "{ct}\n", rtlil)
  else (raw, None, String.startsWith ("module " + String.fromCode 92) raw).

trySeeds : _ -> _ -> _ -> _ -> _ -> (seeds : List _ | measure seeds) -> _ .
trySeeds pnrBin jPath pnrPath cst freq seeds = case seeds of
    Nil -> error "nextpnr-himbaechel failed for all seeds"
  | seed :: rest ->
      case C.observe [pnrBin, "--json", jPath, "--write", pnrPath,
                      "--device", "GW2AR-LV18QN88C8/I7",
                      "--vopt", "family=GW2A-18C",
                      "--vopt", "cst={cst}",
                      "--freq", freq,
                      "--seed", seed] of
          ProcessResult 0 _ _ ->
            _ = C.passed "nextpnr-himbaechel {pnrPath} (seed {seed}, {freq} MHz)";
            Unit
        | _ -> trySeeds pnrBin jPath pnrPath cst freq rest.

synthesise src topArg cstArg =
  fprBin = findFpr;
  yosysBin = findOss "yosys";
  pnrBin = findOss "nextpnr-himbaechel";
  packBin = findOss "gowin_pack";
  _ = C.setupDirs ["build"];
  raw = C.command [fprBin, "run", src];
  (rtlText, mCst, rtlil) = splitBundle raw;
  inferred = extractTop (String.lines rtlText);
  top = case topArg of
      "" -> if rtlil then String.slice inferred 1 (String.len inferred) else inferred
    | t -> t;
  ext = if rtlil then "il" else "v";
  reader = if rtlil then "read_rtlil" else "read_verilog";
  rtlPath = "build/{top}.{ext}";
  jPath = "build/{top}.json";
  pnrPath = "build/{top}_pnr.json";
  fsPath = "build/{top}.fs";
  cstPath = case mCst of
      Some cstText ->
        p = "build/{top}.cst";
        _ = C.writeText p cstText;
        _ = C.passed "emit {p} (auto-generated from Circuit IR)";
        p
    | None ->
        case cstArg of "" -> "constraints/tangnano20k.cst" | c -> c;
  _ = C.writeText rtlPath rtlText;
  _ = C.passed "emit {rtlPath}";
  _ = C.command [yosysBin, "-q", "-p", "{reader} {rtlPath}; synth_gowin -top {top} -json {jPath}"];
  _ = C.passed "yosys synth_gowin {jPath}";
  _ = trySeeds pnrBin jPath pnrPath cstPath "27" ["1", "2", "3", "4", "5"];
  _ = C.command [packBin, "-d", "GW2A-18C", "-o", fsPath, pnrPath];
  _ = C.passed "gowin_pack {fsPath}";
  Unit.

>! case args Unit of
    Nil -> synthesise "examples/blinky_tn20k.fpr" "blinky_tn20k" "constraints/tangnano20k.cst"
  | [src] -> synthesise src "" ""
  | [src, top] -> synthesise src top ""
  | [src, top, cst] -> synthesise src top cst
  | _ -> print "Usage: fpr sol tools/synthesise.sol [<example.fpr> [<top_module> [<constraints.cst>]]]".
