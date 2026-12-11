import React, { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";

async function api(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

// 底栏字链：避开串帧顶栏芯片 / 场序右侧索引 / 纹深左栏 / 热格顶栏步骤
const NAV = [
  ["/", "脉册开场"],
  ["/period", "周期刻度"],
  ["/duty", "占空对照"],
  ["/edges", "高低边沿"],
  ["/dead", "死区空隙"],
  ["/mid", "中途改册"],
  ["/neighbor", "双路旁听"],
  ["/dual", "双路权威"],
  ["/batch", "合装名册"],
  ["/wave", "波形巡检"],
  ["/synth", "综合晒单"],
  ["/suite", "终局并读"],
  ["/guide", "入门导读"],
];

function Panel({ title, data, err, busy, onRefresh, extra, rich = false }) {
  return (
    <section className="panel">
      <div className="panel-tools">
        {onRefresh && (
          <button type="button" disabled={busy} onClick={onRefresh}>
            {busy ? "处理中…" : "刷新"}
          </button>
        )}
        {extra}
      </div>
      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="chip ok">本项过关</span>}
      {data?.ok === false && <span className="chip bad">本项未过</span>}
      <h2>{data?.title || title}</h2>
      <p className="summary">{data?.summary || (busy ? "读取中…" : "暂无数据")}</p>
      {!!data?.lines?.length && (
        <ol className="facts">
          {data.lines
            .filter((line) => {
              if (typeof line !== "string") return false;
              const t = line.trim();
              return t && !t.startsWith("{") && !t.startsWith("[");
            })
            .map((line, i) => (
              <li key={i}>{line}</li>
            ))}
        </ol>
      )}
      {rich && data?.samples && <AuthoritySamples samples={data.samples} />}
      {rich && data?.flip && <FlipLedger flip={data.flip} />}
      {typeof data?.report === "string" && data.report && (
        <pre className="memo">{data.report}</pre>
      )}
      {data?.table?.headers && (
        <table>
          <thead>
            <tr>
              {data.table.headers.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(data.table.rows || []).map((row, i) => (
              <tr key={i}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

const AUTHORITY_OPTIONS = [
  ["dual_lock_a", "以甲为准", "双路冲突只采纳甲路高拍，乙路设定无权单独改灯"],
  ["dual_lock_b", "以乙为准", "双路冲突只采纳乙路高拍，甲路设定不得越权"],
];

function AuthoritySamples({ samples }) {
  if (!samples?.length) return null;
  return (
    <div className="scenario-grid">
      {samples.map((s) => (
        <article key={s.id} className={"scenario" + (s.pass ? " lit" : " dim")}>
          <header>
            <h3>{s.name}</h3>
            <span className={"lamp " + (s.pass ? "on" : "off")}>{s.lamp}</span>
          </header>
          <p className="scenario-role">{s.role}</p>
          <p className="scenario-cfg">
            甲路写入 {s.duty_a}（{s.a_loaded ? "已装" : "空"}） · 乙路写入 {s.duty_b}（
            {s.b_loaded ? "已装" : "空"}）
          </p>
          <dl className="scenario-counts">
            <div><dt>权威路</dt><dd>{s.route}</dd></div>
            <div><dt>采用档位</dt><dd>{s.duty_eff}</dd></div>
            <div><dt>高拍</dt><dd>{s.highs}</dd></div>
            <div><dt>冲突</dt><dd>{s.conflict ? "是" : "否"}</dd></div>
          </dl>
        </article>
      ))}
    </div>
  );
}

function FlipLedger({ flip }) {
  if (!flip?.pair) return null;
  return (
    <table className="flip-ledger">
      <thead>
        <tr>
          <th>翻面样本</th>
          <th>以甲为准</th>
          <th>以乙为准</th>
          <th>结论是否对调</th>
        </tr>
      </thead>
      <tbody>
        {Object.entries(flip.pair).map(([sid, p]) => (
          <tr key={sid}>
            <td>{p.name}</td>
            <td>{p.under_a}</td>
            <td>{p.under_b}</td>
            <td>{p.flips ? "对调" : "未对调"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function AuthorityBar({ data, onFlip, busy }) {
  if (!data?.options?.length) return null;
  return (
    <div className="caliber-bar">
      <span className="caliber-now">当前权威：{data.authority_label}</span>
      {AUTHORITY_OPTIONS.map(([id, label, hint]) => (
        <button
          key={id}
          type="button"
          title={hint}
          disabled={busy || data.authority === id}
          className={data.authority === id ? "caliber-btn active" : "caliber-btn"}
          onClick={() => onFlip(id)}
        >
          拨到{label}
        </button>
      ))}
    </div>
  );
}

function useUi(path, method = "GET") {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      const d = await api(path, method === "POST" ? { method: "POST", body: "{}" } : undefined);
      setData(d);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, [path, method]);
  useEffect(() => {
    if (method === "GET") load();
  }, [load, method]);
  return { data, err, busy, load };
}

function Page({ title, path, method = "GET", runLabel, rich = false }) {
  const { data, err, busy, load } = useUi(path, method);
  return (
    <Panel
      title={title}
      data={data}
      err={err}
      busy={busy}
      rich={rich}
      onRefresh={method === "GET" ? load : undefined}
      extra={
        method === "POST" ? (
          <button type="button" disabled={busy} onClick={load}>
            {busy ? "处理中…" : runLabel || "跑一次"}
          </button>
        ) : null
      }
    />
  );
}

function DualPage() {
  const { data, err, busy, load } = useUi("/api/dual");
  const [flipBusy, setFlipBusy] = useState(false);
  const [flipErr, setFlipErr] = useState("");
  const flip = useCallback(
    async (authority) => {
      setFlipBusy(true);
      setFlipErr("");
      try {
        await api("/api/dual/authority", {
          method: "POST",
          body: JSON.stringify({ authority }),
        });
        await load();
      } catch (e) {
        setFlipErr(String(e.message || e));
      } finally {
        setFlipBusy(false);
      }
    },
    [load]
  );
  return (
    <Panel
      title="双路权威"
      data={data}
      err={err || flipErr}
      busy={busy}
      onRefresh={load}
      rich
      extra={<AuthorityBar data={data} onFlip={flip} busy={busy || flipBusy} />}
    />
  );
}

export default function App() {
  return (
    <div className="shell">
      <aside className="brandrail" aria-label="品牌">
        <div className="brandmark">脉宽</div>
        <p>周期 · 占空 · 死区</p>
      </aside>
      <div className="maincol">
        <header className="hero">
          <h1>脉宽</h1>
          <p>把周期刻度、占空高低和死区空隙摊开核对。不是片选移位，也不是起止位成帧。</p>
        </header>
        <main>
          <Routes>
            <Route path="/" element={<Page title="脉册开场" path="/api/catalog" />} />
            <Route path="/period" element={<Page title="周期刻度" path="/api/period" />} />
            <Route path="/duty" element={<Page title="占空对照" path="/api/duty" method="POST" runLabel="跑占空" rich />} />
            <Route path="/edges" element={<Page title="高低边沿" path="/api/edges" />} />
            <Route path="/dead" element={<Page title="死区空隙" path="/api/dead" method="POST" runLabel="跑死区" />} />
            <Route path="/mid" element={<Page title="中途改册" path="/api/mid" method="POST" runLabel="跑改册" />} />
            <Route path="/neighbor" element={<Page title="双路旁听" path="/api/neighbor" method="POST" runLabel="跑旁听" />} />
            <Route path="/dual" element={<DualPage />} />
            <Route path="/batch" element={<Page title="合装名册" path="/api/batch" method="POST" runLabel="跑合装" />} />
            <Route path="/wave" element={<Page title="波形巡检" path="/api/wave" method="POST" runLabel="跑波形" />} />
            <Route path="/synth" element={<Page title="综合晒单" path="/api/synth" method="POST" runLabel="跑综合" />} />
            <Route path="/suite" element={<Page title="终局并读" path="/api/suite" method="POST" runLabel="跑终局" />} />
            <Route path="/guide" element={<Page title="入门导读" path="/api/guide" />} />
          </Routes>
        </main>
        <nav className="bottomnav">
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              {label}
            </NavLink>
          ))}
        </nav>
      </div>
    </div>
  );
}
