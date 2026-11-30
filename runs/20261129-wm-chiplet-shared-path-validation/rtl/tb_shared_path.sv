module tb_shared_path;
    reg clk=0, rst=1, running=0;
    always #5 clk=~clk;

    localparam MAX_BLOCKS=64;
    localparam AXI_ADDR=24;
    localparam AXI_WORDS=1<<(AXI_ADDR-5);
    localparam READ_Q=0, READ_BUSY=1, WRITE_Q=2, WRITE_BUSY=3, DONE=4;
    integer nblocks,capacity,config_wait,fd,scan,i,j,t,cycles=0;
    integer rb[0:MAX_BLOCKS-1], wb[0:MAX_BLOCKS-1];
    integer rs[0:MAX_BLOCKS-1], ws[0:MAX_BLOCKS-1], array_wait[0:MAX_BLOCKS-1];
    integer head[0:1], phase[0:1], ready_at[0:1];
    integer accepted_cycle, stream_beats=0, wire_beats=0, bursts=0, bytes_seen=0;
    reg valid_last=0, valid_status=0;
    reg [255:0] expected[0:AXI_WORDS-1];
    reg [255:0] bank[0:1][0:3][0:5119];
    string cases_file, payload_file;

    function automatic integer words(input integer length);
        words=(length+31)/32;
    endfunction
    function automatic [31:0] keep_mask(input integer remaining);
        keep_mask=remaining>=32 ? 32'hffff_ffff : (32'hffff_ffff>>(32-remaining));
    endfunction
    function automatic [255:0] byte_mask(input [31:0] enabled);
        integer k;
        begin
            for (k=0;k<32;k=k+1) byte_mask[8*k+:8]={8{enabled[k]}};
        end
    endfunction

    wire ready0=running && (phase[0]==READ_Q || phase[0]==WRITE_Q) && cycles>=ready_at[0];
    wire ready1=running && (phase[1]==READ_Q || phase[1]==WRITE_Q) && cycles>=ready_at[1];
    wire issue, selected, active, owner;
    wire direction=phase[selected]==WRITE_Q;
    wire [AXI_ADDR-1:0] desc_addr=direction ? ws[head[selected]] : rs[head[selected]];
    wire [19:0] byte_len=direction ? wb[head[selected]] : rb[head[selected]];
    wire [7:0] tag=2*head[selected]+direction;
    wire read_desc=issue && !direction, write_desc=issue && direction;
    wire read_accept, write_accept;
    wire accept=(read_desc && read_accept) || (write_desc && write_accept);

    wire is_write=phase[owner]==WRITE_BUSY;
    wire [19:0] active_len=is_write ? wb[head[owner]] : rb[head[owner]];
    wire [7:0] active_tag=2*head[owner]+is_write;
    wire [7:0] read_tag, write_tag;
    wire read_status, write_status;
    wire [19:0] write_status_len;
    wire [3:0] read_error, write_error;
    wire [255:0] rx;
    wire [31:0] rx_keep;
    wire rx_valid, rx_last, tx_ready;
    wire rx_ready=active && !is_write;
    wire tx_valid=active && is_write && stream_beats<words(active_len);
    wire [31:0] tx_keep=keep_mask(active_len-32*stream_beats);
    wire tx_last=stream_beats+1==words(active_len);
    wire [31:0] pos=is_write ? words(rb[head[owner]])+stream_beats : stream_beats;
    wire [255:0] tx=bank[owner][pos%4][pos/4];
    wire stream_fire=(rx_valid && rx_ready) || (tx_valid && tx_ready);
    wire [31:0] stream_bytes=active_len-32*stream_beats>=32 ? 32 : active_len-32*stream_beats;
    wire stream_last=stream_fire && (is_write ? tx_last : rx_last);
    wire status_fire=active && (is_write ? write_status : read_status);
    wire complete=active && (valid_last || stream_last) && (valid_status || status_fire);
    wire lane_axi=(axi_rvalid && axi_rready) || (axi_wvalid && axi_wready);
    wire burst_axi=(axi_arvalid && axi_arready) || (axi_awvalid && axi_awready);

    shared_owner arbitration(.clk(clk),.rst(rst),.ready0(ready0),.ready1(ready1),
        .age0(ready_at[0]),.age1(ready_at[1]),.fire(accept),.complete(complete),
        .emit_valid(issue),.selected(selected),.active(active),.owner(owner));

    // Pinned AXI DMA and RAM wiring is inserted from the validated predecessor testbench here.
    DUT_WIRING

    always @(posedge clk) begin
        if (running) begin
            cycles<=cycles+1;
            for (t=0;t<2;t=t+1) begin
                if (phase[t]==WRITE_Q && cycles==ready_at[t]) begin
                    // Local compute payload from the identical real operator output.
                    // Read and write are disjoint, and DMA reads only after this edge.
                    for (j=0;j<words(wb[head[t]]);j=j+1) begin
                        i=words(rb[head[t]])+j;
                        if (i*32>=capacity) $fatal(1,"private Tile output does not fit");
                        bank[t][i%4][i/4]=expected[ws[head[t]]/32+j];
                    end
                end
            end
            if (accept) begin
                phase[selected]<=direction ? WRITE_BUSY : READ_BUSY;
                accepted_cycle<=cycles;
                stream_beats<=0;
                wire_beats<=0;
                bursts<=0;
                bytes_seen<=0;
                valid_last<=0;
                valid_status<=0;
            end
            if (active) begin
                if (burst_axi) bursts<=bursts+1;
                if (lane_axi) wire_beats<=wire_beats+1;
                if (stream_fire) begin
                    if (!is_write) begin
                        if (rx_keep!==keep_mask(active_len-32*stream_beats))
                            $fatal(1,"read keep mask");
                        if ((rx&byte_mask(rx_keep))!==(expected[rs[head[owner]]/32+stream_beats]&byte_mask(rx_keep)))
                            $fatal(1,"real read payload mismatch");
                        bank[owner][pos%4][pos/4]<=rx;
                    end
                    if (pos*32>=capacity || valid_last)
                        $fatal(1,"invalid SRAM access or stream after LAST");
                    stream_beats<=stream_beats+1;
                    bytes_seen<=bytes_seen+stream_bytes;
                    if (stream_last) valid_last<=1;
                end
                if (status_fire) begin
                    if (valid_status ||
                        (is_write && (write_tag!==active_tag || write_error!==0 || write_status_len!==active_len)) ||
                        (!is_write && (read_tag!==active_tag || read_error!==0))) $fatal(1,"wrong status/tag");
                    valid_status<=1;
                end
                if (complete) begin
                    if (bytes_seen+(stream_fire ? stream_bytes : 0)!=active_len ||
                        stream_beats+stream_fire!=words(active_len) ||
                        wire_beats+lane_axi!=words(active_len) ||
                        bursts+burst_axi!=(active_len+4095)/4096) $fatal(1,"byte or burst conservation failed");
                    if (is_write) begin
                        for (j=0;j<words(active_len);j=j+1) begin
                            if ((ram.mem[ws[head[owner]]/32+j]&byte_mask(keep_mask(active_len-32*j)))!==
                                expected[ws[head[owner]]/32+j])
                                $fatal(1,"actual result payload write mismatch");
                        end
                        head[owner]<=head[owner]+2;
                        phase[owner]<=head[owner]+2<nblocks ? READ_Q : DONE;
                        ready_at[owner]<=cycles+config_wait;
                    end else begin
                        phase[owner]<=WRITE_Q;
                        ready_at[owner]<=cycles+array_wait[head[owner]];
                    end
                    $display("D %0d %0d %0d %0d %0d %0d %0d %0d %0d",head[owner],owner,is_write,
                         active_len,ready_at[owner],accepted_cycle,cycles,wire_beats+lane_axi,bursts+burst_axi);
                end
            end
        end
    end

    initial begin
        if (!$value$plusargs("cases=%s",cases_file) || !$value$plusargs("payload=%s",payload_file))
            $fatal(1,"frozen case files required");
        $readmemh(payload_file,expected);
        fd=$fopen(cases_file,"r");
        scan=$fscanf(fd,"%d %d %d\n",nblocks,capacity,config_wait);
        if (scan!=3 || nblocks<2 || nblocks>MAX_BLOCKS || capacity>655360) $fatal(1,"case header");
        @(negedge clk);
        for (i=0;i<nblocks;i=i+1) begin
            scan=$fscanf(fd,"%d %d %d %d %d\n",rb[i],wb[i],rs[i],ws[i],array_wait[i]);
            if (scan!=5 || (words(rb[i])+words(wb[i]))*32>capacity ||
                rs[i]%4096 || ws[i]%4096) $fatal(1,"case violates physical mapping");
            for (j=0;j<words(rb[i]);j=j+1) ram.mem[rs[i]/32+j]=expected[rs[i]/32+j];
            for (j=0;j<words(wb[i]);j=j+1) ram.mem[ws[i]/32+j]=~expected[ws[i]/32+j];
        end
        $fclose(fd);
        head[0]=0; head[1]=1;
        phase[0]=READ_Q; phase[1]=READ_Q;
        ready_at[0]=config_wait; ready_at[1]=config_wait;
        repeat (3) @(negedge clk);
        rst=0;
        running=1;
        while (phase[0]!=DONE || phase[1]!=DONE) begin
            @(negedge clk);
            if (cycles>1000000+nblocks*100000) $fatal(1,"RTL schedule stopped progressing");
        end
        $display("COMPLETE %0d",cycles-1);
        $finish;
    end
endmodule
