// PINS_REGISTERED: the design samples the data pins through its own register,
// on the port dq_pad.
`ifdef PINS_REGISTERED
`define DQ_PORT dq_pad
`else
`define DQ_PORT dq_in
`endif
// Random reads, fetches, byte stores and restarts through the real fabric,
// cache and SDRAM controller. The scanout and two GPU readers compete for
// the chip. Every answer must match a reference copy of memory.
`timescale 1ns/1ps
// The chip answers a READ after the CAS latency: `stage` then `dq` is
// latency 2. Building with CAS3 adds one more clock through `late`.
`ifdef CAS3
`define READ_STAGE late
`else
`define READ_STAGE stage
`endif
// CLOCK_MHZ sets how long the chip's 200 us start-up lasts in clocks.
module cache_tb #(parameter integer CLOCK_MHZ = 54);
    // Bytes in a way: lines this far apart share a set, so the
    // four busy pages are this far apart and push each other out.
`ifdef CACHE_WIDE
    `define WAY 16384
`else
    `define WAY 8192
`endif
    localparam integer STARTED = 200 * CLOCK_MHZ + 1200;
    reg clk=0,rst=1;
    always #1 clk=!clk;
    wire [2:0] cmd; wire [1:0] bank; wire [10:0] ma; wire [3:0] dqm; wire [31:0] dout; wire drive;
    reg [31:0] dq=0,stage=0;
    reg [31:0] late=0;
    always @(posedge clk) late<=stage;
    system dut(.clk(clk),.rst(rst),.uart_rx(1'b1),.sd_dat0(1'b1),.clk_27m(1'b0),
        .O_sdram_ras_n(cmd[2]),.O_sdram_cas_n(cmd[1]),.O_sdram_wen_n(cmd[0]),
        .O_sdram_ba(bank),.O_sdram_addr(ma),.O_sdram_dqm(dqm),.dq_out(dout),.dq_drive(drive),.`DQ_PORT(dq));

    // The chip: one open row a bank, CAS latency two, precharge with A10.
    reg [31:0] chip [0:2097151]; reg [31:0] model [0:2097151];
    reg [10:0] row [0:3]; reg [3:0] open=0; integer since [0:3];
    integer i,closed [0:3];
    wire [20:0] place={bank,row[bank],ma[7:0]};
    always @(posedge clk) begin
        for(i=0;i<4;i=i+1) begin since[i]<=since[i]+1; closed[i]<=closed[i]+1; end
        dq<=`READ_STAGE; stage<=32'hdeadbeef;
        if(!rst) case(cmd)
          3: begin
            if(open[bank]) $fatal(1,"activate on an open bank");
            if(closed[bank]<1) $fatal(1,"precharge time");
            row[bank]<=ma; open[bank]<=1; since[bank]<=0;
          end
          4: begin
            if(!open[bank] || !drive) $fatal(1,"write without a row or drive");
            for(i=0;i<4;i=i+1) if(!dqm[i]) chip[place][8*i+:8]<=dout[8*i+:8];
            if(ma[10]) begin open[bank]<=0; closed[bank]<=0; end
          end
          5: begin
            if(!open[bank] || since[bank]<0) $fatal(1,"read without a row");
            stage<=chip[place];
            if(ma[10]) begin open[bank]<=0; closed[bank]<=0; end
          end
          2: open<=0;
          1: if(open!=0) $fatal(1,"refresh with an open row");
          default: ;
        endcase
    end

    // The processor's side of the bus. It holds a request until the answer
    // and always leaves the bus idle for the clock before a fetch.
    reg valid=0,write=0,fetch=0; reg [31:0] addr=0,wdata=0,ahead=0; reg [3:0] mask=0;
    reg vertex=0,cmdreq=0;
    integer n=0,hits=0,quick=0,waited=0,launches=0,seed=1,gap=0,restarts=0,slow=0;
    reg [31:0] pc=32'h80001000; reg [31:0] hot;
    integer kind;
    // Reads answered while a line fill is still in flight: from another set,
    // from the arriving line's written words, or as a word arrives.
    // `inflight` runs from the miss to the last word; the request that
    // missed is not counted.
    integer during=0,missed=-1; reg inflight=0;
    always @(negedge clk) begin
        if(dut.perf_miss) begin inflight=1; missed=n; end
        else if(dut.fill_valid && dut.fill_col==7) inflight=0;
    end
`ifdef CACHE_AHEAD
    reg dhint=0; reg [31:0] dlook=0; integer dseed=11;
`endif
    // With the fetch port, only the fills the bus side asked for.
`ifdef CACHE_PORT
    wire busfill = dut.perf_miss && !dut.perf_fetch;
`else
    wire busfill = dut.perf_miss;
`endif
    // Settled in the middle of the clock, used just after its end.
    reg done=0,bad=0; reg [31:0] answer; integer up=0;
`ifdef CACHE_PORT
    // The fetch port (cache.fpr, `split`): a second requester, reading
    // cached memory while the bus above stores into the same lines. It holds
    // a request until the answer, as the processor does. `fetch_pc` names
    // the word it will ask for next about half the time, and the hint that
    // the lookup may go there (`bus_ahead`) is random while nothing is asked
    // and alternates while a request waits: the cache must answer rightly
    // whatever the hint says, and must not starve a request that keeps it
    // legal. An answer is checked against the model before this clock's
    // store on the bus is applied to it: the cache answers with every store
    // of an earlier clock and never with this clock's.
    reg pvalid=0,phint=0,pdone=0; reg [31:0] paddr=0,pnext=32'h80001000,panswer=0,plook=0;
    integer pn=0,pquick=0,pwaited=0,pgap=0,pduring=0,prestarts=0,pseed=7;
    task pchoose; begin
        // Mostly the next word, sometimes anywhere the bus side also goes.
        if(($random(pseed)&7)<5) pnext=paddr+4;
        else pnext=32'h80001000+(($random(pseed)&3)*`WAY)+(($random(pseed)&1023)<<2);
    end endtask
`endif
    initial begin
        for(i=0;i<2097152;i=i+1) begin chip[i]=i*32'h9e3779b1; model[i]=i*32'h9e3779b1; end
        for(i=0;i<4;i=i+1) begin since[i]=0; closed[i]=9; end
        force dut.pix=clk; force dut.video_reset=rst;
        force dut.bus_valid=valid; force dut.bus_write=write; force dut.bus_addr=addr;
        force dut.bus_wdata=wdata; force dut.bus_mask=mask; force dut.bus_fetch=fetch;
`ifdef CACHE_PORT
        force dut.bus_atomic=1'b0; force dut.pc=ahead; force dut.cpu_rst=rst;
        force dut.fetch_pc=plook; force dut.bus_ahead=phint;
        force dut.fetch_valid=pvalid; force dut.fetch_addr=paddr;
`else
        force dut.bus_atomic=1'b0; force dut.pc=ahead; force dut.fetch_pc=ahead; force dut.bus_ahead=1'b0; force dut.cpu_rst=rst;
`endif
`ifdef CACHE_AHEAD
        force dut.data_look=dlook; force dut.data_ahead=dhint;
`endif
        force dut.vertex_req=vertex; force dut.vertex_addr=32'h80123450; force dut.cmd_req=cmdreq; force dut.cmd_addr=16'h4321;
        repeat(4) @(negedge clk); rst=0;
        repeat(6000000) @(negedge clk);
        $fatal(1,"timeout after %d",n);
    end
    // A B A C A B map to one set. The third access must protect A
    // from C. Check the fill pulse rather than assuming a hit latency.
`ifdef CACHE_TWO_WAY
    integer fills=0;
    always @(negedge clk) if(!rst && busfill) fills=fills+1;
`endif
`ifdef CACHE_KEEP
    // Stores kept in the cache (cache.fpr, `keep`). The chip no longer has
    // every store, so three things are checked instead of one:
    //  - every read still matches the model, as always;
    //  - bank 3 is written at once: at each device launch the chip holds the
    //    bank 3 words this bench stores to, and at the end all of bank 3;
    //  - nothing is lost: after the random requests, one read in each of 256
    //    lines nobody used pushes every line out of either cache, and then
    //    the whole chip must equal the model.
    // (512 lines for the two-way cache: two in each of its 256 sets.)
`ifdef CACHE_WIDE
    // Ways of 16 KiB: 512 sets, two reads in each.
    `define LAST 61024
`elsif CACHE_TWO_WAY
    `define LAST 60512
`else
    `define LAST 60256
`endif
    integer linewrites=0,keptstores=0,latefills=0,j;
    reg [31:0] spot;
    always @(negedge clk) if(!rst) begin
        if(dut.flush_done) linewrites=linewrites+1;
        if(busfill && write && valid) latefills=latefills+1;
    end
`else
    `define LAST 60000
`endif
    task choose; begin
`ifdef CACHE_KEEP
        if(n>=60000) begin
            gap=0; fetch=0; write=0; mask=15; addr=32'h80100000+((n-60000)<<5);
        end else
`endif
`ifdef STORE_QUEUE
        // Cold word: a full younger store can answer immediately. A younger
        // byte write must prevent an older full-word bypass. The model checks
        // both values and the final image after the queue drains.
        if(n>=8 && n<=14) begin
            gap=0; addr=32'h80044000; fetch=0; mask=15;
            write=1; wdata=32'h11223344;
            case(n)
                9: wdata=32'h55667788;
                10,13: write=0;
                12: begin mask=2; wdata=32'h0000aa00; end
                14: begin addr=32'h10004004; launches=launches+1; end
            endcase
        end else
`endif
        begin
        kind=$random(seed)&15;
        hot=32'h80001000+(($random(seed)&3)*`WAY)+(($random(seed)&1023)<<2);
        write=0; fetch=0; mask=15; wdata=$random(seed);
        if(kind<8) begin
            fetch=1; pc=(kind<6) ? pc+4 : hot; addr=pc;
        end else if(kind<11) addr=hot;
        else if(kind<13) begin addr=hot; write=1; mask=$random(seed); end
        else if(kind==13) begin
            // Uncached commands, the first cached byte of the page tail and the last uncached.
            case($random(seed)&3)
              0: addr=32'h806b0000; 1: addr=32'h806afff0; 2: addr=32'h806ff000; default: addr=32'h807a8000;
            endcase
            addr=addr+(($random(seed)&3)<<2); write=$random(seed);
        end
        else if(kind==14) begin addr=32'h20000000+(($random(seed)&63)<<2); write=1; end
        else begin addr=32'h10004004; write=1; launches=launches+1; end
        end
    end endtask
    always @(negedge clk) begin
`ifdef CACHE_PORT
        pdone=dut.fetch_ack; panswer=dut.fetch_rdata;
`endif
        done=dut.ack; answer=dut.rdata; bad=dut.fault;
        up=up+1;
      if(!rst && up>STARTED) begin
        vertex=vertex ? !dut.vertex_done : ($random(seed)&63)==0;
        cmdreq=cmdreq ? !(dut.cmd_valid && dut.cmd_index==19) : ($random(seed)&127)==0;
      end
    end
    // Drive just after the rising edge, as the registers of the CPU would.
    always @(posedge clk) begin #0.2; if(!rst) begin
`ifdef CACHE_PORT
        if(pvalid && pdone) begin
            if(panswer!==model[paddr[22:2]])
                $fatal(1,"fetch port %0d: %h read %h, expected %h",pn,paddr,panswer,model[paddr[22:2]]);
            if(pwaited==0) pquick=pquick+1;
            if(inflight) pduring=pduring+1;
            pvalid=0; pn=pn+1; pwaited=0; pgap=$random(pseed)&3; phint=$random(pseed);
            pchoose;
        end else if(pvalid) begin
            pwaited=pwaited+1; phint=!phint;
            if(pwaited>3000) $fatal(1,"fetch port %0d: no answer at %h",pn,paddr);
            // A reset processor drops its request.
            if(pwaited==4 && ($random(pseed)&255)==0) begin pvalid=0; pwaited=0; prestarts=prestarts+1; pchoose; end
        end else if(pgap!=0) begin pgap=pgap-1; phint=$random(pseed); end
`ifdef CACHE_KEEP
        // The port rests while the last reads push the kept lines out. The
        // two ways share one "used last" bit a set: a port hit between the
        // two push-out reads of a set turns the second onto the first's line
        // and a kept line stays in, so the chip misses its stores. That is
        // this check's assumption failing, not the cache losing a store.
        else if(up>STARTED && n<60000) begin paddr=pnext; pvalid=1; end
`else
        else if(up>STARTED) begin paddr=pnext; pvalid=1; end
`endif
`endif
        if(valid && done) begin
            if(bad) $fatal(1,"fault at %h",addr);
            if(addr[31]) begin
                if(write) begin
                    for(i=0;i<4;i=i+1) if(mask[i]) model[addr[22:2]][8*i+:8]=wdata[8*i+:8];
`ifdef CACHE_KEEP
                    if(addr[22:21]!=3 && !(dut.mem_req && dut.mem_write)) keptstores=keptstores+1;
`endif
                end else if(answer!==model[addr[22:2]])
                    $fatal(1,"%d: %h read %h, expected %h",n,addr,answer,model[addr[22:2]]);
                if(!write && inflight && n!=missed) during=during+1;
                if(waited==0) quick=quick+1; else if(waited==1) hits=hits+1; else slow=slow+waited+1;
            end else if(addr[28] && !addr[29] && dut.mem_req && dut.mem_write) $fatal(1,"device passed a buffered store");
`ifdef CACHE_KEEP
            // A launch: what the engines would read is in the chip.
            if(!addr[31] && addr[28] && !addr[29]) for(j=0;j<16;j=j+1) begin
                case(j>>2)
                  0: spot=32'h806b0000; 1: spot=32'h806afff0; 2: spot=32'h806ff000; default: spot=32'h807a8000;
                endcase
                spot=spot+((j&3)<<2);
                if(chip[spot[22:2]]!==model[spot[22:2]]) $fatal(1,"launch %0d: bank 3 word %h is not in the chip",n,spot);
            end
`endif
`ifdef STORE_QUEUE
            if(n==10 && waited!=0) $fatal(1,"full word was not forwarded in one clock");
            if(n==14) $display("PASS youngest store, partial-byte merge and device drain");
`endif
            valid=0; n=n+1; waited=0; gap=$random(seed)&3;
`ifdef CACHE_TWO_WAY
            if(n==1) fills=0;
            if(n>=2 && n<=7 && fills != (n==2 ? 1 : n<=4 ? 2 : n<=6 ? 3 : 4))
                $fatal(1,"LRU request %d unexpected fill count %d",n-1,fills);
            if(n==7) $display("PASS two-way A B A C A B, four fills");
            if(n<=6) begin
                // A way is 8 KiB: these three share a set.
                addr=32'h80002000 + (n==2 || n==6 ? `WAY : n==4 ? 2*`WAY : 0);
                write=0; fetch=1; gap=40;
            end else choose;
`else
            choose;
`endif
            ahead=fetch ? addr : $random(seed);
            if(n==`LAST) gap=400;
`ifdef CACHE_KEEP
            // After the first of the reads that push lines out, not before
            // it: the last random request may be a bank 3 store that is still
            // in the store buffer when it is answered, and that read's fill
            // waits for it. (Checked at 60000 until the two-way cache grew to
            // 16 KiB; that it passed then was the luck of the sequence.)
            if(n==60001) begin
                for(i=1572864;i<2097152;i=i+1) if(chip[i]!==model[i]) $fatal(1,"bank 3 differs at %h before the lines are pushed out",i);
            end
`endif
        end else if(valid) begin
            waited=waited+1;
            if(waited>3000) $fatal(1,"%d: no answer at %h",n,addr);
            // A restart drops the request. Its late answer must go nowhere.
            if(n>14 && waited==4 && ($random(seed)&255)==0) begin
                valid=0; waited=0; restarts=restarts+1; gap=$random(seed)&3; if(!write || !addr[31]) choose; else begin write=0; end
                ahead=addr;
            end
        end else if(gap!=0) begin
            gap=gap-1;
            if(gap==0 && n>=`LAST) begin
                for(i=0;i<2097152;i=i+1) if(chip[i]!==model[i]) $fatal(1,"memory differs at %h",i);
`ifdef CACHE_KEEP
`ifdef CACHE_KEEP_HIT
                // Only stores that find their line stay; none fills one.
                // Fewer stay then: this bench's four regions share their sets.
                if(latefills!=0) $fatal(1,"%0d fills for a store",latefills);
                latefills=200; keptstores=keptstores+2000;
`endif
                if(keptstores<3000 || linewrites<500 || latefills<200)
                    $fatal(1,"kept stores: %0d stayed in the cache, %0d lines written, %0d fills for a store",keptstores,linewrites,latefills);
`ifdef CACHE_KEEP_HIT
                $display("PASS kept stores: %0d stayed in the cache, %0d lines written back, none filled first, bank 3 in the chip at every launch",keptstores-2000,linewrites);
`else
                $display("PASS kept stores: %0d stayed in the cache, %0d lines written back, %0d fills for a store, bank 3 in the chip at every launch",keptstores,linewrites,latefills);
`endif
`endif
                $display("PASS cache: %0d requests, %0d one-clock, %0d two-clock, %0d device launches, %0d restarts",n,quick,hits,launches,restarts);
                $display("other requests took %0d clocks each",slow/(n-quick-hits+1));
                if(during<1000) $fatal(1,"only %0d reads were answered during a burst",during);
                $display("PASS %0d reads answered while a line was arriving",during);
`ifdef CACHE_PORT
                if(pn<20000 || pquick<2000 || pduring<500)
                    $fatal(1,"fetch port: %0d answers, %0d in one clock, %0d during a burst",pn,pquick,pduring);
                $display("PASS fetch port: %0d answers, %0d in one clock, %0d while a line was arriving, %0d restarts",pn,pquick,pduring,prestarts);
`endif
                $finish;
            end
        end else if(up>STARTED) valid=1;
`ifdef CACHE_PORT
        plook=($random(pseed)&1) ? pnext : ahead;
`endif
`ifdef CACHE_AHEAD
        // The look ahead for data (cache.fpr, `ports`): half the time the
        // address the bus asks for next or is asking for, else anything; the
        // hint is random while the bus is idle and alternates while a request
        // waits. The cache must answer rightly whatever these say.
        dlook=($random(dseed)&1) ? addr : $random(dseed);
        if(valid) dhint=!dhint; else dhint=$random(dseed);
`endif
    end end
endmodule
