// Intent: the jump-target decoder of the fetch unit
// (components/pipelined-rv32imac/target.fpr) against the expander, for all
// 65,536 halfwords, and against the JAL and branch formats for random
// four-byte words. A guessed jump is not checked when it executes, so the
// decoder has to be right for every word.
module target_tb;
    reg [31:0] word=0;
    wire jal,branch; wire [31:0] offset,e;
    rv_target dut(.word(word),.jal(jal),.branch(branch),.offset(offset),.expanded(e));
    wire [31:0] j_of_e={{12{e[31]}},e[19:12],e[20],e[30:21],1'b0};
    wire [31:0] b_of_e={{20{e[31]}},e[7],e[30:25],e[11:8],1'b0};
    wire [31:0] j_of_w={{12{word[31]}},word[19:12],word[20],word[30:21],1'b0};
    wire [31:0] b_of_w={{20{word[31]}},word[7],word[30:25],word[11:8],1'b0};
    integer h,n,jumps=0,branches=0,k;
    initial begin
        for(h=0;h<65536;h=h+1) if(h[1:0]!=2'b11) begin
            word={$random,h[15:0]}; #1;
            if(jal!==(e[6:0]==7'h6f) || branch!==(e[6:0]==7'h63)) $fatal(1,"halfword %h: jal %b branch %b, expanded %h",h[15:0],jal,branch,e);
            if(jal && offset!==j_of_e) $fatal(1,"halfword %h: jump offset %h, expanded %h gives %h",h[15:0],offset,e,j_of_e);
            if(branch && offset!==b_of_e) $fatal(1,"halfword %h: branch offset %h, expanded %h gives %h",h[15:0],offset,e,b_of_e);
            jumps=jumps+jal; branches=branches+branch;
        end
        if(jumps==0 || branches==0) $fatal(1,"no compressed jumps or branches seen");
        for(n=0;n<2000000;n=n+1) begin
            word=$random; k=n%4;
            word[1:0]=2'b11;
            if(k==0) word[6:0]=7'h6f;
            if(k==1) word[6:0]=7'h63;
            #1;
            if(jal!==(word[6:0]==7'h6f) || branch!==(word[6:0]==7'h63)) $fatal(1,"word %h: jal %b branch %b",word,jal,branch);
            if(jal && offset!==j_of_w) $fatal(1,"word %h: jump offset %h",word,offset);
            if(branch && offset!==b_of_w) $fatal(1,"word %h: branch offset %h",word,offset);
        end
        $display("PASS jump targets: all halfwords (%0d jumps, %0d branches) and 2000000 words",jumps,branches);
        $finish;
    end
endmodule
