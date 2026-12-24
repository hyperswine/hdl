// 1024x600 indexed SDRAM scanout. The display reads bank 3 one page
// (one line) ahead. The rasterizer retains its private 128x128 buffers.
module wide_scanout(input clk,rst,pix,video_reset,
    input select_sound,io_write,input [31:0] io_addr,io_wdata,
    output [31:0] sound_rdata,output sound_fault,
    input [13:0] cpu_point,output [13:0] point,
    input [15:0] read0,read1,read2,read3,
    input [31:0] dq_in,input scanning,tile_done,input [4:0] tile_col,
    output tile_req,output [13:0] tile_addr,output [31:0] tile_word,
    output reg line_req,output reg [10:0] line_row,
    input line_ack,line_valid,input [7:0] line_col,
    output [23:0] rgb,output reg de,hs,vs,hdmi_enabled);

    // Render into one bank while the SDRAM controller drains the other.
    // A transfer owns its source until the last row precharges.
    reg copying,dest,source;
    reg [9:0] row;
    reg [2:0] tile;
    reg [5:0] local_y;
    reg [1:0] target;
    reg [31:0] overlap;
    // The output switch is independent of the tile engine and page flips.
    // Keep scanout running so a headless desktop can still present frames.
    wire hdmi_reg=io_addr[11:2]==4;
    reg hdmi_request;
    reg [1:0] request_sync,enabled_sync;
    wire write=select_sound && io_write && !sound_fault;
    always @(posedge clk) begin
        if(rst) begin
            hdmi_request<=1; enabled_sync<=3;
        end else begin
            if(write && hdmi_reg) hdmi_request<=io_wdata[0];
            enabled_sync<={enabled_sync[0],hdmi_enabled};
        end
    end
    assign point=copying ? {1'b0,local_y,tile_col,2'b0} : cpu_point;
    assign tile_req=copying;
    assign tile_addr={dest,row,tile};
    assign tile_word=source ? {read3[15:8],read2[15:8],read1[15:8],read0[15:8]} :
                              {read3[7:0],read2[7:0],read1[7:0],read0[7:0]};
    always @(posedge clk) begin
        if(rst) begin
            copying<=0; target<=0; overlap<=0;
        end else if(copying) begin
            if(scanning) overlap<=overlap+1'b1;
            if(tile_done) begin
                row<=row+1'b1;
                local_y<=local_y+1'b1;
                if(local_y==59) copying<=0;
            end
        end else if(write && !hdmi_reg) begin
            if(io_addr[2]) begin
                {source,dest,row,tile}<=io_wdata[14:0];
                copying<=1; local_y<=0;
            end else target<=io_wdata[1:0];
        end
    end
    // Toggle and held payload crossings. The controller has a full
    // scanline to service a request. Count late responses for diagnostics.
    reg request,epoch;
    reg [10:0] next_line;
    reg [2:0] req_sync,frame_sync;
    reg [15:0] frames,misses;
    reg fetching;
    reg [31:0] signature,completed,last;
    reg [1:0] shown,reported,front;
    reg [1:0] active_page;
    always @(posedge clk)
        if(rst) active_page<=0;
        else if(frame_sync[2]!=frame_sync[1]) active_page<=front;
    assign sound_fault=!hdmi_reg && (io_addr[11:2]>3 || (io_write && (io_addr[3] || copying)));
    assign sound_rdata=hdmi_reg ? {30'd0,enabled_sync[1],hdmi_request} :
                       io_addr[3:2]==3 ? overlap : io_addr[3] ? {16'd0,misses} :
                       io_addr[2] ? last : {frames,10'd0,1'b1,active_page,reported,copying};
    always @(posedge clk) begin
        if(rst) begin
            line_req<=0; req_sync<=0; frame_sync<=0; frames<=0;
            fetching<=0; misses<=0; reported<=0; last<=0;
        end else begin
            req_sync<={req_sync[1:0],request};
            frame_sync<={frame_sync[1:0],epoch};
            if(frame_sync[2]!=frame_sync[1]) begin
                frames<=frames+1'b1;
                last<=completed; reported<=shown;
            end
            if(line_ack) line_req<=0;
            if(line_valid && &line_col) fetching<=0;
            if(req_sync[2]!=req_sync[1]) begin
                if(fetching) misses<=misses+1'b1;
                else begin line_req<=1; line_row<=next_line; fetching<=1; end
            end
        end
    end
    reg [31:0] lines [0:511];
    always @(posedge clk)
        if(line_valid) lines[{line_row[0],line_col}]<=dq_in;

    // 48.6 MHz / (1312 * 624), negative H sync, positive V sync.
    reg [10:0] x;
    reg [9:0] y;
    reg [1:0] target_d,target_q;
    reg [31:0] pixels;
    reg [1:0] lane;
    reg [23:0] palette [0:255];
    initial $readmemh("palette.hex",palette);
    reg [23:0] color;
    reg [2:0] timing;
    assign rgb=front[1] ? color : 24'h111d32;
    always @(posedge pix) begin
        request_sync<={request_sync[0],hdmi_request};
        target_d<=target; target_q<=target_d;
        pixels<=lines[{y[0],x[9:2]}];
        lane<=x[1:0];
        color<=palette[pixels[lane*8+:8]];
        timing<={x<1024 && y<600,!(x>=1072 && x<1168),y>=603 && y<613};
        {de,hs,vs}<=timing;
        if(video_reset) begin
            request_sync<=3; hdmi_enabled<=1;
            x<=0; y<=0; request<=0; epoch<=0; front<=0; shown<=0;
            signature<=0; completed<=0; timing<=2; de<=0; hs<=1; vs<=0;
        end else begin
            if(x==1311) begin x<=0; y<=y==623 ? 0 : y+1'b1; end
            else x<=x+1'b1;
            if(x==0 && (y<599 || y==623) && front[1]) begin
                request<=!request;
                next_line<={front[0],y==623 ? 10'd0 : y+1'b1};
            end
            if(de) signature<={signature[26:0],signature[31:27]}+{8'd0,rgb};
            if(x==0 && y==600) begin
                hdmi_enabled<=request_sync[1];
                front<=target_q; shown<=front; epoch<=!epoch;
                completed<=signature; signature<=0;
            end
        end
    end
endmodule
