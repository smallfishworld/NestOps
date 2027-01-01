import { useEffect, useRef, useState } from "react";
import { Activity, Bell } from "lucide-react";
const metrics = {
  rate: "可用率",
  ms: "延迟",
  traffic: "流量",
  down: "故障时长",
};
type Metric = keyof typeof metrics;
type Point = Record<Metric, number | null>;
function height(points: Point[], key: Metric, x: number | null) {
  if (x === null) return 0;
  const max =
    key === "rate" ? 100 : Math.max(1, ...points.map((p) => p[key] ?? 0));
  return Math.max(4, (100 * x) / max) + "%";
}
type Trend = Pick<Point, "ms" | "rate"> & {
  down: number;
  sent: number | null;
  received: number | null;
  samples: number;
  points: Point[];
};
type EventRow = {
  id: number;
  ts: number;
  node: string;
  kind: string;
  message: string;
};
type Stats = {
  at: number;
  trends: Record<string, Trend>;
  events: EventRow[];
  diagnosis: {
    node: string;
    title: string;
    evidence: string[];
    advice: string;
  }[];
  policy: {
    editable: boolean;
    enabled: boolean;
    attempts: number;
    blocked: boolean;
    nextAt: number;
  };
  watch: { at: number; down: boolean } | null;
};
const size = (n: number | null) =>
  n === null
    ? "—"
    : n >= 1073741824
      ? (n / 1073741824).toFixed(2) + " GB"
      : (n / 1048576).toFixed(1) + " MB";
const stamp = (n: number) =>
  new Date(n * 1000).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
function deliver(title: string, body: string) {
  if (
    localStorage.nestAlerts === "on" &&
    "Notification" in window &&
    Notification.permission === "granted"
  ) {
    try {
      new Notification(title, { body });
    } catch {
      /* In-page alerts remain available. */
    }
  }
}
export function Operations() {
  const [metric, metricSet] = useState<Metric>("rate");
  const [hours, setHours] = useState(24),
    [data, set] = useState<Stats>(),
    [error, fail] = useState(false),
    [alerts, enable] = useState(localStorage.nestAlerts === "on"),
    [hint, msg] = useState("");
  const seen = useRef<number | null>(null),
    misses = useRef(0);
  useEffect(() => {
    let live = true;
    let retry: number | undefined;
    const ctrl = new AbortController();
    async function read() {
      try {
        const r = await fetch("/api/operations?hours=" + hours, {
          cache: "no-store",
          signal: ctrl.signal,
        });
        if (r.status === 401) {
          if (live) fail(true);
          return;
        }
        if (!r.ok) throw Error();
        const next: Stats = await r.json();
        if (!live) return;
        if (seen.current !== null)
          for (const e of [...next.events].reverse())
            if (e.id > seen.current)
              deliver(e.node + " · " + e.kind, e.message);
        seen.current = next.events[0]?.id ?? 0;
        misses.current = 0;
        if (!next.at) retry = window.setTimeout(read, 3000);
        set(next);
        fail(false);
      } catch {
        if (live) {
          fail(true);
          if (++misses.current === 2)
            deliver("NestOps", "连续两次无法连接控制台");
        }
      }
    }
    void read();
    const timer = setInterval(read, 60000);
    return () => {
      live = false;
      clearInterval(timer);
      window.clearTimeout(retry);
      ctrl.abort();
    };
  }, [hours]);
  async function changePolicy(enabled: boolean) {
    if (
      !data ||
      !window.confirm(
        enabled
          ? "本次控制台运行期间，允许在连续三次检测到 Ubuntu 心跳异常且服务标记为 failed 后尝试启动。每 24 小时最多两次，间隔至少 10 分钟。确认启用？"
          : "确认停止后续自动恢复？",
      )
    )
      return;
    try {
      const response = await fetch("/api/operations/heartbeat", {
        method: "POST",
        headers: {
          "X-NestOps": "heartbeat",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ enabled, confirm: "nestops-heartbeat.service" }),
      });
      if (!response.ok) throw Error();
      set((current) =>
        current
          ? { ...current, policy: { ...current.policy, enabled } }
          : current,
      );
      msg(enabled ? "仅本次控制台运行有效，重启后关闭" : "已关闭自动恢复");
    } catch {
      msg("策略变更失败，请刷新后检查管理员权限");
    }
  }
  async function toggle() {
    if (
      !alerts &&
      (!("Notification" in window) ||
        (await Notification.requestPermission()) !== "granted")
    ) {
      msg("浏览器未授权，仍可查看站内通知");
      return;
    }
    localStorage.nestAlerts = alerts ? "off" : "on";
    enable(!alerts);
    msg("");
  }
  const stale = !data?.at || Date.now() / 1000 - data.at > 150;
  const watch = !data?.watch
    ? "探针等待上报"
    : Date.now() / 1000 - data.watch.at > 155
      ? "探针过期"
      : data.watch.down
        ? "探针告警"
        : "独立探针正常";
  return (
    <details className="panel install ops">
      <summary>
        <Activity size={19} />
        趋势与通知{" "}
        <span>
          {data?.events[0]
            ? data.events[0].node + " · " + data.events[0].kind
            : "暂无事件"}
        </span>
      </summary>
      <div className="flex flex-wrap gap-2 items-center">
        {[1, 24, 168].map((h) => (
          <button
            key={h}
            aria-pressed={h === hours}
            onClick={() => setHours(h)}
          >
            {h === 168 ? "7 天" : h + " 小时"}
          </button>
        ))}
        <select
          aria-label="趋势指标"
          value={metric}
          onChange={(e) => metricSet(e.target.value as Metric)}
        >
          {Object.entries(metrics).map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </select>
        <button onClick={toggle}>
          <Bell size={15} />
          {alerts ? "关闭桌面通知" : "开启桌面通知"}
        </button>
      </div>
      {hint && <p>{hint}</p>}
      {(error || stale) && (
        <p role="alert">
          {error ? "无法刷新运维数据，请检查连接与登录状态" : "等待新鲜样本"}
        </p>
      )}
      {data && (
        <>
          <p>
            基础探测成功率 · 成功请求平均延迟 · 任一入口异常的估计时长 ·
            设备收发总量。空白时段无数据。
          </p>
          <div className="ops-grid">
            {Object.entries(data.trends).map(([node, x]) => (
              <article key={node}>
                <div className="flex justify-between">
                  <b>{node}</b>
                  <strong>{x.rate === null ? "—" : x.rate + "%"}</strong>
                </div>
                <div className="bars">
                  {x.points.map((point, i) => (
                    <i
                      key={i}
                      title={
                        stamp(
                          Math.floor(Date.now() / 1000) -
                            (24 - i) * hours * 150,
                        ) +
                        " · " +
                        (point[metric] === null
                          ? "无采样"
                          : metric === "traffic"
                            ? size(point.traffic)
                            : point[metric] +
                              {
                                rate: "%",
                                ms: " ms",
                                down: " 秒",
                                traffic: "",
                              }[metric])
                      }
                    >
                      <em
                        style={{
                          height: height(x.points, metric, point[metric]),
                          background:
                            metric === "rate"
                              ? point.rate === 100
                                ? "var(--green)"
                                : "var(--red)"
                              : metric === "down"
                                ? "var(--red)"
                                : "var(--accent)",
                        }}
                      />
                    </i>
                  ))}
                </div>
                <p>
                  {x.samples} 次采样 · {x.ms ?? "—"} ms · 异常{" "}
                  {Math.round(x.down / 60)} 分钟
                </p>
                <div>
                  ↑ {size(x.sent)}　↓ {size(x.received)}
                </div>
              </article>
            ))}
          </div>
          <div className="dr-grid">
            <div>
              <h3>诊断与恢复</h3>
              <p>
                {watch} ·{" "}
                {data.policy.enabled ? "心跳自动恢复已启用" : "自动恢复关闭"} ·
                24 小时已用 {data.policy.attempts}/2 次
              </p>
              {data.policy.editable && (
                <button onClick={() => changePolicy(!data.policy.enabled)}>
                  {data.policy.enabled
                    ? "停用心跳自动恢复"
                    : "临时启用心跳自动恢复"}
                </button>
              )}
              {data.policy.blocked ? (
                <p role="alert">
                  已熔断，{stamp(data.policy.nextAt)} 后重新评估
                </p>
              ) : data.policy.nextAt > Date.now() / 1000 ? (
                <p>冷却至 {stamp(data.policy.nextAt)}</p>
              ) : null}
              {!data.diagnosis.length && !stale && <p>本轮没有发现故障</p>}
              {data.diagnosis.map((d, i) => (
                <div key={i}>
                  <b>
                    {d.node} · {d.title}
                  </b>
                  <p>
                    {d.evidence.join(" · ")}
                    <br />
                    {d.advice}
                  </p>
                </div>
              ))}
              <p>
                只读 MCP 提供健康、拓扑、24 小时历史和诊断。通过 SSH
                启动，无公网监听。
              </p>
            </div>
            <div>
              <h3>通知记录</h3>
              <div className="inbox">
                {!data.events.length && <p>尚无通知</p>}
                {data.events.map((e) => (
                  <div key={e.id}>
                    <b>
                      {e.node} · {e.kind}
                    </b>
                    <time>{stamp(e.ts)}</time>
                    <p>{e.message}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </details>
  );
}
