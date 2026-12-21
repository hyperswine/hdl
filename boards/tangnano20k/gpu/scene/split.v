// Keep the second PLL free for 243 MHz video. Use a dedicated LUT as the
// forwarding buffer. Inverting this edge corrupted burst reads on the board.
module split_clocks(input clk_27m, output clk,rst,cpu_clk,cpu_rst,O_sdram_clk);
    wire locked;
    rPLL #(.FCLKIN("27"), .IDIV_SEL(8), .FBDIV_SEL(31), .ODIV_SEL(8),
           .DYN_SDIV_SEL(2), .CLKOUTD_SRC("CLKOUT"), .DEVICE("GW2AR-18C")) pll(
        .CLKIN(clk_27m), .CLKOUT(cpu_clk), .CLKOUTD(clk), .LOCK(locked),
        .CLKFB(1'b0), .RESET(1'b0), .RESET_P(1'b0),
        .IDSEL(6'd0), .FBDSEL(6'd0), .ODSEL(6'd0),
        .PSDA(4'd0), .DUTYDA(4'd0), .FDLY(4'd0));
    LUT1 #(.INIT(2'b10)) forward_clock(.I0(clk),.F(O_sdram_clk));
    reg [2:0] slow_reset,fast_reset;
    always @(posedge clk or negedge locked)
        if (!locked) slow_reset <= 7; else slow_reset <= slow_reset >> 1;
    always @(posedge cpu_clk or negedge locked)
        if (!locked) fast_reset <= 7; else fast_reset <= fast_reset >> 1;
    assign rst = slow_reset[0];
    assign cpu_rst = fast_reset[0];
endmodule

// Local code/stack accesses never cross the bridge. For everything else
// hold a single registered payload until the returning toggle is observed.
module split_master(input clk,rst,cpu_clk,cpu_rst,ack,fault,input [31:0] rdata,
    output reg bus_valid,output bus_write,output [31:0] bus_addr,bus_wdata,
    output [3:0] bus_mask,output halted,output [3:0] trap_cause,output [31:0] pc,
    output [47:0] vx,vy);
    wire valid,wr,ext_valid,ext_retire;
    wire [31:0] addr,data,rom,ram,a,instruction;
    wire [3:0] mask;
    wire boot = addr[31:13]==0 && !wr;
    wire fast = addr[31:16]==16'h2000;
    reg local_ack,from_ram,req,done,busy,remote_ack;
    reg [68:0] payload,command;
    reg [32:0] reply,response;
    (* async_reg="true",keep=1 *) reg [1:0] rq,ak;
    local_memory mem(.clk(cpu_clk),.addr(addr[13:2]),.data(data),.rom(rom),.ram(ram),
        .we(valid && fast && wr && !local_ack ? mask : 4'b0));
    rv32imac core(.clk(cpu_clk),.rst(cpu_rst),.ack(local_ack || remote_ack),
        .fault(remote_ack && response[32]),.rdata(local_ack ? (from_ram ? ram : rom) : response[31:0]),
        .bus_valid(valid),.bus_write(wr),.bus_addr(addr),.bus_wdata(data),.bus_mask(mask),
        .pc(pc),.halted(halted),.trap_cause(trap_cause),.a(a),.instruction(instruction),
        .ext_valid(ext_valid),.ext_retire(ext_retire));
    // A vector result remains stable throughout a subsequent MMIO read.
    shader vertex(.clk(cpu_clk),.rst(cpu_rst),.a(a),.instruction(instruction),
        .ext_valid(ext_valid),.ext_retire(ext_retire),.vx(vx),.vy(vy));
    always @(posedge cpu_clk) begin
        if (cpu_rst) begin
            req<=0; busy<=0; ak<=0; remote_ack<=0; local_ack<=0;
        end else begin
            ak <= {ak[0],done};
            local_ack <= valid && (boot || fast) && !local_ack;
            from_ram <= fast;
            remote_ack <= 0;
            if (valid && !boot && !fast && !busy && !remote_ack) begin
                payload <= {addr,data,mask,wr};
                req <= !req;
                busy <= 1;
            end
            if (busy && req==ak[1]) begin
                response <= reply;
                remote_ack <= 1;
                busy <= 0;
            end
        end
    end
    assign {bus_addr,bus_wdata,bus_mask,bus_write}=command;
    always @(posedge clk) begin
        if (rst) begin rq<=0; done<=0; bus_valid<=0; end
        else begin
            rq <= {rq[0],req};
            if (!bus_valid && rq[1]!=done) begin
                command <= payload;
                bus_valid <= 1;
            end
            if (bus_valid && ack) begin
                reply <= {fault,rdata};
                bus_valid <= 0;
                done <= rq[1];
            end
        end
    end
endmodule
