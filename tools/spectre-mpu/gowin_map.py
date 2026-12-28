"""Common synthesis recipe for Spectre board builds and vendor timing."""
from pathlib import Path
import sys


def synthesis(maxlut, cuts='auto', work=Path('.')):
    """Use the bundled mapping by default. Limit ABC9 only on explicit trials."""
    command = 'synth_gowin -nodsp -top top'
    if maxlut == 'auto':
        if cuts != 'auto':
            raise ValueError('SPECTRE_CUTS requires SPECTRE_MAXLUT=5, 6 or 7')
        return command
    if maxlut not in ('5', '6', '7'):
        raise ValueError('expected SPECTRE_MAXLUT=auto, 5, 6 or 7')
    # Keep Yosys 0.72+post's ABC9 flow and wire delay. Only an
    # explicit priority cut budget pins the ABC script to this version.
    options = '-W 500'
    if cuts != 'auto':
        if cuts not in {str(i) for i in range(4, 65)}:
            raise ValueError('expected SPECTRE_CUTS=auto or 4 through 64')
        (Path(work) / 'mapping.abc').write_text(
            '&scorr; &sweep; &dc2; &dch -f -r; &ps; '
            f'&if -W 500 -C {cuts} -v; &mfs\n')
        options = '-script mapping.abc'
    return (f'{command} -run :map_luts; sort; '
            'read_verilog -icells -lib -specify -DTIMING=1 +/abc9_model.v; '
            f'abc9 -maxlut {maxlut} {options}; clean; {command} -run map_cells:')


if __name__ == '__main__':
    try:
        print(synthesis(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'auto'))
    except (ValueError, IndexError) as error:
        sys.exit(str(error))
