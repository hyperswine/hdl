"""Repack the routed pipe96 design at 72/36 MHz without moving cells."""
import json
from pathlib import Path

design = json.loads(Path('routed.json').read_text())
pll = design['modules']['top']['cells']['clocks.pll']
params = pll['parameters']
expected = {'IDIV_SEL': 8, 'FBDIV_SEL': 31, 'ODIV_SEL': 8, 'DYN_SDIV_SEL': 2}
if pll['type'] != 'rPLL' or any(int(params[k], 2) != v for k, v in expected.items()):
    raise ValueError('expected the 96/48 MHz pipe96 PLL configuration')

# 27 MHz * 24 / 9 = 72 MHz. CLKOUTD still divides by two.
params['FBDIV_SEL'] = format(23, '032b')
Path('routed72.json').write_text(json.dumps(design))
