"""Check the assembled SoC before hierarchy can resize connections."""
import json
import subprocess


def check_system(modules):
    """Check before Yosys can silently widen, truncate or drop a port."""
    system = modules["system"]
    drivers = {}
    for instance, cell in system["cells"].items():
        if cell["type"].startswith("$"):
            continue  # Inferred memories have Yosys-specific port shapes.
        ports = modules[cell["type"]]["ports"]
        pins = cell["connections"]
        mismatch = ports.keys() ^ pins.keys()
        if mismatch:
            raise ValueError(f"{instance} unmatched ports {sorted(mismatch)}")
        for name, port in ports.items():
            bits = pins[name]
            if len(bits) != len(port["bits"]):
                raise ValueError(f"{instance}.{name} has the wrong width")
            if port["direction"] == "output":
                for bit in bits:
                    if bit in drivers:
                        raise ValueError(f"{instance}.{name} also driven by {drivers[bit]}")
                    drivers[bit] = f"{instance}.{name}"

    # Derive responder names from the fabric. Includes foreign Verilog
    # devices and catches equal-width swaps that a port count cannot see.
    fabric = system["cells"]["bus"]["connections"]
    for select in (n for n in fabric if n.startswith("select_")):
        owner = select[len("select_"):]
        # The scanout instance is video, but its legacy bus is sound.
        cell = system["cells"]["video" if owner == "sound" else owner]
        pins = cell["connections"]
        ports = modules[cell["type"]]["ports"]
        for net, local, direction in ((select, "select", "input"),
                                      (owner + "_rdata", "io_rdata", "output"),
                                      (owner + "_fault", "io_fault", "output")):
            pin = local if local in pins else net
            if pins.get(pin) != fabric[net] or ports[pin]["direction"] != direction:
                raise ValueError(f"{owner}.{pin} must bind {net} as {direction}")
    print("PASS SoC ports, drivers and peripheral responses")


def check(modules):
    check_system(modules)
    cells = modules["system"]["cells"]
    memory = modules["sdram"]["ports"]
    video = modules["wide_scanout"]["ports"]
    for prefix in ("line_", "tile_"):
        names = sorted(n for n in memory.keys() | video.keys() if n.startswith(prefix))
        if not names:
            raise ValueError(f"missing {prefix} bus")
        for name in names:
            if name not in memory or name not in video:
                raise ValueError(f"{name} must exist on both SDRAM and scanout")
            directions = {memory[name]["direction"], video[name]["direction"]}
            if directions != {"input", "output"}:
                raise ValueError(f"{name} needs one input and one output")
            net = modules["system"]["netnames"][name]["bits"]
            for instance, ports in (("memory", memory), ("video", video)):
                if len(ports[name]["bits"]) != len(net):
                    raise ValueError(f"{instance}.{name} width differs from system wire")
                if cells[instance]["connections"].get(name) != net:
                    raise ValueError(f"{instance}.{name} must bind the matching wire")
        print(f"PASS {prefix} bus ({len(names)} connections)")


if __name__ == "__main__":
    script = "read_rtlil cpu.il board.il; read_verilog -lib -sv wide_scanout.v output.v triangle_stream.v; write_json"
    check(json.loads(subprocess.check_output(["yosys", "-q", "-p", script]))["modules"])
