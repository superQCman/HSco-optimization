module tb_local_dma;
    reg clk=0;
    reg rst=1;
    always #5 clk=~clk;

    reg [19:0] byte_len;
    reg [7:0] tag;
    reg read_desc=0, write_desc=0;
    wire read_accept, write_accept;
    wire [7:0] read_tag, write_tag;
    wire read_status, write_status;
    wire [19:0] write_status_len;
    wire [3:0] read_error, write_error;
    wire [255:0] rx;
    wire [31:0] rx_keep;
    wire rx_valid, rx_last;
    wire tx_ready;
    reg running=0;
    reg direction=0;
    integer cycle=0, stall_period=0, sent=0;
    integer id=0, with_data=0;

    reg [255:0] expected_input [0:402];
    reg [255:0] expected_output [0:15];
    wire stream_open = stall_period==0 ? 1'b1 : (cycle%stall_period != stall_period-1);
    wire rx_ready = running && direction==0 && stream_open;
    wire tx_valid = running && direction==1 && sent<byte_len && stream_open;
    wire [255:0] tx = with_data ? expected_output[sent/32] : 256'b0;
    wire tx_last = sent+32>=byte_len;
    wire [31:0] tx_keep = tx_last ? (32'hffffffff >> (sent+32-byte_len)) : 32'hffffffff;

    wire [3:0] axi_awid;
    wire [19:0] axi_awaddr;
    wire [7:0] axi_awlen;
    wire [2:0] axi_awsize;
    wire [1:0] axi_awburst;
    wire axi_awlock;
    wire [3:0] axi_awcache;
    wire [2:0] axi_awprot;
    wire axi_awvalid;
    wire axi_awready;
    wire [255:0] axi_wdata;
    wire [31:0] axi_wstrb;
    wire axi_wlast;
    wire axi_wvalid;
    wire axi_wready;
    wire [3:0] axi_bid;
    wire [1:0] axi_bresp;
    wire axi_bvalid;
    wire axi_bready;
    wire [3:0] axi_arid;
    wire [19:0] axi_araddr;
    wire [7:0] axi_arlen;
    wire [2:0] axi_arsize;
    wire [1:0] axi_arburst;
    wire axi_arlock;
    wire [3:0] axi_arcache;
    wire [2:0] axi_arprot;
    wire axi_arvalid;
    wire axi_arready;
    wire [3:0] axi_rid;
    wire [255:0] axi_rdata;
    wire [1:0] axi_rresp;
    wire axi_rlast;
    wire axi_rvalid;
    wire axi_rready;

    axi_dma #(.AXI_DATA_WIDTH(256),.AXI_ADDR_WIDTH(20),.AXI_ID_WIDTH(4),
              .AXI_MAX_BURST_LEN(128),.LEN_WIDTH(20),.AXIS_USER_ENABLE(0),
              .ENABLE_UNALIGNED(0)) dma (
        .clk(clk), .rst(rst),
        .s_axis_read_desc_addr(20'd0), .s_axis_read_desc_len(byte_len),
        .s_axis_read_desc_tag(tag), .s_axis_read_desc_id(4'b0),
        .s_axis_read_desc_dest(8'b0), .s_axis_read_desc_user(1'b0),
        .s_axis_read_desc_valid(read_desc), .s_axis_read_desc_ready(read_accept),
        .m_axis_read_desc_status_tag(read_tag), .m_axis_read_desc_status_error(read_error),
        .m_axis_read_desc_status_valid(read_status),
        .m_axis_read_data_tdata(rx), .m_axis_read_data_tkeep(rx_keep),
        .m_axis_read_data_tvalid(rx_valid), .m_axis_read_data_tready(rx_ready),
        .m_axis_read_data_tlast(rx_last), .m_axis_read_data_tid(),
        .m_axis_read_data_tdest(), .m_axis_read_data_tuser(),
        .s_axis_write_desc_addr(20'd0), .s_axis_write_desc_len(byte_len),
        .s_axis_write_desc_tag(tag), .s_axis_write_desc_valid(write_desc),
        .s_axis_write_desc_ready(write_accept),
        .m_axis_write_desc_status_len(write_status_len), .m_axis_write_desc_status_tag(write_tag),
        .m_axis_write_desc_status_id(), .m_axis_write_desc_status_dest(), .m_axis_write_desc_status_user(),
        .m_axis_write_desc_status_error(write_error), .m_axis_write_desc_status_valid(write_status),
        .s_axis_write_data_tdata(tx), .s_axis_write_data_tkeep(tx_keep),
        .s_axis_write_data_tvalid(tx_valid), .s_axis_write_data_tready(tx_ready),
        .s_axis_write_data_tlast(tx_last), .s_axis_write_data_tid(4'b0),
        .s_axis_write_data_tdest(8'b0), .s_axis_write_data_tuser(1'b0),
        .read_enable(1'b1), .write_enable(1'b1), .write_abort(1'b0),
        .m_axi_awid(axi_awid),
        .m_axi_awaddr(axi_awaddr),
        .m_axi_awlen(axi_awlen),
        .m_axi_awsize(axi_awsize),
        .m_axi_awburst(axi_awburst),
        .m_axi_awlock(axi_awlock),
        .m_axi_awcache(axi_awcache),
        .m_axi_awprot(axi_awprot),
        .m_axi_awvalid(axi_awvalid),
        .m_axi_awready(axi_awready),
        .m_axi_wdata(axi_wdata),
        .m_axi_wstrb(axi_wstrb),
        .m_axi_wlast(axi_wlast),
        .m_axi_wvalid(axi_wvalid),
        .m_axi_wready(axi_wready),
        .m_axi_bid(axi_bid),
        .m_axi_bresp(axi_bresp),
        .m_axi_bvalid(axi_bvalid),
        .m_axi_bready(axi_bready),
        .m_axi_arid(axi_arid),
        .m_axi_araddr(axi_araddr),
        .m_axi_arlen(axi_arlen),
        .m_axi_arsize(axi_arsize),
        .m_axi_arburst(axi_arburst),
        .m_axi_arlock(axi_arlock),
        .m_axi_arcache(axi_arcache),
        .m_axi_arprot(axi_arprot),
        .m_axi_arvalid(axi_arvalid),
        .m_axi_arready(axi_arready),
        .m_axi_rid(axi_rid),
        .m_axi_rdata(axi_rdata),
        .m_axi_rresp(axi_rresp),
        .m_axi_rlast(axi_rlast),
        .m_axi_rvalid(axi_rvalid),
        .m_axi_rready(axi_rready)
    );

    axi_ram #(.DATA_WIDTH(256),.ADDR_WIDTH(20),.ID_WIDTH(4),.PIPELINE_OUTPUT(0)) ram (
        .clk(clk),.rst(rst),
        .s_axi_awid(axi_awid),
        .s_axi_awaddr(axi_awaddr),
        .s_axi_awlen(axi_awlen),
        .s_axi_awsize(axi_awsize),
        .s_axi_awburst(axi_awburst),
        .s_axi_awlock(axi_awlock),
        .s_axi_awcache(axi_awcache),
        .s_axi_awprot(axi_awprot),
        .s_axi_awvalid(axi_awvalid),
        .s_axi_awready(axi_awready),
        .s_axi_wdata(axi_wdata),
        .s_axi_wstrb(axi_wstrb),
        .s_axi_wlast(axi_wlast),
        .s_axi_wvalid(axi_wvalid),
        .s_axi_wready(axi_wready),
        .s_axi_bid(axi_bid),
        .s_axi_bresp(axi_bresp),
        .s_axi_bvalid(axi_bvalid),
        .s_axi_bready(axi_bready),
        .s_axi_arid(axi_arid),
        .s_axi_araddr(axi_araddr),
        .s_axi_arlen(axi_arlen),
        .s_axi_arsize(axi_arsize),
        .s_axi_arburst(axi_arburst),
        .s_axi_arlock(axi_arlock),
        .s_axi_arcache(axi_arcache),
        .s_axi_arprot(axi_arprot),
        .s_axi_arvalid(axi_arvalid),
        .s_axi_arready(axi_arready),
        .s_axi_rid(axi_rid),
        .s_axi_rdata(axi_rdata),
        .s_axi_rresp(axi_rresp),
        .s_axi_rlast(axi_rlast),
        .s_axi_rvalid(axi_rvalid),
        .s_axi_rready(axi_rready)
    );

    function integer valid_bytes(input [31:0] mask);
        integer i;
        begin
            valid_bytes=0;
            for (i=0; i<32; i=i+1) if (mask[i]) valid_bytes=valid_bytes+1;
        end
    endfunction

    integer desc_at, first_stream, last_stream, status_at, burst_count;
    integer wire_beats, stream_beats, transferred, refusals, end_at, first_axi, last_axi;
    always @(posedge clk) begin
        if (running) begin
            if ((read_desc && read_accept) || (write_desc && write_accept)) begin
                if (desc_at>=0) $fatal(1,"duplicate descriptor acceptance");
                desc_at=cycle;
            end
            if ((axi_arvalid && axi_arready) || (axi_awvalid && axi_awready)) begin
                burst_count=burst_count+1;
                if (id==84 || id==86)
                    $display("BURST %0d %0d %0d %0d",id,cycle-desc_at,
                             direction ? axi_awaddr : axi_araddr,
                             1+(direction ? axi_awlen : axi_arlen));
            end
            if ((axi_rvalid && axi_rready) || (axi_wvalid && axi_wready)) begin
                if (first_axi<0) first_axi=cycle;
                last_axi=cycle;
                wire_beats=wire_beats+1;
            end
            if ((rx_valid && rx_ready) || (tx_valid && tx_ready)) begin
                if (first_stream<0) first_stream=cycle;
                if (!direction && with_data && rx!==expected_input[stream_beats])
                    $fatal(1,"true DMA input bytes differ from staged operand data");
                transferred=transferred+valid_bytes(direction ? tx_keep : rx_keep);
                if (direction) sent<=transferred;
                stream_beats=stream_beats+1;
                if (direction ? tx_last : rx_last) begin
                    if (transferred!=={12'b0,byte_len} || last_stream>=0)
                        $fatal(1,"stream LAST does not match descriptor length");
                    last_stream=cycle;
                end
            end
            if (rx_valid && !rx_ready) refusals=refusals+1;
            if (read_status || write_status) begin
                if (status_at>=0 || (direction && (!write_status || write_tag!==tag || write_error!==0
                    || write_status_len!==byte_len)) ||
                    (!direction && (!read_status || read_tag!==tag || read_error!==0)))
                    $fatal(1,"bad DMA status");
                status_at=cycle;
            end
        end
        cycle<=cycle+1;
    end

    reg [2047:0] plan_path, in_path, out_path;
    integer tests, test_code, bytes_arg, dir_arg, i;
    initial begin
        if (!$value$plusargs("cases=%s",plan_path)) $fatal(1,"missing DMA cases");
        if ($value$plusargs("payload_in=%s",in_path)) $readmemh(in_path,expected_input);
        if ($value$plusargs("payload_out=%s",out_path)) $readmemh(out_path,expected_output);
        tests=$fopen(plan_path,"r");
        if (!tests) $fatal(1,"cannot open DMA cases");
        repeat (5) @(negedge clk);
        rst=0;
        test_code=$fscanf(tests,"%d %d %d %d %d\n",id,dir_arg,bytes_arg,stall_period,with_data);
        while (test_code==5) begin
            direction=dir_arg;
            byte_len=bytes_arg;
            tag=id[7:0];
            if (with_data && !(id==84 || id==86)) $fatal(1,"data scope does not match the real DMA");
            if (with_data && !direction)
                for (i=0; i<403; i=i+1) ram.mem[i]=expected_input[i];
            desc_at=-1;
            first_stream=-1;
            last_stream=-1;
            status_at=-1;
            first_axi=-1;
            last_axi=-1;
            burst_count=0;
            wire_beats=0;
            stream_beats=0;
            transferred=0;
            sent=0;
            refusals=0;
            running=1;
            read_desc=!direction;
            write_desc=direction;
            while (desc_at<0) @(negedge clk);
            read_desc=0;
            write_desc=0;
            while (last_stream<0 || status_at<0) begin
                @(negedge clk);
                if (cycle-desc_at>byte_len*4+100) $fatal(1,"DMA handshake watchdog");
            end
            end_at=(last_stream>status_at) ? last_stream : status_at;
            if (with_data && direction) begin
                for (i=0; i<16; i=i+1)
                    if (ram.mem[i]!==expected_output[i])
                        $fatal(1,"true DMA result write data mismatch");
            end
            if (wire_beats!=(byte_len+31)/32) $fatal(1,"wrong physical beat count");
            $display("DMA %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                     id,dir_arg,byte_len,end_at-desc_at,first_stream-desc_at,last_stream-desc_at,
                     status_at-desc_at,burst_count,wire_beats,stream_beats,refusals,
                     first_axi-desc_at,last_axi-desc_at);
            running=0;
            repeat (5) @(negedge clk);
            test_code=$fscanf(tests,"%d %d %d %d %d\n",id,dir_arg,bytes_arg,stall_period,with_data);
        end
        if (!$feof(tests)) $fatal(1,"malformed DMA case file");
        $fclose(tests);
        $finish;
    end
endmodule

