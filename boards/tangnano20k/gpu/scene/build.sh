#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out="$here/../../../../build/gpu-scene"
profile=${2:-base}
entry=system
core=$here/../../rv32imac/hardware.fpr
mhz=27
flags=
split=no
builtin=no
mpu=$here/../../spectre-mpu
variant=$profile
case "$profile" in
  base) ;;
  spectre-mpu) out=$out-spectre-mpu; entry=../../spectre-mpu/system; core=$mpu/core.fpr; mhz=54; builtin=yes; profile=pipe ;;
  stream54) out=$out-stream54; entry=stream54; core=$here/split_cpu.fpr; mhz=54; builtin=yes; profile=pipe ;;
  pipe96) out=$out-pipe96; entry=split; core=$here/split_cpu.fpr; mhz=48; flags="-DFAST -DWIDE -DPIPE -DSPLIT"; split=yes; profile=pipe ;;
  pipe) out=$out-pipe; entry=pipe; core=$here/fast_cpu.fpr; mhz=54; flags="-DFAST -DWIDE -DPIPE" ;;
  wide) out=$out-wide; entry=wide; core=$here/fast_cpu.fpr; mhz=54; flags="-DFAST -DWIDE" ;;
  hdmi) out=$out-hdmi; entry=hdmi; core=$here/fast_cpu.fpr; mhz=54; flags="-DFAST -DHDMI" ;;
  fast) out=$out-fast; entry=fast; core=$here/fast_cpu.fpr; mhz=54; flags=-DFAST ;;
  *) exit 2 ;;
esac
mkdir -p "$out"
cd "$out"
cross=${CROSS:-riscv64-unknown-elf-}
compile() {
    elf=${5:-$1}.elf
    "${cross}gcc" $flags -march=rv32im -mabi=ilp32 -Os -Wall -Wextra -Werror -ffreestanding -nostdlib -msmall-data-limit=0 \
       -Wl,--defsym=ORIGIN_ADDR="$2",--defsym=LIMIT="$3" -T "$here/link.ld" "$here/start.S" "$here/$1.c" -lgcc -o "$elf"
    "${cross}objcopy" -O binary -j .text "$elf" "$4.bin"
    wc -c "$4.bin"
}
case "${1:-build}" in
    repack72)
        if [ "$split" != yes ] || [ ! -s routed.json ]; then
            echo "Build pipe96 before running repack72 pipe96" >&2
            exit 2
        fi
        # Keep the same placement, routing, video PLL and UART divider.
        flags="$flags -DPIPE72"
        compile scene 0x20000000 12288 scene72 scene72
        python3 "$here/pipe72.py"
        gowin_pack -d GW2A-18C -o scene72.fs routed72.json
        exit ;;
    quiet)
        grep '"led\[' "$here/../../../../constraints/tangnano20k.cst" >quiet.cst
        grep '"uart_tx"' "$here/../../rv32imac/pins.cst" >>quiet.cst
        cp "$here/quiet.v" .
        yosys -q -p 'read_verilog quiet.v; synth_gowin -top top -json quiet.json'
        nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=quiet.cst --freq 27 --json quiet.json --write quiet-routed.json >quiet.log 2>&1
        gowin_pack -d GW2A-18C -o quiet.fs quiet-routed.json
        exit ;;
    app)
        if [ "$builtin" = yes ]; then exec sh "$here/builtin/build.sh" scene "$variant"; fi
        compile scene 0x20000000 12288 scene
        exit ;;
    build|sim) ;;
    *) echo "Usage: $0 [build|app|sim|quiet|repack72] [base|fast|hdmi|wide|pipe|pipe96|stream54|spectre-mpu]" >&2; exit 2 ;;
esac
rom=8192
if [ "$profile" = hdmi ] || [ "$profile" = wide ] || [ "$profile" = pipe ]; then rom=1024; fi
if [ "$builtin" = yes ]; then sh "$here/builtin/build.sh" boot; else compile loader 0 "$rom" boot; fi
grep -v 'radio_' "$here/../../rv32imac/pins.cst" >pins.cst
grep -E '"(sd_clk|sd_cmd|sd_dat0|sd_dat3|uart_rx)"' "$here/../../spectre32/pins.cst" >>pins.cst
extra=
checks=
if [ "$profile" = hdmi ] || [ "$profile" = wide ] || [ "$profile" = pipe ]; then
    cat "$here/video/pins.cst" >>pins.cst
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$here" python3 -c 'from verify import palette; print("\n".join(c.hex() for c in palette()))' >palette.hex
    cp "$here/video/output.v" "$here/video/scanout.v" .
    checks="; select -assert-count 3 t:OSER10; select -assert-count 4 t:TLVDS_OBUF"
    extra="read_verilog -sv output.v scanout.v;"
    if [ "$profile" = wide ] || [ "$profile" = pipe ]; then
        cp "$here/video/wide_scanout.v" .
        extra="read_verilog -sv -DWIDE output.v wide_scanout.v;"
        if [ "$profile" = pipe ]; then extra="read_verilog -sv -DWIDE -DPIPE output.v wide_scanout.v;"; fi
        multipliers=43
        if [ "$builtin" = yes ]; then
            cp "$here/triangle_stream.v" .
            extra="read_verilog -sv -DWIDE -DPIPE output.v wide_scanout.v triangle_stream.v;"
            multipliers=45
        fi
        checks="$checks; select -assert-count $multipliers t:MULT18X18"
    elif [ "${1:-}" = sim ]; then
        for test in encode_tb video_tb; do
            iverilog -g2012 -s "$test" -o "$test" output.v scanout.v "$here/video/video_tb.v"
            vvp "$test"
        done
        exit
    fi
fi
fpr run "$here/$entry.fpr" >board.il
if [ "${1:-}" = sim ]; then
    if [ "$profile" = wide ] || [ "$profile" = pipe ]; then
        if [ "$builtin" = yes ]; then
            fpr run "$core" >cpu.il
            sh "$here/builtin/build.sh" scene "$variant"
            if [ "$variant" = spectre-mpu ]; then sh "$mpu/sim.sh"; fi
            sh "$here/builtin/sim.sh" "$variant"
            exit
        fi
        yosys -q -p 'read_rtlil board.il; hierarchy -top setup; write_verilog -noattr setup.v'
        iverilog -g2012 -s setup_tb -o dot setup.v "$here/video/setup_tb.v"
        vvp dot
        yosys -q -p 'read_rtlil board.il; hierarchy -top sdram; check -assert; write_verilog -noattr mem.v'
        simflags=
        if [ "$profile" = pipe ]; then
            simflags=-DPIPE
            master="system/c:cpu system/c:vertex"
            if [ "$split" = yes ]; then
                master=system/c:master
                simflags="-DPIPE -DSPLIT"
                fpr run "$core" >cpu.il
                cp "$here/split.v" .
                python3 "$here/split_test.py" >upload.hex
                yosys -q -p 'read_rtlil cpu.il board.il; read_verilog -sv split.v; hierarchy -top split_master; proc; write_verilog -noattr master.v'
                iverilog -g2012 -s split_tb -o master master.v "$here/video/setup_tb.v" "$here/split_tb.v"
                vvp master
            fi
            yosys -q -p "read_rtlil board.il; delete $master system/c:bus system/c:phy; hierarchy -top system; write_verilog -noattr gpu.v"
            iverilog -g2012 $simflags -s pipe_tb -o pp gpu.v wide_scanout.v "$here/video/setup_tb.v" "$here/video/pipe_tb.v"
            vvp pp
        fi
        iverilog -g2012 $simflags -s wide_tb -o wide_tb mem.v wide_scanout.v "$here/video/wide_tb.v"
        vvp wide_tb
        exit
    elif [ "$profile" = fast ]; then
        yosys -q -p 'read_rtlil board.il; delete system/c:cpu system/c:memory system/c:vertex system/c:bus; hierarchy -top system; write_verilog -noattr raster.v'
        yosys -q -p 'read_rtlil board.il; hierarchy -top fabric; check -assert; write_verilog -noattr fabric.v'
        iverilog -g2012 -s fetch_tb -o fetch fabric.v "$here/fetch_tb.v"
        vvp fetch
        yosys -q -p 'read_rtlil board.il; hierarchy -top shader; write_verilog -noattr vector.v'
        iverilog -g2012 -s shader_tb -o vector vector.v "$here/product_tb.v" "$here/../shader_tb.v"
        vvp vector
        bench=stream_tb
    else
        yosys -q -p 'read_rtlil board.il; hierarchy -top raster; check -assert; write_verilog -noattr raster.v'
        bench=raster_tb
    fi
    iverilog -g2012 -o tb raster.v "$here/$bench.v"
    cc $flags -O2 -Wall -Werror "$here/trace.c" -o trace
    mkdir -p sim
    cd sim
    python3 "$here/castle.py"
    for view in 0 1; do
        ../trace "$view" >trace.txt
        vvp ../tb
        mv rtl.raw "rtl$view.raw"
        python3 "$here/verify.py" "rtl$view.raw"
    done
    exit
fi
if [ "$split" = yes ]; then
    cp "$here/split.v" .
    extra="$extra read_verilog -sv split.v;"
fi
fpr run "$core" >cpu.il
yosys -Q -l synth.log -p "read_rtlil cpu.il board.il; $extra synth_gowin -nodsp -top top -json mapped.json$checks" >/dev/null
if grep -Eq "implicitly declared|used but has no driver" synth.log; then echo "Unconnected net in synth.log" >&2; exit 1; fi
set --
if [ "$profile" != base ]; then set -- --seed 3 --placer-heap-timingweight 20 --placer-heap-critexp 3; fi
if [ "$split" = yes ]; then
    echo 'create_clock -period 10.416667 [get_nets cpu_clk]' > clocks.sdc
    set -- "$@" --sdc clocks.sdc
fi
nextpnr-himbaechel "$@" --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt "cst=$out/pins.cst" --freq "$mhz" --json mapped.json --write routed.json --report timing.json >route.log 2>&1
gowin_pack -d GW2A-18C -o scene.fs routed.json
