module top(input clk_27m, output [5:0] led, output uart_tx,
    output O_sdram_clk,O_sdram_cke,O_sdram_cs_n,O_sdram_cas_n,O_sdram_ras_n,O_sdram_wen_n,
    output [3:0] O_sdram_dqm, output [10:0] O_sdram_addr, output [1:0] O_sdram_ba,
    inout [31:0] IO_sdram_dq);
    wire clk, clk_sdram, locked;
    sdram_pll #(.FBDIV_SEL(8), .ODIV_SEL(32)) clocks(.clk_27m(clk_27m),
        .clk_core(clk),.clk_sdram(clk_sdram),.pll_lock(locked));
    reg [2:0] reset_sync = 7;
    always @(posedge clk or negedge locked)
        if (!locked) reset_sync <= 7;
        else reset_sync <= {reset_sync[1:0],1'b0};
    wire rst = reset_sync[2];
    wire bus_valid, bus_write, halted;
    wire [31:0] bus_addr, bus_wdata, pc;
    wire [3:0] bus_mask, trap_cause;
    wire boot = bus_addr[31:13] == 0;
    wire ram = bus_addr[31:23] == 9'h100;
    wire status_port = bus_addr[31:2] == (32'h10000000 >> 2);
    reg [31:0] boot_rom [0:2047];
    initial $readmemh("boot.hex", boot_rom);
    reg [31:0] boot_data;
    always @(posedge clk) boot_data <= boot_rom[bus_addr[12:2]];

    wire ram_ready, ram_done;
    wire [31:0] ram_data;
    reg pending;
    wire ram_req = bus_valid && ram && !pending;
    always @(posedge clk)
        if (rst || ram_done) pending <= 0;
        else if (ram_req && ram_ready) pending <= 1;
    sdram_memory #(.FREQ(27000000)) memory(.clk(clk),.clk_sdram(clk_sdram),.reset(rst),
        .req(ram_req),.write(bus_write),.address(bus_addr[22:2]),.wdata(bus_wdata),.mask(bus_mask),
        .ready(ram_ready),.done(ram_done),.rdata(ram_data),.*);

    reg local_ack;
    always @(posedge clk)
        if (rst) local_ack <= 0;
        else local_ack <= bus_valid && !ram && !local_ack;
    wire fault = (!ram && !boot && !status_port) || (boot && bus_write);
    reg [7:0] status;
    always @(posedge clk)
        if (rst) status <= 0;
        else if (bus_valid && local_ack && bus_write && status_port && bus_mask[0]) status <= bus_wdata[7:0];
    wire [7:0] report = halted ? {4'he,trap_cause} : status;
    assign led = ~report[5:0];
    rv_report serial(.clk(clk),.rst(rst),.code(report),.tx(uart_tx));
    rv32imac core(.ack(ram ? ram_done : local_ack), .rdata(ram ? ram_data : boot ? boot_data : {24'b0,status}),.*);
endmodule
