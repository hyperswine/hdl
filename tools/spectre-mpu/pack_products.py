"""Pack the staged CPU's four dedicated product flops into Gowin DSPs.

Run on the generated CPU RTLIL before either simulation or synthesis. Accept
only the exact register contract implemented by MULT18X18's synchronous
output stage. Never change a combinational product shared by another user.
"""
import re
import sys
from pathlib import Path


def pack(text):
    head, marker, rest = text.partition("module \\staged_control\n")
    body, end, tail = rest.partition("\nend\n")
    if not end or body.count("cell \\MULT18X18 ") != 4:
        raise ValueError("expected four staged_control DSPs")

    for name in ("ll", "lh", "hl", "hh"):
        reg = rf"""  cell $sdff $reg_{name}
    parameter \WIDTH 32
    parameter \CLK_POLARITY 1
    parameter \SRST_POLARITY 1
    parameter \SRST_VALUE 32'{'0' * 32}
    connect \CLK \clk
    connect \SRST \rst
    connect \D $node"""
        match = re.search(re.escape(reg) + r"(\d+)\n" +
                          re.escape(f"    connect \\Q $state_{name}\n  end"), body)
        if not match:
            raise ValueError(f"unexpected product register {name}")
        k = match[1]
        # Each wire occurs once in its declaration, driver and sole sink.
        for wire in (f"$node{k}", f"$product{k}"):
            if len(re.findall(re.escape(wire) + r"\b", body)) != 3:
                raise ValueError(f"shared or missing wire {wire}")
        start = body.index(f"  cell \\MULT18X18 $dsp{k}\n")
        stop = body.index("  end\n", start)
        dsp = body[start:stop]
        pins = "    connect \\CLK 1'0\n    connect \\CE 1'0\n    connect \\RESET 1'0"
        if (pins not in dsp or "parameter " in dsp or
                f"    connect \\DOUT $product{k}\n" not in dsp or
                f"  connect $node{k} $product{k} [31:0]\n" not in body):
            raise ValueError(f"unexpected DSP for {name}")
        packed = dsp.replace("\n", "\n    parameter \\OUT_REG 1'1\n", 1).replace(
            pins, "    connect \\CLK \\clk\n    connect \\CE 1'1\n    connect \\RESET \\rst")
        body = body.replace(dsp, packed).replace(match[0], f"  connect $state_{name} $node{k}")
    return head + marker + body + end + tail


if __name__ == "__main__":
    path = Path(sys.argv[1])
    path.write_text(pack(path.read_text()))
