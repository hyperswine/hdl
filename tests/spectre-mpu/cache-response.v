// Direct 8 KiB cache, two posted stores. Data RAM and tag contents are
// symbolic. Verify source selection on the bus, not the RAM contents.
module cache_response(
    input clk, rst, ram_req, bus_write, fabric_ack, mem_done, fill_valid,
    input [31:0] bus_addr, line_data, fabric_rdata, mem_data,
    output invariant, contract, correct, from_fill, from_back, from_shared);
  wire ack, pending, queued, busy, reading, strobe, fresh, side, ripe;
  wire [2:0] beat;
  wire [3:0] front_mask, back_mask;
  wire [10:0] tag;
  wire [20:0] seen, target, front_addr, back_addr;
  wire [31:0] front_data, back_data, fill_data, rdata;
  cache dut(.clk(clk), .rst(rst), .ram_req(ram_req), .bus_write(bus_write),
      .fabric_ack(fabric_ack), .mem_done(mem_done), .fill_valid(fill_valid),
      .bus_addr(bus_addr), .line_data(line_data), .fabric_rdata(fabric_rdata),
      .mem_data(mem_data), .ack(ack), .rdata(rdata),
      .q_pending(pending), .q_queued(queued), .q_busy(busy), .q_reading(reading),
      .q_strobe(strobe), .q_fresh(fresh), .q_side(side), .q_ripe(ripe),
      .q_beat(beat), .q_held_mask(front_mask), .q_back_mask(back_mask),
      .q_held_tag(tag), .q_seen(seen), .q_target(target),
      .q_held_addr(front_addr), .q_back_addr(back_addr),
      .q_held_data(front_data), .q_back_data(back_data), .q_data(fill_data));

  // Bank 3 is shared except for 0x806b0000..0x806fffff.
  function shared;
    input [20:0] word;
    begin
      shared = word >= 21'h180000 && (word < 21'h1ac000 || word >= 21'h1c0000);
    end
  endfunction

  // The fabric and cache are exclusive responders. A fill beat belongs
  // to a live burst and no beat follows the eighth before a new request.
  assign contract = !(fabric_ack && ram_req)
      && (!fill_valid || (busy && !(strobe && beat == 7)));
  assign invariant = (!queued || pending)
      && (!busy || (!fresh && !pending && !reading && !shared(target)))
      && (!reading || (!pending && shared(target)))
      && (!strobe || busy) && (!ripe || !shared(seen));

  wire [20:0] word = bus_addr[22:2];
  wire [2:0] column = target[2:0] + beat;
  wire back = queued && word == back_addr;
  wire bypass = back ? &back_mask : pending && word == front_addr && &front_mask;
  wire [31:0] posted = back ? back_data : front_data;
  wire hit = word == seen && (ripe || ((fresh || side) && tag == {1'b1,word[20:11]}));
  wire burst = strobe && word == {target[20:3],column};
  wire direct = reading && mem_done && word == target;
  wire space = !queued && !(pending && mem_done);
  wire store = fresh && word == seen && !reading && space;
  wire read_ok = shared(word) ? direct : bypass || burst || hit;
  wire ready = fabric_ack || (ram_req && (bus_write ? store : read_ok));
  wire [31:0] answer = fabric_ack ? fabric_rdata : shared(word) ? mem_data :
      bypass ? posted : burst ? fill_data : line_data;
  assign correct = ready == ack && (!ack || bus_write || rdata == answer);
  assign from_fill = ram_req && !bus_write && burst && ack;
  assign from_back = ram_req && !bus_write && !shared(word) && back && &back_mask && ack;
  assign from_shared = ram_req && !bus_write && shared(word) && ack;
endmodule
