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
type Preview = { token: string; unit: string; prior: string };
export function Repair({
  data,
  reload,
}: {
  data: RepairState;
  reload: () => Promise<void>;
}) {
  const [plan, setPlan] = useState<Preview | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit() {
    setBusy(true);
    setMessage("");
    try {
      const r = await fetch("/api/repair/" + (plan ? "confirm" : "preview"), {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-NestOps": "repair" },
        body: JSON.stringify({
          action: "restart-collector",
          token: plan?.token,
        }),
      });
      const body = await r.json();
      if (!r.ok)
        throw Error(
          typeof body.detail === "string" ? body.detail : "请重新登录或刷新",
        );
      if (plan) {
        setMessage(body.result);
        setPlan(null);
        await reload();
      } else setPlan(body);
    } catch (error) {
      setPlan(null);
      setMessage(String(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <details
      className="panel fleet repair"
      open={Boolean(data.incidents?.length)}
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
      <h3>Ubuntu 采集器</h3>
      {data.canRepair ? (
        <>
          <p>
            {plan
              ? plan.unit +
                " · 当前 " +
                plan.prior +
                " · 60 秒内确认。重启将短暂中断上报，复测失败时尝试恢复启停状态。"
              : "仅重启心跳服务，不涉及 SSH 和隧道。"}
          </p>
          <div>
            <button disabled={busy} onClick={submit}>
              {busy ? "处理中…" : plan ? "确认重启" : "预览重启"}
            </button>
            {plan && (
              <button disabled={busy} onClick={() => setPlan(null)}>
                取消
              </button>
            )}
          </div>
          <output>{message}</output>
        </>
      ) : (
        <p>只读模式，未启用修复操作。</p>
      )}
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
