// 双路权威钩：甲乙两路各自装一份占空设定时，由本钩裁定终局以哪一路为准。
//   lock_a = 1（以甲为准）：两路都装且互相不一致时，占空比较只看甲路高拍档位，
//                            乙路设定无权单独更改状态灯；
//   lock_a = 0（以乙为准）：两路都装且互相不一致时，全部只采纳乙路高拍档位，
//                            甲路设定不得越权干预。
// 只装单路时原有通过规矩不变：装哪一路就照哪一路算，权威身份随之落到该路。
// 本模块为纯组合逻辑，所有分支都赋值，综合后不会留下锁存痕迹。
module dual_lock (
    input  wire [7:0] duty_a,
    input  wire [7:0] duty_b,
    input  wire       a_loaded,
    input  wire       b_loaded,
    input  wire       lock_a,
    output reg  [7:0] duty_eff,
    output reg        authority_a,
    output wire       conflict
);
    // 两路都装且档位不一致，才算双路占空冲突。
    assign conflict = a_loaded && b_loaded && (duty_a != duty_b);

    always @* begin
        if (a_loaded && b_loaded) begin
            // 双路冲突：权威钩只认选中的那一路，另一路不得越权干预。
            duty_eff    = lock_a ? duty_a : duty_b;
            authority_a = lock_a;
        end else if (a_loaded) begin
            // 只装甲路：原有通过规矩不变。
            duty_eff    = duty_a;
            authority_a = 1'b1;
        end else if (b_loaded) begin
            // 只装乙路：原有通过规矩不变。
            duty_eff    = duty_b;
            authority_a = 1'b0;
        end else begin
            duty_eff    = 8'd0;
            authority_a = lock_a;
        end
    end
endmodule
