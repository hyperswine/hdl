// One command per camera, one read of each packed mesh vertex. All state
// including both bin directories is synchronous to the 54 MHz system clock.
// Register every DSP result before its adder, including both projection
// products at diagonal camera angles. Keep the divider at one bit per tick.
module scene_mul(input clk,input signed [17:0] a,b,output reg signed [35:0] p);
    wire signed [35:0] product;
    always @(posedge clk) p<=product;
    MULT18X18 m(.A(a),.B(b),.DOUT(product),.ASIGN(1'b1),.BSIGN(1'b1),
        .ASEL(1'b0),.BSEL(1'b0),.CLK(1'b0),.CE(1'b0),.RESET(1'b0),
        .SIA(18'b0),.SIB(18'b0));
endmodule

// Exact signed (numerator * 256) / positive area, truncated toward zero.
// The rasterizer consumes the low 16 bits for Z, 13 for UV.
module scene_div(input clk,start,step,input signed [31:0] numerator,
                 input [22:0] area,output [15:0] quotient);
    reg [39:0] bits;
    reg [22:0] residue;
    reg negative;
    wire [23:0] diff={residue,bits[39]}-{1'b0,area};
    always @(posedge clk)
        if(start) begin
            negative<=numerator[31];
            bits<={numerator[31] ? -numerator : numerator,8'b0};
            residue<=0;
        end else if(step) begin
            bits<={bits[38:0],!diff[23]};
            residue<=diff[23] ? {residue[21:0],bits[39]} : diff[22:0];
        end
    assign quotient=negative ? -bits[15:0] : bits[15:0];
endmodule

module triangle_stream(
    input clk,rst,select_plic,io_write,input [31:0] io_addr,io_wdata,
    input [3:0] io_mask,output reg [31:0] plic_rdata,output plic_fault,
    output vertex_req,output [31:0] vertex_addr,input vertex_done,input [31:0] ram_data,
    output bin_req,output reg [15:0] bin_slot,output reg [31:0] bin_word,
    input bin_done,input [4:0] tile_col,input scanning);
    localparam IDLE=0,ZERO=1,FETCH=2,PROJECT=3,SCREEN=4,BOUNDS=5,
        EDGE=6,MUL=7,SUM=8,SIGN=9,NORMALIZE=10,ATTR=11,PRODUCT=12,
        DOT=13,DIVIDE=14,SHIFT=15,STORE=16,BOX=17,CORNER=18,OFFSET=19,
        CULL=20,ORIGIN=21,EMIT=22,ADVANCE=23,NEXT=24,DET=25,TEST=26,
        XY_WAIT=27,Z_WAIT=28,EDGE_WAIT=29,DOT_WAIT=30,OFFSET_WAIT=31;
    reg [4:0] state;
    reg [12:0] remaining,draws;
    reg [15:0] commands,rejected;
    reg [31:0] elapsed,overlap;
    reg [15:0] address;
    reg bank,overflow;
    reg signed [9:0] cosine,sine;
    reg [1:0] index;
    reg [5:0] steps;
    reg [6:0] clear_id;
    reg [2:0] col;
    reg [3:0] row;
    reg [9:0] tile_y;
    wire [6:0] tile={row,col};
    wire busy=state!=IDLE;
    wire [9:0] port=io_addr[11:2];
    wire launch=select_plic && io_write && port==0 && !plic_fault;
    assign plic_fault=io_write && (busy || io_mask!=15 || port>1);
    assign vertex_req=state==FETCH;
    assign vertex_addr={16'h8005,address};
    assign bin_req=state==EMIT;

    // Two independent directories. Each frame has 80 x 256 slots plus
    // 128 extra slots each for the middle two rows, or 22528 slots.
    function [15:0] first(input page,input [6:0] id);
        first=(page ? 16'd26624 : 16'd4096) + {1'b0,id,8'd0} +
            (id<24 ? 16'd0 : id>=40 ? 16'd2048 : {5'd0,id[3:0]^4'd8,7'd0});
    endfunction
    reg [8:0] counts[0:255];
    wire [7:0] lookup=port[7:0];
    wire [8:0] count=counts[{bank,tile}];
    wire [8:0] capacity=(tile>=24 && tile<40) ? 384 : 256;
    always @* case(port)
        0: plic_rdata={30'd0,overflow,busy};
        1: plic_rdata=draws;
        2: plic_rdata=commands;
        3: plic_rdata=elapsed;
        4: plic_rdata=overlap;
        5: plic_rdata=rejected;
        default: plic_rdata={23'd0,counts[lookup]};
    endcase
    always @(posedge clk)
        if(state==ZERO) counts[{bank,clear_id}]<=0;
        else if(state==EMIT && bin_done) counts[{bank,tile}]<=count+1'b1;

    // Projection uses the CPU's signed Q8 camera coefficients.
    reg signed [7:0] x,y,z;
    reg [4:0] flags;
    // Bit 29 of a vertex word marks a facet of a closed solid. Its back
    // (positive area on a y-down screen) is never visible, so it stops at SIGN.
    reg single;
    wire signed [35:0] ax,by,bx,ay,zz,depth;
    scene_mul m0(clk,{{8{cosine[9]}},cosine},{{10{x[7]}},x},ax),m1(clk,{{8{sine[9]}},sine},{{10{y[7]}},y},by),m2(clk,{{8{sine[9]}},sine},{{10{x[7]}},x},bx),m3(clk,{{8{cosine[9]}},cosine},{{10{y[7]}},y},ay);
    reg signed [17:0] horizontal,front;
    scene_mul m4(clk,18'sd444,{{10{z[7]}},z},zz),m5(clk,18'sd222,front,depth);
    reg signed [11:0] sx[0:2],sy[0:2];
    reg signed [8:0] dep[0:2],u[0:2],v[0:2];
    wire signed [31:0] f=front, height=z;
    wire signed [31:0] vertical=f-$signed(zz);
    // Round from the retained guard bit. The two extra registered DSPs
    // keep long shift/add chains off the projection path.
    wire signed [35:0] scaled_x,scaled_y;
    scene_mul m6(clk,horizontal,18'sd3,scaled_x);
    scene_mul m7(clk,vertical[17:0],18'sd3,scaled_y);
    function signed [11:0] mn(input signed [11:0] a,b);
        mn=a<b ? a : b;
    endfunction
    function signed [11:0] mx(input signed [11:0] a,b);
        mx=a>b ? a : b;
    endfunction
    reg signed [11:0] l,r,t,b;
    // Edge setup and interpolation. Time-share the dot products across
    // attributes. Split the intercept at bit 12 to preserve all 23 bits.
    reg signed [11:0] ex[0:2],ey[0:2],ox[0:2],oy[0:2];
    reg signed [23:0] ev[0:2],area;
    reg signed [8:0] attr[0:2];
    reg signed [31:0] prod[0:2][0:2];
    reg signed [31:0] numerator[0:2];
    wire [15:0] quotient[0:2];
    reg signed [22:0] base[0:5],dx[0:5],dy[0:5],origin[0:5];
    reg signed [11:0] shift_x[0:5],shift_y[0:5];
    reg signed [22:0] delta[0:5];
    wire signed [23:0] oriented=ev[0]+ev[1]+ev[2];
    wire [9:0] tx={col,7'd0};
    wire [9:0] left=l>tx ? l : tx;
    wire [9:0] right=r<tx+127 ? r : tx+127;
    wire [9:0] upper=t>tile_y ? t : tile_y;
    wire [9:0] lower=b<tile_y+59 ? b : tile_y+59;
    reg [31:0] rect;
    reg [2:0] culled;
    genvar j;
    generate for(j=0;j<3;j=j+1) begin: edge_setup
        localparam A=(j+1)%3,C=(j+2)%3;
        wire signed [35:0] px,py,ddx,ddy,lo,hi;
        scene_mul a0(clk,{{6{ex[j][11]}},ex[j]},{{6{ox[j][11]}},ox[j]},px),a1(clk,{{6{ey[j][11]}},ey[j]},{{6{oy[j][11]}},oy[j]},py);
        scene_mul a2(clk,{{6{ex[j][11]}},ex[j]},{{9{attr[j][8]}},attr[j]},ddx),a3(clk,{{6{ey[j][11]}},ey[j]},{{9{attr[j][8]}},attr[j]},ddy);
        scene_mul a4(clk,{6'd0,ev[j][11:0]},{{9{attr[j][8]}},attr[j]},lo),a5(clk,{{6{ev[j][23]}},ev[j][23:12]},{{9{attr[j][8]}},attr[j]},hi);
        scene_div divider(clk,state==DIVIDE,state==SHIFT,numerator[j],area[22:0],quotient[j]);
        always @(posedge clk) begin
            if(state==EDGE) begin
                ex[j]<=sy[A]-sy[C]; ey[j]<=sx[C]-sx[A];
                ox[j]<=l-sx[A]; oy[j]<=t-sy[A];
            end
            if(state==MUL) begin prod[0][j]<=px; prod[1][j]<=py; end
            if(state==SUM) ev[j]<=prod[0][j]+prod[1][j];
            if(state==NORMALIZE) begin
                if(area<0) begin
                    ex[j]<=-ex[j]; ey[j]<=-ey[j]; ev[j]<=-ev[j];
                end
                base[j]<=area<0 ? -ev[j] : ev[j];
                dx[j]<=area<0 ? -ex[j] : ex[j];
                dy[j]<=area<0 ? -ey[j] : ey[j];
            end
            if(state==ATTR) attr[j]<=index==0 ? dep[j] : index==1 ? u[j] : v[j];
            if(state==PRODUCT) begin
                prod[0][j]<=ddx; prod[1][j]<=ddy;
                prod[2][j]<=lo+(hi<<<12);
            end
            if(state==DOT) numerator[j]<=prod[j][0]+prod[j][1]+prod[j][2];
            if(state==STORE && index==j) begin
                dx[3+j]<=$signed(quotient[0]); dy[3+j]<=$signed(quotient[1]);
                base[3+j]<=$signed(quotient[2]);
            end
            if(state==TEST) culled[j]<=($signed(base[j]+delta[j])<0);
        end
    end endgenerate
    generate for(j=0;j<6;j=j+1) begin: translate
        wire signed [35:0] xp,yp;
        scene_mul xoff(clk,$signed(dx[j][17:0]),{{6{shift_x[j][11]}},shift_x[j]},xp);
        scene_mul yoff(clk,$signed(dy[j][17:0]),{{6{shift_y[j][11]}},shift_y[j]},yp);
        always @(posedge clk) begin
            if(state==BOX) begin
                shift_x[j]<=(dx[j]<0 ? left : right)-l;
                shift_y[j]<=(dy[j]<0 ? upper : lower)-t;
            end
            if(state==CORNER) begin
                shift_x[j]<={left[9:2],2'b0}-l;
                shift_y[j]<=upper-t;
            end
            if(state==CORNER || state==OFFSET) delta[j]<=xp+yp;
            if(state==ORIGIN) origin[j]<=base[j]+delta[j];
        end
    end endgenerate
    // Match the synchronous tile RAM latency on the shared burst port.
    reg [31:0] selected_word;
    always @(posedge clk) bin_word<=selected_word;
    integer k;
    always @* begin
        selected_word=0;
        if(tile_col==0) selected_word=flags;
        if(tile_col==1) selected_word=rect;
        for(k=0;k<6;k=k+1) begin
            if(tile_col==2+3*k) selected_word=origin[k];
            if(tile_col==3+3*k) selected_word=dx[k];
            if(tile_col==4+3*k) selected_word=dy[k];
        end
    end
    always @(posedge clk) begin
        if(rst) begin state<=IDLE; overflow<=0; elapsed<=0; overlap<=0; end
        else begin
            if(busy) begin
                elapsed<=elapsed+1;
                if(scanning) overlap<=overlap+1;
            end
            if(select_plic && io_write && port==1 && !plic_fault) begin
                cosine<=io_wdata[9:0]; sine<=io_wdata[25:16];
            end
            case(state)
                IDLE: if(launch) begin
                    remaining<=io_wdata[12:0]; bank<=io_wdata[16];
                    overflow<=io_wdata[12:0]>5100;
                    elapsed<=0; overlap<=0; draws<=0; commands<=0; rejected<=0;
                    clear_id<=0; address<=0; index<=0;
                    if(io_wdata[12:0]<=5100) state<=ZERO;
                end
                ZERO: begin
                    clear_id<=clear_id+1;
                    if(clear_id==79) state<=remaining==0 ? IDLE : FETCH;
                end
                FETCH: if(vertex_done) begin
                    {single,flags,z,y,x}<=ram_data[29:0]; address<=address+4; state<=XY_WAIT;
                end
                XY_WAIT: state<=PROJECT;
                PROJECT: begin horizontal<=ax+by; front<=bx-ay; state<=Z_WAIT; end
                Z_WAIT: state<=SCREEN;
                SCREEN: begin
                    sx[index]<=12'd512 + scaled_x[18:7] + scaled_x[6];
                    sy[index]<=12'd366 + scaled_y[19:8] + scaled_y[7];
                    dep[index]<=128+(($signed(depth)+(height<<<15)+32768)>>>16);
                    u[index]<=flags[4:3]==1 ? $signed(y)*2 : $signed(x)*2;
                    v[index]<=flags[4:3]==3 ? $signed(y)*2 : -$signed(z)*2;
                    index<=index+1; state<=index==2 ? BOUNDS : FETCH;
                end
                BOUNDS: begin
                    l<=mx(0,mn(sx[0],mn(sx[1],sx[2])));
                    r<=mn(1023,mx(sx[0],mx(sx[1],sx[2])));
                    t<=mx(0,mn(sy[0],mn(sy[1],sy[2])));
                    b<=mn(599,mx(sy[0],mx(sy[1],sy[2])));
                    state<=EDGE;
                end
                EDGE: state<=l>r || t>b ? NEXT : EDGE_WAIT;
                EDGE_WAIT: state<=MUL;
                MUL: state<=SUM;
                SUM: state<=DET;
                DET: begin area<=oriented; state<=SIGN; end
                SIGN: state<=area==0 || (single && area>0) ? NEXT : NORMALIZE;
                NORMALIZE: begin
                    if(area<0) area<=-area;
                    draws<=draws+1;
                    index<=0; row<=0; tile_y<=0; col<=l[9:7]; state<=ATTR;
                end
                ATTR: state<=DOT_WAIT;
                DOT_WAIT: state<=PRODUCT;
                PRODUCT: state<=DOT;
                DOT: state<=DIVIDE;
                DIVIDE: begin steps<=39; state<=SHIFT; end
                SHIFT: begin
                    if(tile_y+60<=t) begin tile_y<=tile_y+60; row<=row+1; end
                    steps<=steps-1;
                    if(steps==0) state<=STORE;
                end
                STORE: begin index<=index+1; state<=index==2 ? BOX : ATTR; end
                BOX: begin
                    rect<={8'(lower-tile_y),1'b0,right[6:0],8'(upper-tile_y),1'b0,left[6:0]};
                    state<=OFFSET_WAIT;
                end
                OFFSET_WAIT: state<=CORNER;
                CORNER: state<=TEST;
                TEST: state<=OFFSET;
                OFFSET: state<=CULL;
                CULL: begin
                    bin_slot<=first(bank,tile)+count;
                    if(|culled) begin rejected<=rejected+1; state<=ADVANCE; end
                    else if(count>=capacity) begin overflow<=1; state<=IDLE; end
                    else state<=ORIGIN;
                end
                ORIGIN: state<=EMIT;
                EMIT: if(bin_done) begin commands<=commands+1; state<=ADVANCE; end
                ADVANCE: if(col<r[9:7]) begin col<=col+1; state<=BOX; end
                    else if(tile_y+60<=b) begin
                        row<=row+1; tile_y<=tile_y+60; col<=l[9:7]; state<=BOX;
                    end else state<=NEXT;
                NEXT: begin
                    remaining<=remaining-1; index<=0;
                    state<=remaining==1 ? IDLE : FETCH;
                end
                default: state<=IDLE;
            endcase
        end
    end
endmodule
