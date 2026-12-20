// Match every consumed descriptor against CPU write order, even as the
// ring wraps, and check that serial readback fences the last writes.
integer put=0, got=0, overlap=0, drain_starts=0, stalls=0, hits=0, peak=0;
reg [119:0] descriptors [0:15];
always @(posedge clk) if (!rst) begin
    if ((dut.full && dut.push) || (dut.take && got==put))
      $fatal(1,"queue overflow/underflow");
    if (dut.push) begin
      descriptors[put%16] <= {dut.box_in,dut.geo_in,dut.gain_in};
      put<=put+1;
      if (dut.sample) overlap<=overlap+1;
    end
    if (dut.take) begin
      if ({dut.box_q,dut.geo_q,dut.gain_q} !== descriptors[got%16])
        $fatal(1,"descriptor reordered or torn at %d",got);
      got<=got+1;
    end
    if (put-got>peak) peak<=put-got;
    if (dut.full) stalls<=stalls+1;
    if (put==16 && dut.push)
      $display("first 17 command submissions at clock %0t", $time/10);
    if (dut.draw && dut.flushing) drain_starts<=drain_starts+1;
    if (dut.finish && dut.flushing) $fatal(1,"early fence");
    if (dut.sending && (dut.take || dut.sample || dut.pixel0.wr_en ||
        dut.pixel1.wr_en || dut.pixel2.wr_en || dut.pixel3.wr_en))
      $fatal(1,"modified framebuffer during readback");
`ifdef AHEAD
    if (dut.lookahead_hit) begin
      if (!dut.ack || dut.bus_write || dut.bus_addr>=1024) $fatal(1,"bad ROM hit");
      hits<=hits+1;
    end
`endif
    if (dut.finish && !frames)
      $display("first frame: %0d queued while scanning, %0d drain overlaps, %0d full clocks, %0d ROM hits, peak %0d",
        overlap,drain_starts,stalls,hits,peak);
    if (dut.finish && frames==1) begin
      if (!overlap || !drain_starts || peak!=16 || !stalls)
        $fatal(1,"insufficient pipeline coverage");
`ifdef AHEAD
      if (!hits) $fatal(1,"no ROM hits");
`endif
    end
end
