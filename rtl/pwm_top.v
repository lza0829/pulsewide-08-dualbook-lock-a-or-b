`include "pwm_params.vh"
// 合装顶层：周期 + 占空 + 双路权威 + 死区 + 边沿 + 四只空钩
module pwm_top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       enable,
    input  wire       load_pulse,
    input  wire [7:0] period_cfg,
    input  wire [7:0] duty_cfg,
    input  wire [3:0] dead_cfg,
    input  wire       fault_pulse,
    input  wire       clear_fault,
    output wire       pwm_p,
    output wire       pwm_n,
    output wire [7:0] count_out,
    output wire       wrap_out,
    output wire [7:0] rise_count,
    output wire       sticky,
    output wire       a_seen,
    output wire       b_seen,
    output wire [3:0] accepted_id,
    output wire       batch_reject,
    // 双路权威外接面（追加在末尾，旧试验台按名连接不受影响）
    input  wire       dual_en,      // 1=双路占空设定同时装入，权威钩接管占空比较
    input  wire [7:0] duty_a,       // 甲路占空设定
    input  wire [7:0] duty_b,       // 乙路占空设定
    input  wire       a_loaded,     // 甲路设定已装入
    input  wire       b_loaded,     // 乙路设定已装入
    input  wire       lock_a,       // 1=以甲为准；0=以乙为准
    output wire [7:0] duty_live_out,// 实际参与占空比较的高拍档位（权威路）
    output wire       authority_a,  // 终局采纳的权威路：1=甲，0=乙
    output wire       dual_conflict // 双路占空设定发生冲突
);
    wire [7:0] period_live;
    wire [7:0] duty_live;
    wire [7:0] duty_cmp;
    reg  [7:0] duty_sel;
    wire [7:0] count;
    wire       wrap;
    wire       raw_high;
    wire       out_high;
    wire       out_low;

    // 占空选择：双路权威钩接管时用裁定后的档位，否则维持单路原有路径。
    // 用 if 而非三目，未接 dual_en 的旧试验台（悬空为 z）按单路走，不会传染 x。
    always @* begin
        if (dual_en)
            duty_sel = duty_cmp;
        else
            duty_sel = duty_live;
    end

    mid_reload u_mid (
        .clk(clk), .rst_n(rst_n), .load_pulse(load_pulse),
        .period_in(period_cfg), .duty_in(duty_cfg),
        .period_live(period_live), .duty_live(duty_live)
    );

    // 双路权威钩：单路装载照旧走 duty_live；双路冲突时按 lock_a 裁定唯一权威路。
    dual_lock u_lock (
        .duty_a(duty_a), .duty_b(duty_b),
        .a_loaded(a_loaded), .b_loaded(b_loaded), .lock_a(lock_a),
        .duty_eff(duty_cmp), .authority_a(authority_a), .conflict(dual_conflict)
    );

    period_counter u_cnt (
        .clk(clk), .rst_n(rst_n), .enable(enable),
        .period(period_live), .count(count), .wrap(wrap)
    );

    duty_compare u_duty (
        .count(count),
        .duty(duty_sel),
        .high(raw_high)
    );

    deadtime_insert u_dead (
        .clk(clk), .rst_n(rst_n), .raw_high(raw_high),
        .dead(dead_cfg), .out_high(out_high), .out_low(out_low)
    );

    pwm_shaper u_shape (
        .hi(out_high), .lo(out_low), .pwm_p(pwm_p), .pwm_n(pwm_n)
    );

    edge_stamp u_edge (
        .clk(clk), .rst_n(rst_n), .sample(pwm_p), .rise_count(rise_count)
    );

    fault_sticky u_fault (
        .clk(clk), .rst_n(rst_n), .fault_pulse(fault_pulse),
        .clear(clear_fault), .sticky(sticky)
    );

    dual_channel u_dual (
        .clk(clk), .rst_n(rst_n), .a_high(pwm_p), .b_high(pwm_n),
        .a_seen(a_seen), .b_seen(b_seen)
    );

    batch_pack u_batch (
        .clk(clk), .rst_n(rst_n), .pack_id(4'd1), .pack_bad(1'b0),
        .accepted_id(accepted_id), .reject(batch_reject)
    );

    assign count_out = count;
    assign wrap_out = wrap;
    assign duty_live_out = duty_sel;
endmodule
