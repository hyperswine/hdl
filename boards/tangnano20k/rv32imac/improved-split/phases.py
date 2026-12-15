import json,subprocess,sys
from pathlib import Path
p=Path('default')
j=json.loads((p/'routed.json').read_text())
pll=j['modules']['top']['cells']['mem_pll']
assert pll['type']=='rPLL' and pll['parameters']['PSDA_SEL'].strip()=='1010'
for step in map(int,sys.argv[1:]):
 if not 0 <= step < 16: raise ValueError("phase step must be 0..15")
 pll['parameters']['PSDA_SEL']=format(step,'04b')+' '
 f=Path('phase.json')
 f.write_text(json.dumps(j))
 subprocess.run(['gowin_pack','-d','GW2A-18C','-o',f'p{step}.fs',str(f)],check=True)
 print(step,flush=True)
