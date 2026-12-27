#!/usr/bin/env python3
"""Time a Spectre-MPU build with Gowin's place and route.

nextpnr's estimate leaves out every path into or out of a block RAM, through
a multiplier, or to a pad. Gowin's timing analysis covers them, at the slow
corner (0.95 V, 85 C). This tool hands Gowin the same yosys netlist that
nextpnr places, lets Gowin place and route it once per placement option, and
prints the core clock's closing frequency for each, with the worst paths
grouped by where they start and end.

    python3 tools/spectre-mpu/gowin_timing.py build/spectre-mpu/qos --mhz 72

The placement is Gowin's, not the one nextpnr loads onto the board. So the
figures judge the logic (how deep it is, what it needs to close), not one
bitstream. Runs take about 30 seconds each and go side by side.

Needs the Gowin IDE (GOWIN_IDE names its IDE folder) and yosys.
"""
import argparse, collections, concurrent.futures, os, re, shutil, subprocess, sys, time

IDE = os.environ.get('GOWIN_IDE', '/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE')
DEVICE = 'set_device -name GW2AR-18C GW2AR-LV18QN88C8/I7'
SOURCES = 'scene_mul.v output.v wide_scanout.v triangle_stream.v'
# The passes after synth_gowin put the netlist in the shape Gowin reads:
# constants on VCC/GND cells, one bit per net, plain assignments.
SYNTH = ('read_rtlil cpu.il board.il; read_verilog -sv ' + SOURCES + '; {before} synth_gowin -nodsp -top top; '
         'setundef -zero; hilomap -singleton -hicell VCC V -locell GND G; splitnets; opt_clean -purge; '
         'write_verilog -simple-lhs -noattr -defparam {out}')


def primitive_ports():
    """Pin names, directions and widths of Gowin's primitives."""
    text = open(os.path.join(IDE, 'bin', 'prim_syn.v')).read()
    ports = {}
    for m in re.finditer(r'(?ms)^module\s+(\w+)\s*\((.*?)\)\s*;(.*?)^endmodule', text):
        body, info = m.group(3), []
        for name in [p.strip() for p in m.group(2).replace('\n', ' ').split(',') if p.strip()]:
            d = re.search(r'(?m)^\s*(input|output|inout)\s*(?:\[\s*(\d+)\s*:\s*(\d+)\s*\])?[^;]*\b' + re.escape(name) + r'\b', body)
            width = abs(int(d.group(2)) - int(d.group(3))) + 1 if d and d.group(2) else 1
            info.append((name, d.group(1) if d else 'output', width))
        ports[m.group(1)] = info
    return ports


def adapt(path):
    """Rewrite a yosys netlist so that Gowin's reader accepts it."""
    s = open(path).read()
    ports = primitive_ports()
    s = re.sub(r'(?m)^(\s*(?:wire|input|output|inout)) signed ', r'\1 ', s)
    # One ground net with a plain name. Gowin takes it for a clock (it reaches
    # block RAM pins), and the constraints below must be able to name it.
    ground = re.search(r'(?m)^  GND (\S+) \(\n\s*\.G\((.*?)\)\n', s)
    s = s.replace(f'  GND {ground.group(1)} (', '  GND gwgnd (').replace(ground.group(2), 'gw_gnd ')
    fills = []

    def complete(m):
        """Give a primitive every pin: unused inputs low, unused outputs a wire."""
        kind = m.group(1)
        if kind not in ports: return m.group(0)
        have = set(re.findall(r'(?m)^\s*\.(\w+)\(', m.group(3)))
        extra = pre = ''
        for name, way, width in ports[kind]:
            if name in have: continue
            if way == 'input':
                tie = 'gw_gnd' if width == 1 else '{ ' + ', '.join(['gw_gnd'] * width) + ' }'
            else:
                fills.append(width)
                tie = f'gwfill{len(fills)}' + (f'[{width - 1}:0]' if width > 1 else '')
                pre += f'  wire {"[%d:0] " % (width - 1) if width > 1 else ""}gwfill{len(fills)};\n'
            extra += f'    .{name}({tie}),\n'
        return f'{pre}  {kind} {m.group(2)}{extra}{m.group(3)}'
    s = re.sub(r'(?ms)^  (\w+) ((?:\\\S+\s+|\w+ )\(\n)(.*?^  \);)', complete, s)
    # yosys puts a plain output buffer behind each differential one.
    for m in list(re.finditer(r'(?m)^  OBUF \S+\s+\(\n    \.I\((\\soc\.hdmi_[pn]\[\d\] )\),\n    \.O\((hdmi_[pn]\[\d\])\)\n  \);\n', s)):
        s = s.replace(m.group(0), '').replace('(' + m.group(1) + ')', '(' + m.group(2) + ')')
    # Small parameters as sized binary; the write modes as two bits.
    s = re.sub(r"(?m)^(  defparam .* = )(\d)'h([0-9a-f]+);",
               lambda m: f"{m.group(1)}{int(m.group(2))}'b{int(m.group(3), 16):0{int(m.group(2))}b};", s)
    # Wide decimal parameters (the PLL dividers) as plain integers.
    s = re.sub(r"(?m)^(  defparam .* = )32'd(\d+);", r'\1\2;', s)
    s = re.sub(r"(?m)^(  defparam .*\.WRITE_MODE[01]? = )(\d+);", lambda m: f"{m.group(1)}2'b{int(m.group(2)):02b};", s)
    open(path, 'w').write(s)


def place(work, mhz, option):
    """One Gowin place and route. Returns (option, fmax or None, report path)."""
    d = os.path.join(work, f'place{option}')
    os.makedirs(d, exist_ok=True)
    period = round(1000 / mhz, 3)
    open(os.path.join(d, 'top.sdc'), 'w').write(f'''create_clock -name clk27 -period 37.037 -waveform {{0 18.518}} [get_ports {{clk_27m}}]
create_clock -name core -period {period} [get_pins {{clocks/CLKOUT}}]
create_clock -name tied -period 1000 [get_nets {{gw_gnd}}]
set_clock_groups -asynchronous -group [get_clocks {{tied}}] -group [get_clocks {{core}}]
set_false_path -from [get_clocks {{tied}}]
report_timing -setup -from_clock [get_clocks {{core}}] -to_clock [get_clocks {{core}}] -max_paths 400 -max_common_paths 1
''')
    open(os.path.join(d, 'run.tcl'), 'w').write(f'''{DEVICE}
add_file -type netlist ../top.vg
add_file ../pins.cst
add_file top.sdc
set_option -top_module top
set_option -output_base_name top
set_option -use_sspi_as_gpio 1
set_option -use_mspi_as_gpio 1
set_option -use_done_as_gpio 1
set_option -use_ready_as_gpio 1
set_option -timing_driven 1
set_option -place_option {option}
run pnr
''')
    env = dict(os.environ, DYLD_FRAMEWORK_PATH=IDE + '/lib', DYLD_LIBRARY_PATH=IDE + '/lib', LD_LIBRARY_PATH=IDE + '/lib')
    report = os.path.join(d, 'impl', 'pnr', 'top.tr')
    for attempt in range(4):
        log = subprocess.run([IDE + '/bin/gw_sh', 'run.tcl'], cwd=d, env=env, capture_output=True, text=True).stdout
        open(os.path.join(d, 'gw.log'), 'w').write(log)
        if 'License' not in log: break     # the licence server fails now and then
        time.sleep(5)
    if not os.path.exists(report):
        return option, None, [l for l in log.splitlines() if 'ERROR' in l][:3]
    m = re.search(r'(?m)^\s*\d+\s+core\s+\S+\s+([\d.]+)\(MHz\)', open(report).read())
    return option, float(m.group(1)) if m else None, report


def paths(report):
    """(slack, from, to, levels, stages) for each reported core path."""
    s = open(report).read()
    i = s.rindex('3.3.1 Setup Analysis Report')
    parts = re.split(r'\n\s*Path(\d+)\s*\n', s[i:s.index('3.3.2 Hold Analysis Report', i)])
    out = []
    for k in range(2, len(parts), 2):
        t = parts[k]
        grab = lambda label: re.search(label + r'\s*:\s*(\S+)', t).group(1)
        arrival = t[t.index('Data Arrival Path'):t.index('Data Required Path')]
        stages = [l.split()[-1] for l in arrival.splitlines() if ' tINS ' in l and float(l.split()[1]) > 0.05]
        out.append((float(grab('Slack')), grab('From'), grab('To'), int(grab('Logic Level')), stages))
    return out


def owner(node):
    """The part of the design a netlist name belongs to, and what kind of cell."""
    cell = node.rsplit('/', 1)[0]
    m = re.match(r'(soc\.[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)?)', cell)
    name = (m.group(1) if m else cell[:24]).rstrip('_')
    kind = 'RAM' if re.search(r'_(SP|SPX9|DPX9B|DPB|SDPX9B|SDPB)_|\.lines\.|_mem', cell) and '_DFF' not in cell.rsplit('DPX9B', 1)[-1] else 'reg'
    name = name.replace('soc.', '')
    return re.sub(r'_(DFF|LUT|ALU|MUX|SP|DPX|SDPX)\w*$', '', name)[:28], kind


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('build', help='a build folder with cpu.il, board.il and the Verilog sources')
    ap.add_argument('--mhz', type=float, default=72, help='core clock to ask for')
    ap.add_argument('--places', default='0,1,2,3,4', help='Gowin placement options to try')
    ap.add_argument('--groups', type=int, default=14, help='path groups to print')
    ap.add_argument('--before', default='', help='yosys commands to run before synthesis, as build.sh does for a\n'
                    'build option (two-way cache: \'setattr -set ram_style "distributed" system/c:other_tags;\')')
    ap.add_argument('--show', type=int, default=0, help='also print this many worst paths stage by stage')
    args = ap.parse_args()
    if not os.path.exists(IDE + '/bin/gw_sh'): sys.exit(f'no Gowin IDE at {IDE} (set GOWIN_IDE)')
    build = os.path.abspath(args.build)
    work = os.path.join(build, 'gowin')
    os.makedirs(work, exist_ok=True)
    net = os.path.join(work, 'top.vg')
    run = subprocess.run(['yosys', '-q', '-l', os.path.join(work, 'synth.log'), '-p', SYNTH.format(out=net, before=args.before)], cwd=build, capture_output=True, text=True)
    if run.returncode: sys.exit('yosys failed:\n' + run.stderr[-2000:])
    adapt(net)
    here = os.path.dirname(os.path.abspath(__file__))
    cst = open(os.path.join(here, '..', '..', 'boards', 'tangnano20k', 'spectre-mpu', 'pins.cst')).read()
    # Gowin places the negative pin of a differential pair itself, and the
    # SDRAM inside the package is wired already: it refuses both.
    open(os.path.join(work, 'pins.cst'), 'w').write(
        '\n'.join(l for l in cst.splitlines() if 'hdmi_n' not in l and 'sdram' not in l) + '\n')
    options = [int(x) for x in args.places.split(',')]
    with concurrent.futures.ThreadPoolExecutor(len(options)) as pool:
        results = sorted(pool.map(lambda o: place(work, args.mhz, o), options))
    good = [(o, f, r) for o, f, r in results if f]
    for o, f, r in results:
        print(f'placement {o}: ' + (f'{f:.2f} MHz' + ('' if f >= args.mhz else f'  (misses {args.mhz:g})') if f else f'failed {r}'))
    if not good: sys.exit(1)
    values = sorted(f for _, f, _ in good)
    print(f'core clock at the slow corner: worst {values[0]:.2f}, median {values[len(values) // 2]:.2f}, best {values[-1]:.2f} MHz')
    o, f, report = max(good, key=lambda g: g[1])
    listed = paths(report)
    groups = collections.defaultdict(list)
    for slack, a, b, levels, stages in listed:
        groups[owner(a) + owner(b)].append((slack, levels))
    print(f'\nworst paths of placement {o}, grouped (slack against {args.mhz:g} MHz, count, levels, from -> to):')
    for key, found in sorted(groups.items(), key=lambda kv: min(kv[1]))[:args.groups]:
        slack, levels = min(found)
        print(f'  {slack:7.2f} ns  x{len(found):<3d} {levels:2d} levels  {key[1]} {key[0]:28s} -> {key[3]} {key[2]}')
    for slack, a, b, levels, stages in listed[:args.show]:
        print(f'\n{slack:.2f} ns, {levels} levels: {a[-60:]} -> {b[-60:]}')
        print('   ' + ' | '.join(owner(x)[0] + ':' + x.rsplit('/', 1)[0][-16:] for x in stages))
    return 0


if __name__ == '__main__':
    sys.exit(main())
