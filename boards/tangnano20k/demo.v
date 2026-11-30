// Select one emitted example at synthesis with -Ddemo_<example>.
// Only the oscillator and the six active-low LEDs are used.
module demo(input wire clk, output wire [5:0] led);
    reg [30:0] timer = 0;
    always @(posedge clk)
        timer <= timer + 1'b1;

    wire [7:0] sample = timer[30:23];
    wire slow_clk = timer[21];
    reg slow_reset = 1;
    always @(posedge slow_clk)
        slow_reset <= 0;

    reg reset = 1;
    always @(posedge clk)
        reset <= 0;

    wire [5:0] display;
    assign led = ~display;

`ifdef demo_fulladder
    wire sum, carry;
    full_adder dut(.a(sample[0]), .b(sample[1]), .cin(sample[2]), .sum(sum), .cout(carry));
    assign display = {sample[2:0], 1'b0, carry, sum};
`elsif demo_rippleadder
    wire [3:0] sum;
    wire carry;
    ripple_adder_4 dut(.a(sample[3:0]), .b(sample[7:4]), .cin(1'b0), .sum(sum), .cout(carry));
    assign display = {1'b0, carry, sum};
`elsif demo_counter
    wire [7:0] count;
    counter_8 dut(.clk(slow_clk), .rst(slow_reset), .en(1'b1), .count(count));
    assign display = count[5:0];
`elsif demo_shiftreg
    wire [3:0] q;
    shift_reg_4 dut(.clk(slow_clk), .rst(slow_reset), .shift(1'b1), .din(sample[0]), .q(q));
    assign display = {2'b0, q};
`elsif demo_trafficlight
    wire green, yellow, red;
    traffic_light dut(.clk(slow_clk), .rst(slow_reset), .green(green), .yellow(yellow), .red(red));
    assign display = {3'b0, red, yellow, green};
`elsif demo_alu
    wire [7:0] result;
    wire zero, neg;
    alu_8 dut(.op(sample[2:0]), .a(sample), .b(8'd3), .result(result), .zero(zero), .neg(neg));
    assign display = {neg, zero, result[3:0]};
`elsif demo_pwm
    wire pwm;
    pwm_4 dut(.clk(clk), .rst(reset), .duty(sample[3:0]), .pwm_out(pwm));
    assign display = {1'b0, sample[3:0], pwm};
`elsif demo_uart
    wire tx, busy;
    uart_tx dut(.clk(slow_clk), .rst(slow_reset), .start(1'b1), .data(8'h55), .tx(tx), .busy(busy));
    assign display = {4'b0, busy, tx};
`elsif demo_rv32cpu
    wire [31:0] x1;
    rv32_cpu dut(.clk(slow_clk), .rst(slow_reset), .x1(x1));
    assign display = x1[5:0];
`elsif demo_blinky_tn20k
    wire [5:0] active_low;
    blinky_tn20k dut(.clk(clk), .rst(reset), .led(active_low));
    assign display = ~active_low;
`endif
endmodule
