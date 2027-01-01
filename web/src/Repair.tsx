import { useState } from "react";
export type RepairState = {
  incidents?: {
    device: string;
    title: string;
    evidence: string[];
    advice: string;
  }[];
  canRepair?: boolean;
  audit?: {
    at: number;
    actor: string;
    unit: string;
    prior: string;
    result: string;
  }[];
};
type Preview = {
  title: string;
  files: string[];
  strict: boolean;
  token: string;
  unit: string;
  prior: string;
};
export function Repair({
  data,
  reload,
}: {
  data: RepairState;
  reload: () => Promise<void>;
}) {
  const [plan, setPlan] = useState<Preview | null>(null);
  const [message, setMessage] = useState("");
  const [expanded, expand] = useState(Boolean(data.incidents?.length));
  const [busy, setBusy] = useState(false);
  const [action, choose] = useState("restart-collector");
  const [phrase, enter] = useState("");
  async function submit(recheck = false) {
    setBusy(true);
    setMessage("");
    try {
      const r = await fetch(
        "/api/repair/" + (recheck ? "recheck" : plan ? "confirm" : "preview"),
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-NestOps": "repair",
          },
          body: JSON.stringify({
            action,
            phrase: plan ? phrase : undefined,
            token: plan?.token,
          }),
        },
      );
      const body = await r.json();
      if (!r.ok)
        throw Error(
          typeof body.detail === "string" ? body.detail : "请重新登录或刷新",
        );
      if (plan || recheck) {
        setMessage(body.result);
        setPlan(null);
        await reload();
      } else setPlan(body);
    } catch (error) {
      setPlan(null);
      setMessage(String(error));
    } finally {
      enter("");
      setBusy(false);
    }
  }
  return (
    <details
      className="panel fleet repair"
      open={expanded}
      onToggle={(e) => expand(e.currentTarget.open)}
    >
      <summary>诊断与修复 · {data.incidents?.length ?? 0} 项异常</summary>
      {data.incidents?.map((x, i) => (
        <article key={i}>
          <h3>
            {x.device} · {x.title}
          </h3>
          <p>{x.evidence.join(" / ")}</p>
          <b>{x.advice}</b>
        </article>
      ))}
      <div>
        <button disabled={busy || !!plan} onClick={() => submit(true)}>
          立即分层复测
        </button>
      </div>
      <h3>Ubuntu 服务修复</h3>
      {data.canRepair ? (
        <>
          <select
            aria-label="修复动作"
            disabled={busy || !!plan}
            value={action}
            onChange={(e) => {
              choose(e.target.value);
              setMessage("");
            }}
          >
            <option value="restart-collector">重启采集器</option>
            <option value="start-collector">启动采集器</option>
            <option value="stop-collector">停止采集器 · 严格确认</option>
            <option value="proxy-local">切换到 Ubuntu 代理 · 严格确认</option>
            <option value="proxy-auto">恢复 Mac 优先 · 严格确认</option>
            <option value="restore-cert">恢复接收端证书 · 严格确认</option>
            <option value="restart-tunnel">
              重连 Cloudflare 隧道 · 严格确认
            </option>
          </select>
          {plan && (
            <>
              <p>
                {plan.title} · {plan.unit} · 当前 {plan.prior}。60 秒内有效。
                {plan.files.length > 0 &&
                  "将备份：" + plan.files.join("、") + "。"}
                操作可能中断对应服务。失败后尝试恢复变更前的配置和启停状态。
              </p>
              {plan.strict && (
                <label>
                  输入服务名确认
                  <input
                    value={phrase}
                    onChange={(e) => enter(e.target.value)}
                    placeholder={plan.unit}
                  />
                </label>
              )}
            </>
          )}
          <div>
            <button
              disabled={busy || Boolean(plan?.strict && phrase !== plan.unit)}
              onClick={() => submit()}
            >
              {busy ? "执行中…" : plan ? "确认执行" : "预览修复"}
            </button>
            {plan && (
              <button
                disabled={busy}
                onClick={() => {
                  setPlan(null);
                  enter("");
                }}
              >
                取消
              </button>
            )}
          </div>
        </>
      ) : (
        <p>只读模式，未启用修复操作。</p>
      )}
      <output role="status">{message}</output>
      <h3>最近操作</h3>
      {!data.audit?.length && <p>暂无记录</p>}
      {data.audit?.map((x, i) => (
        <p key={i}>
          {new Date(x.at * 1000).toLocaleString()} · {x.actor} · {x.unit} ·{" "}
          {x.prior} → {x.result}
        </p>
      ))}
    </details>
  );
}
