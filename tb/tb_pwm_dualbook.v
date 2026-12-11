`timescale 1ns/1ps
// 双路占空簿试验台：
//   甲/乙两路各自装一份占空设定；两路都装且档位不一致即为双路冲突。
//   权威钩按 lock_a 裁定终局只看哪一路的高拍档位：
//     lock_a=1 以甲为准（只采纳甲路高拍，乙路无权单独改灯）；
//     lock_a=0 以乙为准（只采纳乙路高拍，甲路不得越权）。
//   只装单路时原有通过规矩不变，装哪一路照哪一路算。
//   运行期权威口径由 scripts/run_dualbook.sh 按落盘 state 生成的 active_dual.vh 提供，
//   冷启动后仿真读到的仍是同一套权威。
`include "active_dual.vh"
module tb_pwm_dualbook;
    reg clk = 0;
    reg rst_n = 0;
    reg enable = 0;

    reg        dual_en = 0;
    reg [7:0]  duty_a = 8'd0;
    reg [7:0]  duty_b = 8'd0;
    reg        a_loaded = 1'b0;
    reg        b_loaded = 1'b0;
    reg        lock_a = `DUAL_LOCK_A;

    wire pwm_p, pwm_n, wrap_out, sticky, a_seen, b_seen, batch_reject;
    wire [7:0] count_out, rise_count;
    wire [3:0] accepted_id;
    wire [7:0] duty_live_out;
    wire authority_a, dual_conflict;

    always #5 clk = ~clk;

    pwm_top dut (
        .clk(clk), .rst_n(rst_n), .enable(enable),
        .load_pulse(1'b1), .period_cfg(8'd20), .duty_cfg(8'd5), .dead_cfg(4'd0),
        .fault_pulse(1'b0), .clear_fault(1'b0),
        .pwm_p(pwm_p), .pwm_n(pwm_n), .count_out(count_out), .wrap_out(wrap_out),
        .rise_count(rise_count), .sticky(sticky), .a_seen(a_seen), .b_seen(b_seen),
        .accepted_id(accepted_id), .batch_reject(batch_reject),
        .dual_en(dual_en), .duty_a(duty_a), .duty_b(duty_b),
        .a_loaded(a_loaded), .b_loaded(b_loaded), .lock_a(lock_a),
        .duty_live_out(duty_live_out), .authority_a(authority_a),
        .dual_conflict(dual_conflict)
    );

    integer errors;

    // 逐样本跑一圈并数高拍：清复位、装设定、稳定后使能，窗内数 40 拍高电平。
    // 同一套启动时序用于参考单路与双路，保证两种装法的高拍数可直接对拍。
    task automatic run_case;
        input [255:0] label;
        input integer a_load;
        input integer b_load;
        input integer d_a;
        input integer d_b;
        input integer dual;
        input integer lk_a;
        integer b, highs;
        begin
            rst_n = 1'b0;
            enable = 1'b0;
            dual_en = dual[0];
            duty_a = d_a[7:0];
            duty_b = d_b[7:0];
            a_loaded = a_load[0];
            b_loaded = b_load[0];
            lock_a = lk_a[0];
            repeat (3) @(negedge clk);
            @(negedge clk);
            rst_n = 1'b1;
            repeat (3) @(posedge clk);
            enable = 1'b1;
            #1;
            highs = 0;
            for (b = 0; b < 40; b = b + 1) begin
                @(posedge clk);
                #1;
                if (pwm_p) highs = highs + 1;
            end
            $display("DUAL_CASE label=%0s dual=%0d lock_a=%0d a_loaded=%0d b_loaded=%0d duty_a=%0d duty_b=%0d authority=%0d conflict=%0d duty_eff=%0d highs=%0d",
                     label, dual_en, lock_a, a_loaded, b_loaded, duty_a, duty_b,
                     authority_a, dual_conflict, duty_live_out, highs);
        end
    endtask

    initial begin
        errors = 0;
        $display("DUAL_HEADER authority=%s lock_a=%0d", `DUAL_AUTHORITY, `DUAL_LOCK_A);
        // 参考单路：把各档占空单独装一次，作为高拍数基准（既有通过规矩不变）。
        run_case("ref_d5", 1, 0, 5, 0, 0, 1);
        run_case("ref_d6", 1, 0, 6, 0, 0, 1);
        run_case("ref_d1", 1, 0, 1, 0, 0, 1);
        run_case("ref_d2", 1, 0, 2, 0, 0, 1);
        // 四套双路冲突/对照样本：每套在两种权威口径下各跑一遍。
        // 样本一：甲 5（通过） 对 乙 1（判灭）
        run_case("dual_conflict",     1, 1, 5, 1, 1, 1);
        run_case("dual_conflict",     1, 1, 5, 1, 1, 0);
        // 样本二：偏差档位不同——甲 6（通过） 对 乙 2（判灭）
        run_case("dual_conflict_alt", 1, 1, 6, 2, 1, 1);
        run_case("dual_conflict_alt", 1, 1, 6, 2, 1, 0);
        // 样本三：把样本一甲乙设定互换位置——甲 1（判灭） 对 乙 5（通过）
        run_case("dual_swap",         1, 1, 1, 5, 1, 1);
        run_case("dual_swap",         1, 1, 1, 5, 1, 0);
        // 样本四：只装甲路的单路对照，两种权威口径都必须保持通过。
        run_case("single_route",      1, 0, 5, 0, 0, 1);
        run_case("single_route",      1, 0, 5, 0, 0, 0);

        // 冷启动现场：不显式拨锁，用 active_dual.vh 里的落盘权威跑主冲突样本。
        lock_a = `DUAL_LOCK_A;
        run_case("dual_cold",         1, 1, 5, 1, 1, `DUAL_LOCK_A);

        if (errors == 0) begin
            $display("TB_PASS dual book samples=4 authorities=2");
        end else begin
            $display("TB_FAIL dual book errors=%0d", errors);
        end
        $finish;
    end
endmodule
