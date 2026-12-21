// Screen-space front end for Graphics.qa. The independent scene profile
// retains the world-space camera and its large, fixed bin directories.
module triangle_stream(
    input clk,rst,select_plic,io_write,input [31:0] io_addr,io_wdata,
    input [3:0] io_mask,output reg [31:0] plic_rdata,output plic_fault,
    output vertex_req,output [31:0] vertex_addr,input vertex_done,input [31:0] ram_data,
    output bin_req,output reg [15:0] bin_slot,output reg [31:0] bin_word,
    input bin_done,input [4:0] tile_col,input scanning);

    localparam IDLE=0,READ=1,FILTER=2,CHECK=3,FETCH=4,BOX=5,CLIP=6,
               EDGE=7,MUL=8,SUM=9,EMIT=10,NEXT=11;
    reg [3:0] state;
    reg [31:0] base,dest,elapsed,stalls,overlap;
    reg [9:0] index,groups;
    reg [7:0] draws;
    reg [6:0] tile;
    reg [1:0] part;
    reg [5:0] remaining;
    reg [11:0] record_id;
    reg triangle,overflow;
    reg [31:0] header,headers[0:511];
    wire [9:0] port=io_addr[11:2];
    wire busy=state!=IDLE;
    assign plic_fault=io_write && (busy || io_mask!=15 || (!port[9] && port>2));
    wire write=select_plic && io_write && !plic_fault;
    always @(posedge clk) begin
        if(write && port[9]) headers[port[8:0]]<=io_wdata;
        header<=headers[index[8:0]];
    end
    always @* case(port)
        0: plic_rdata={22'd0,draws,overflow,busy};
        1: plic_rdata=base;
        2: plic_rdata=dest;
        3: plic_rdata=elapsed;
        4: plic_rdata=stalls;
        5: plic_rdata=overlap;
        7: plic_rdata=32'h51475331; // QGS1
        default: plic_rdata=0;
    endcase
    // The launch checks the whole 24 KiB source window and both possible
    // 32 KiB output banks. Validate every group before issuing a read.
    assign vertex_req=state==FETCH;
    assign vertex_addr=base+{record_id,part,2'b00};
    assign bin_req=state==EMIT;
    wire hit=tile[2:0]>=header[2:0] && tile[2:0]<=header[5:3] &&
             tile[6:3]>=header[9:6] && tile[6:3]<=header[13:10];
    reg signed [15:0] x[0:2],y[0:2],ox,oy;
    reg signed [15:0] xmin,xmax,ymin,ymax,l,t,r,b;
    wire signed [15:0] start={l[15:2],2'b00};
    reg [15:0] style;
    function signed [15:0] lo(input signed [15:0] a,b);
        lo=a<b ? a : b;
    endfunction
    function signed [15:0] hi(input signed [15:0] a,b);
        hi=a>b ? a : b;
    endfunction
    reg signed [17:0] dx[0:2],dy[0:2],sx[0:2],sy[0:2];
    reg [31:0] edge0[0:2];
    genvar j;
    generate for(j=0;j<3;j=j+1) begin: planes
        localparam k=(j+1)%3;
        wire signed [35:0] a,bp;
        scene_mul mx(clk,dx[j],sx[j],a),my(clk,dy[j],sy[j],bp);
        always @(posedge clk) begin
            if(state==EDGE) begin
                dx[j]<=y[j]-y[k]; dy[j]<=x[k]-x[j];
                sx[j]<=start-x[j]; sy[j]<=t-y[j];
            end
            if(state==SUM) edge0[j]<=a+bp;
        end
    end endgenerate
    // Match the registered burst data path of the tile RAM.
    reg [31:0] word;
    integer i;
    always @(posedge clk) bin_word<=word;
    always @* begin
        word=0;
        case(tile_col)
            0: word=style[4:0];
            1: word={b[7:0],r[7:0],t[7:0],start[7:0]};
            11: word={draws+8'd1,8'd0};
            14: word=$signed({1'b0,style[9:5],8'd0})+(style[15] ? (start-x[0])*128 : 0);
            15,19: word=style[15] ? 128 : 0;
            17: word=$signed({1'b0,style[14:10],8'd0})+(style[15] ? (t-y[0])*128 : 0);
            default: begin
                if(triangle) begin
                    for(i=0;i<3;i=i+1) begin
                        if(tile_col==2+3*i) word=edge0[i];
                        if(tile_col==3+3*i) word={{14{dx[i][17]}},dx[i]};
                        if(tile_col==4+3*i) word={{14{dy[i][17]}},dy[i]};
                    end
                end else case(tile_col)
                    2: word=$signed(start)-$signed(l);
                    3: word=1;
                    5: word=$signed(r)-$signed(start);
                    6: word=-1;
                endcase
            end
        endcase
    end
    always @(posedge clk) begin
        if(rst) begin
            state<=IDLE; base<=0; dest<=0; overflow<=0; draws<=0;
            elapsed<=0; stalls<=0; overlap<=0;
        end else begin
            if(busy) elapsed<=elapsed+1;
            if((vertex_req && !vertex_done) || (bin_req && !bin_done)) stalls<=stalls+1;
            if(busy && scanning) overlap<=overlap+1;
            case(state)
                IDLE: if(write) case(port)
                    1: base<=io_wdata;
                    2: dest<=io_wdata;
                    0: begin
                        index<=0; groups<=io_wdata[25:16]; tile<=io_wdata[6:0];
                        ox<={io_wdata[2:0],7'd0};
                        oy<=io_wdata[6:3]*60;
                        bin_slot<=dest[22:7]; draws<=0; overflow<=0;
                        if(base<32'h80796000 || base>32'h8079a000 || |base[3:0] ||
                           (dest!=32'h807a0000 && dest!=32'h807a8000) ||
                           io_wdata[15:0]>=80 || io_wdata[31:16]>512) overflow<=1;
                        else if(io_wdata[31:16]!=0) state<=READ;
                    end
                endcase
                READ: state<=FILTER;
                FILTER: begin
                    triangle<=header[31]; record_id<={1'b0,header[30:20]};
                    remaining<=header[19:14]; index<=index+1;
                    if(hit && header[19:14]!=0) state<=CHECK;
                    else state<=index+1==groups ? IDLE : READ;
                end
                CHECK: begin
                    if(record_id+remaining>1536) begin overflow<=1; state<=IDLE; end
                    else begin part<=0; state<=FETCH; end
                end
                FETCH: if(vertex_done) begin
                    if(part==3) begin style<=ram_data[15:0]; state<=BOX; end
                    else begin
                        x[part]<=$signed(ram_data[15:0])-ox;
                        y[part]<=$signed(ram_data[31:16])-oy;
                    end
                    part<=part+1;
                end
                BOX: begin
                    xmin<=triangle ? lo(x[0],lo(x[1],x[2])) : x[0];
                    xmax<=triangle ? hi(x[0],hi(x[1],x[2])) : x[1];
                    ymin<=triangle ? lo(y[0],lo(y[1],y[2])) : y[0];
                    ymax<=triangle ? hi(y[0],hi(y[1],y[2])) : y[1];
                    state<=CLIP;
                end
                CLIP: begin
                    l<=hi(0,xmin); t<=hi(0,ymin); r<=lo(127,xmax); b<=lo(59,ymax);
                    if(xmin>=128 || xmax<0 || ymin>=60 || ymax<0) state<=NEXT;
                    else if(draws==255) begin overflow<=1; state<=IDLE; end
                    else state<=EDGE;
                end
                EDGE: state<=MUL;
                MUL: state<=SUM;
                SUM: state<=EMIT;
                EMIT: if(bin_done) begin
                    draws<=draws+1; bin_slot<=bin_slot+1; state<=NEXT;
                end
                NEXT: begin
                    remaining<=remaining-1; record_id<=record_id+1; part<=0;
                    if(remaining>1) state<=FETCH;
                    else state<=index==groups ? IDLE : READ;
                end
                default: state<=IDLE;
            endcase
        end
    end
endmodule
