module tb_os_reference;
    parameter NUMERICAL = 0;
    reg clk=0;
    reg clear, advance;
    reg [15:0] a_valid, a_last, b_valid, b_last;
    reg [511:0] a_data, b_data;
    wire [255:0] done;
    wire [4095:0] accepted;
    wire [8191:0] result;

    os_reference #(.FP_ROWS(NUMERICAL)) dut (.*);

    reg [31:0] real_a [0:23], real_b [0:3071], real_bias [0:127];
    reg [31:0] raw_z [0:127];
    reg [511:0] post_in, post_bias;
    wire [511:0] post_out;

    genvar l;
    generate if (NUMERICAL) begin: bias_hardware
        for (l=0; l<16; l=l+1) begin: lane
            wire [32:0] a, b, z;
            fNToRecFN #(8,24) a_rec(post_in[l*32+:32], a);
            fNToRecFN #(8,24) b_rec(post_bias[l*32+:32], b);
            addRecFN #(8,24) bias_add(
                .control(1'b1), .subOp(1'b0), .a(a), .b(b),
                .roundingMode(3'b000), .out(z), .exceptionFlags()
            );
            recFNToFN #(8,24) to_fp(z, post_out[l*32+:32]);
        end
    end else begin: bias_timing
        assign post_out = 0;
    end endgenerate

    integer edge_count=0;
    task tick;
        begin
            #2 clk=1;
            #2 clk=0;
            edge_count=edge_count+1;
        end
    endtask

    integer tests, values, parsed, id, m, n, k, has_bias, stall_period;
    integer m0, n0, rows, cols, i, j, lane, wave_id, wave_start, issue_step, feed_step;
    integer begin_case, supply_stalls, accepted_macs, outputs, bias_start, first_result, last_result;
    reg [2047:0] test_path, y_path, a_path, b_path, bias_path;
    initial begin
        if (!$value$plusargs("cases=%s",test_path)) $fatal(1,"missing frozen cases file");
        tests=$fopen(test_path,"r");
        if (tests==0) $fatal(1,"cannot open cases");
        if (NUMERICAL) begin
            if (!$value$plusargs("a=%s",a_path) || !$value$plusargs("b=%s",b_path) ||
                !$value$plusargs("bias=%s",bias_path) || !$value$plusargs("y=%s",y_path))
                $fatal(1,"missing private input/result paths");
            $readmemh(a_path,real_a);
            $readmemh(b_path,real_b);
            $readmemh(bias_path,real_bias);
            values=$fopen(y_path,"w");
            if (values==0) $fatal(1,"cannot open output");
        end
        parsed=$fscanf(tests,"%d %d %d %d %d %d\n",id,m,n,k,has_bias,stall_period);
        while (parsed==6) begin
            if (NUMERICAL && (m!=1 || n!=128 || k!=24 || has_bias!=1))
                $fatal(1,"numerical test only supports the real 1x128x24 biased tile");
            begin_case=edge_count;
            supply_stalls=0;
            accepted_macs=0;
            outputs=0;
            wave_id=0;
            for (m0=0; m0<m; m0=m0+16) begin
                for (n0=0; n0<n; n0=n0+16) begin
                    rows=(m-m0 < 16) ? m-m0 : 16;
                    cols=(n-n0 < 16) ? n-n0 : 16;
                    wave_start=edge_count;
                    clear=1;
                    advance=0;
                    {a_valid,a_last,b_valid,b_last}='0;
                    {a_data,b_data}='0;
                    tick;
                    clear=0;
                    issue_step=0;
                    feed_step=0;
                    first_result=-1;
                    while (!done[(rows-1)*16+cols-1]) begin
                        {a_valid,a_last,b_valid,b_last}='0;
                        {a_data,b_data}='0;
                        advance=(stall_period==0 || (issue_step%stall_period != stall_period-1));
                        if (advance) begin
                            for (lane=0; lane<16; lane=lane+1) begin
                                if (lane<rows && feed_step>=lane && feed_step-lane<k) begin
                                    a_valid[lane]=1;
                                    a_last[lane]=(feed_step-lane==k-1);
                                    if (NUMERICAL)
                                        a_data[lane*32+:32]=real_a[feed_step-lane];
                                end
                                if (lane<cols && feed_step>=lane && feed_step-lane<k) begin
                                    b_valid[lane]=1;
                                    b_last[lane]=(feed_step-lane==k-1);
                                    if (NUMERICAL)
                                        b_data[lane*32+:32]=real_b[(feed_step-lane)*128+n0+lane];
                                end
                            end
                            feed_step=feed_step+1;
                        end else begin
                            supply_stalls=supply_stalls+1;
                        end
                        tick;
                        if (first_result<0 && done[0]) first_result=edge_count-wave_start;
                        issue_step=issue_step+1;
                        if (issue_step>2*(k+64))
                            $fatal(1,"RTL token completion watchdog");
                    end
                    last_result=edge_count-wave_start;
                    if (NUMERICAL)
                        $display("WAVE %0d %0d %0d %0d %0d",id,wave_id,first_result,last_result,feed_step);
                    wave_id=wave_id+1;
                    for (i=0; i<16; i=i+1) begin
                        for (j=0; j<16; j=j+1) begin
                            if (i<rows && j<cols) begin
                                if (done[i*16+j]!==1 || accepted[(i*16+j)*16+:16]!==k[15:0])
                                    $fatal(1,"active output did not receive the exact K terms");
                                outputs=outputs+1;
                                if (NUMERICAL) raw_z[n0+j]=result[(i*16+j)*32+:32];
                            end else if (accepted[(i*16+j)*16+:16]!==0) begin
                                $fatal(1,"padding performed useful arithmetic");
                            end
                            accepted_macs=accepted_macs+accepted[(i*16+j)*16+:16];
                        end
                    end
                end
            end
            bias_start=edge_count;
            advance=0;
            if (has_bias) begin
                for (i=0; i<outputs; i=i+16) begin
                    if (NUMERICAL) begin
                        for (j=0; j<16; j=j+1) begin
                            post_in[j*32+:32]=raw_z[i+j];
                            post_bias[j*32+:32]=real_bias[i+j];
                        end
                    end
                    tick;
                    if (NUMERICAL) begin
                        for (j=0; j<16; j=j+1)
                            $fwrite(values,"%08x\n",post_out[j*32+:32]);
                    end
                end
            end
            $display("ARRAY %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                     id,m,n,k,has_bias,edge_count-begin_case,edge_count-bias_start,
                     supply_stalls,accepted_macs,outputs,wave_id);
            parsed=$fscanf(tests,"%d %d %d %d %d %d\n",id,m,n,k,has_bias,stall_period);
        end
        if (!$feof(tests)) $fatal(1,"malformed array case file");
        if (NUMERICAL) $fclose(values);
        $fclose(tests);
        $finish;
    end
endmodule

