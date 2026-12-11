`timescale 1ns/1ps
// 双路旁听试验台：甲路 a_seen 只跟随 pwm_p，乙路 b_seen 只跟随 pwm_n；
// 两路私有指示各自独立、逐拍记录，供双线程并行读取核验保持原貌。
module tb_neighbor_dual;
    reg clk = 0;
    reg rst_n = 0;
    always #5 clk = ~clk;
    wire pwm_p, pwm_n, wrap_out, sticky, a_seen, b_seen, batch_reject;
    wire [7:0] count_out, rise_count;
    wire [3:0] accepted_id;
    pwm_top dut (
        .clk(clk), .rst_n(rst_n), .enable(1'b1),
        .load_pulse(1'b1), .period_cfg(8'd12), .duty_cfg(8'd4), .dead_cfg(4'd1),
        .fault_pulse(1'b0), .clear_fault(1'b0),
        .pwm_p(pwm_p), .pwm_n(pwm_n), .count_out(count_out), .wrap_out(wrap_out),
        .rise_count(rise_count), .sticky(sticky), .a_seen(a_seen), .b_seen(b_seen),
        .accepted_id(accepted_id), .batch_reject(batch_reject)
    );
    integer i;
    reg a_high_seen, b_high_seen;
    initial begin
        // 双路旁听只观察，不拨双路权威钩；旁路结论保持原貌、分开记录。
        #20 rst_n = 1;
        a_high_seen = 1'b0;
        b_high_seen = 1'b0;
        for (i = 0; i < 50; i = i + 1) begin
            @(posedge clk);
            #1;
            $display("NEIGH_BEAT b=%0d cnt=%0d p=%0b n=%0b a=%0b b=%0b rise=%0d",
                     i, count_out, pwm_p, pwm_n, a_seen, b_seen, rise_count);
            if (a_seen) a_high_seen = 1'b1;
            if (b_seen) b_high_seen = 1'b1;
        end
        if (a_high_seen && b_high_seen) begin
            $display("TB_PASS neighbor dual a=%0b b=%0b", a_seen, b_seen);
            $finish;
        end
        $display("TB_FAIL neighbor dual a=%0b b=%0b", a_seen, b_seen);
        $finish;
    end
endmodule
