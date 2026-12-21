// A complete indexed snapshot is copied only in vertical blank. Software
// issues present when the GPU is idle and waits before reusing the banks.
module scanout(input clk,rst,pix,video_reset,
    input select_sound,io_write,input [31:0] io_addr,
    output [31:0] sound_rdata,output sound_fault,
    input [13:0] cpu_point,output [13:0] point,
    input [15:0] read0,read1,read2,read3,
    output [23:0] rgb,output reg de,hs,vs);
    reg [9:0] x,y;
    reg epoch;
    reg [31:0] signature,completed;
    // Producer and display have independent clocks. The toggling epoch
    // crosses two synchronizers before the stable result is sampled.
    reg [2:0] sync;
    reg [15:0] frames;
    reg [31:0] last;
    reg waiting,copying,phase,valid;
    reg [11:0] source;
    wire tick=sync[2]^sync[1];
    wire busy=waiting|copying;
    assign point=copying ? {source,2'b00} : cpu_point;
    assign sound_fault=io_addr[11:2]>1 || (io_write && io_addr[2]);
    assign sound_rdata=io_addr[2] ? last : {frames,14'b0,valid,busy};
    always @(posedge clk) begin
        if(rst) begin
            sync<=0; frames<=0; last<=0; waiting<=0; copying<=0; phase<=0;
            source<=0; valid<=0;
        end else begin
            sync<={sync[1:0],epoch};
            if(select_sound && io_write && !sound_fault && !busy) waiting<=1;
            if(tick) begin
                frames<=frames+1'b1;
                last<=completed;
                if(waiting) begin
                    waiting<=0; copying<=1; phase<=0; source<=0;
                end
            end
            if(copying) begin
                phase<=!phase;
                if(phase) begin
                    source<=source+1'b1;
                    if(&source) begin copying<=0; valid<=1; end
                end
            end
        end
    end

    // Read the interleaved lanes after one synchronous RAM read.
    reg [31:0] display [0:4095];
    always @(posedge clk)
        if(copying && phase)
            display[source]<={read3[7:0],read2[7:0],read1[7:0],read0[7:0]};

    // Negative sync VGA timing. 128x128 at integer 3x scale is centered
    // in 640x480. Count repetitions instead of dividing by three.
    wire in_box=x>=128 && x<512 && y>=48 && y<432;
    reg [6:0] u,v;
    reg [1:0] repeat_x,repeat_y;
    reg [1:0] ready;
    reg [31:0] line_word;
    reg [1:0] lane;
    reg draw;
    reg [2:0] timing;
    reg [23:0] palette [0:255];
    initial $readmemh("palette.hex",palette);
    reg [23:0] color;
    reg show;
    wire [7:0] index=line_word[lane*8+:8];
    assign rgb=show ? color : 24'h111d32;
    always @(posedge pix) begin
        line_word<=display[{v,u[6:2]}];
        lane<=u[1:0];
        color<=palette[index];
        timing<={x<640 && y<480,!(x>=656 && x<752),!(y>=490 && y<492)};
        {de,hs,vs}<=timing;
        draw<=ready[1] && in_box;
        show<=draw;
        if(video_reset) begin
            x<=0; y<=0; u<=0; v<=0; repeat_x<=0; repeat_y<=0;
            ready<=0; epoch<=0; completed<=0; signature<=0;
            draw<=0; show<=0; timing<=3; de<=0; hs<=1; vs<=1;
        end else begin
            ready<={ready[0],valid};
            if(x==799) begin
                x<=0;
                y<=y==524 ? 0 : y+1'b1;
                if(y>=48 && y<432) begin
                    if(repeat_y==2) begin v<=v+1'b1; repeat_y<=0; end
                    else repeat_y<=repeat_y+1'b1;
                end
            end else x<=x+1'b1;
            if(in_box) begin
                if(repeat_x==2) begin u<=u+1'b1; repeat_x<=0; end
                else repeat_x<=repeat_x+1'b1;
            end
            // Observable check of every active pixel at the encoder inputs.
            if(de) signature<={signature[26:0],signature[31:27]}+{8'b0,rgb};
            if(x==0 && y==480) begin
                epoch<=!epoch;
                completed<=signature;
                signature<=0;
            end
        end
    end
endmodule
