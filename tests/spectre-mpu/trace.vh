// Intent: the retirement trace, shared by the benches that run a program on
// the processor (mpu_tb.v, trace_tb.v). Included inside the bench's module,
// which names the system `dut` and its clock `clk`.
    // +trace=FILE writes what the processor did, in order and without
    // times, for tools/spectre-mpu/trace_compare.py: the reference that a
    // different processor running the same ROM must reproduce (milestone 1
    // of docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md).
    //   R pc length instruction rd value   an instruction retires (rd 00: none written)
    //   L address data                     a data read is answered
    //   S address mask data                a data write is accepted
    //   F address                          a data access faults
    //   T interrupt cause pc value         a trap is entered
    integer trace=0;
    reg [8*256-1:0] trace_name;
    // The register file takes the value in the clock after retirement
    // (components/improved-rv32imac/registers.fpr): the R line waits for it,
    // and is written before anything else that clock.
    reg retired=0, wrote=0;
    reg [31:0] retired_pc, retired_insn;
    reg retired_short;
    initial if($value$plusargs("trace=%s",trace_name)) trace=$fopen(trace_name,"w");
    always @(posedge clk) if(trace!=0 && !dut.cpu_rst) begin
        if(retired) $fwrite(trace,"R %h %0d %h %h %h\n",retired_pc,retired_short?2:4,retired_insn,
            wrote?retired_insn[11:7]:5'd0,wrote && retired_insn[11:7]!=0?dut.cpu.wb:32'd0);
        retired<=dut.cpu.retire; wrote<=dut.cpu.rf_write;
        retired_pc<=dut.pc; retired_insn<=dut.instruction; retired_short<=dut.cpu.short_insn;
        if(dut.bus_valid && dut.ack && !dut.bus_fetch) begin
            if(dut.fault) $fwrite(trace,"F %h\n",dut.bus_addr);
            else if(dut.bus_write) $fwrite(trace,"S %h %h %h\n",dut.bus_addr,dut.bus_mask,dut.bus_wdata);
            else $fwrite(trace,"L %h %h\n",dut.bus_addr,dut.rdata);
        end
        if(dut.cpu.trap_enter) $fwrite(trace,"T %b %0d %h %h\n",dut.cpu.trap_interrupt,dut.trap_cause,dut.pc,dut.cpu.trap_value);
    end
