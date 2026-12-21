module top(output [5:0] led,output uart_tx);
 assign led = 6'b111111;
 assign uart_tx = 1'b1;
endmodule
