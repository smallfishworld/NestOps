import { createRoot } from "react-dom/client";
import { useState, useEffect } from "react";
import {
  Layers,
  Server,
  Monitor,
  Laptop,
  Activity,
  Network,
  Search,
  ArrowUpRight,
  RefreshCw,
  Sun,
  Moon,
  ChevronRight,
  Globe,
  Radio,
} from "lucide-react";
import "./style.css";

type Row = {
  device: string;
  name: string;
  host: string | null;
  port: number | null;
  url: string | null;
  proxy_port: number | null;
  expected: number;
  ok: boolean;
  detail: string;
  ms: number;
  history: [number, number][];
};
type Snapshot = {
  devices: Record<string, { state: string; seen: number | null }>;
  updated: number | null;
  rows: Row[];
  error: boolean;
};
function App() {
  const [data, setData] = useState<Snapshot>({
    devices: {},
    updated: null,
    rows: [],
    error: false,
  });
  const [failed, setFailed] = useState(false);
  const [device, select] = useState("");
  const [search, filter] = useState("");
  const [bad, onlyBad] = useState(false);
  const [map, showMap] = useState(false);
  const [dark, theme] = useState(localStorage.theme === "dark");
  const [busy, loading] = useState(false);
  const [signed, setSigned] = useState<boolean | null>(null);
  const [message, notify] = useState("");
  async function login(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const key = String(new FormData(form).get("key")).trim();
    try {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key }),
      });
      if (!res.ok) {
        notify("登录失败，请核对管理密钥");
        return;
      }
      form.reset();
      notify("");
      await reload();
    } catch {
      notify("无法连接服务器");
    }
  }
  async function logout() {
    try {
      const res = await fetch("/api/logout", { method: "POST" });
      if (!res.ok) throw Error();
      window.location.reload();
    } catch {
      window.alert("退出失败，请检查连接后重试");
    }
  }
  async function reload() {
    loading(true);
    try {
      const response = await fetch("/api/status", { cache: "no-store" });
      if (response.status === 401) {
        setSigned(false);
        setData({ devices: {}, updated: null, rows: [], error: false });
        return;
      }
      if (!response.ok) throw Error();
      setData(await response.json());
      setSigned(true);
      setFailed(false);
    } catch {
      setFailed(true);
    } finally {
      loading(false);
    }
  }
  useEffect(() => {
    reload();
    const timer = setInterval(reload, 10000);
    return () => clearInterval(timer);
  }, []);
  if (!signed)
    return (
      <main className={dark ? "night" : ""}>
        <div className="gate">
          <form className="panel" onSubmit={login}>
            <span className="logo">
              <Layers />
            </span>
            <h1>NestOps</h1>
            <p>家庭网络控制台 · 管理员登录</p>
            <label>
              <input
                name="key"
                type="password"
                required
                autoComplete="current-password"
                placeholder="输入管理密钥"
                aria-label="管理密钥"
              />
            </label>
            <button disabled={busy}>登录</button>
            {(message || failed) && (
              <p role="alert">{message || "连接失败，请检查 SSH 通道"}</p>
            )}
          </form>
        </div>
      </main>
    );
  const { rows, updated } = data;
  const devices = [...new Set(rows.map((r) => r.device))];
  const errors = rows.filter((r) => !r.ok).length;
  const stale =
    failed ||
    data.error ||
    Boolean(updated && Date.now() / 1000 - updated > 90);
  const visible = rows.filter(
    (r) =>
      (!device || device === r.device) &&
      (!bad || !r.ok) &&
      [r.device, r.name, r.host, r.port, r.url]
        .join(" ")
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  return (
    <main className={dark ? "night" : ""}>
      <header>
        <div className="wrap flex items-center gap-3">
          <span className="logo">
            <Layers size={23} />
          </span>
          <strong>NestOps</strong>
          <nav>
            <button aria-pressed={!map} onClick={() => showMap(false)}>
              <Activity />
              服务总览
            </button>
            <button aria-pressed={map} onClick={() => showMap(true)}>
              <Network />
              服务拓扑
            </button>
          </nav>
          <button
            className="ml-auto icon"
            title="切换主题"
            onClick={() => {
              localStorage.theme = dark ? "light" : "dark";
              theme(!dark);
            }}
          >
            {dark ? <Sun /> : <Moon />}
          </button>
          <button onClick={logout}>退出</button>
        </div>
      </header>
      <section className="wrap">
        <div className="title flex items-center justify-between flex-wrap gap-3">
          <div>
            <small>
              <Radio /> NESTOPS / MONITOR
            </small>
            <h1>{map ? "服务拓扑" : "家庭网络总览"}</h1>
          </div>
          <div className="flex items-center gap-3 muted">
            <span>
              {updated
                ? "采集于 " + new Date(updated * 1000).toLocaleTimeString()
                : "正在采集"}{" "}
              · 每分钟检测
            </span>
            <button title="读取最新快照" className="icon" onClick={reload}>
              <RefreshCw className={busy ? "animate-spin" : ""} />
            </button>
          </div>
        </div>
        {stale && <p role="alert">采集异常或连接中断，以下仅显示上次快照。</p>}
        {!rows.length && updated ? (
          <p>尚无检测项。请按 README 创建 local/services.json 并重启服务。</p>
        ) : map ? (
          <div className="panel tree">
            <h2>
              <Network /> 采集器 → 设备 → 检测入口
            </h2>
            {devices.map((d) => (
              <article key={d}>
                <button
                  onClick={() => {
                    select(d);
                    showMap(false);
                    filter("");
                    onlyBad(false);
                  }}
                >
                  {d}
                  <ChevronRight />
                </button>
                <div>
                  {rows
                    .filter((r) => r.device === d)
                    .map((r) => (
                      <span key={r.name}>
                        <i className={r.ok ? "" : "bad"} />
                        {r.name} · {r.url ? new URL(r.url).hostname : r.port}
                      </span>
                    ))}
                </div>
              </article>
            ))}
          </div>
        ) : (
          <>
            <div className="cards">
              {devices.map((d) => {
                const group = rows.filter((r) => r.device === d),
                  count = group.filter((r) => r.ok).length;
                const agent = data.devices[d];
                const Icon =
                  d === "Ubuntu" ? Server : d === "Windows" ? Monitor : Laptop;
                return (
                  <button
                    key={d}
                    className="panel card"
                    aria-pressed={device === d}
                    onClick={() => select(device === d ? "" : d)}
                  >
                    <div className="flex items-center gap-3">
                      <span className="machine">
                        <Icon />
                      </span>
                      <div>
                        <h2>{d}</h2>
                        <code>{group.find((r) => r.host)?.host || "HTTP"}</code>
                      </div>
                      <ChevronRight className="ml-auto" />
                    </div>
                    <div className="muted mt-3">
                      Agent · {agent?.state ?? "未登记"}{" "}
                      {agent?.seen &&
                        " · " + new Date(agent.seen * 1000).toLocaleString()}
                    </div>
                    <div className="flex justify-between items-center mt-5">
                      <span>
                        <i className={count === group.length ? "" : "bad"} />
                        {count === group.length ? "全部符合预期" : "存在异常"}
                      </span>
                      <b>
                        {count} / {group.length}
                      </b>
                    </div>
                    <div className="segments">
                      {group.map((r) => (
                        <em
                          key={r.name}
                          title={r.name}
                          className={r.ok ? "" : "bad"}
                        />
                      ))}
                    </div>
                  </button>
                );
              })}
            </div>
            <div className="panel tablebox">
              <div className="tools flex gap-3 items-center flex-wrap">
                <h2>服务检测</h2>
                <button
                  aria-pressed={!bad}
                  onClick={() => {
                    onlyBad(false);
                    select("");
                    filter("");
                  }}
                >
                  全部 {rows.length}
                </button>
                <button aria-pressed={bad} onClick={() => onlyBad(true)}>
                  异常 {errors}
                </button>
                <label className="ml-auto flex items-center gap-2">
                  <Search />
                  <input
                    type="search"
                    value={search}
                    onChange={(e) => filter(e.target.value)}
                    placeholder="搜索服务、设备或端口"
                  />
                </label>
              </div>
              <div className="overflow-x-auto">
                <table>
                  <thead>
                    <tr>
                      {[
                        "服务名称",
                        "设备",
                        "检测目标",
                        "结果",
                        "耗时",
                        "最近 30 次",
                      ].map((t) => (
                        <th key={t}>{t}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((r) => (
                      <tr key={JSON.stringify([r.device, r.name])}>
                        <td>{r.name}</td>
                        <td>{r.device}</td>
                        <td>
                          {r.url ? (
                            <a
                              href={r.url}
                              title={r.url}
                              target="_blank"
                              rel="noreferrer"
                            >
                              <Globe />
                              {new URL(r.url).hostname}
                              <ArrowUpRight />
                            </a>
                          ) : (
                            <code>
                              {r.host}:{r.port}
                            </code>
                          )}
                        </td>
                        <td>
                          <span className={"pill " + (r.ok ? "" : "warn")}>
                            <i className={r.ok ? "" : "bad"} />
                            {r.detail}
                            {r.proxy_port && " · 代理 " + r.proxy_port}
                          </span>
                          {!r.ok && r.url && " 预期 " + r.expected}
                        </td>
                        <td>{r.ms} ms</td>
                        <td>
                          <div className="history">
                            {r.history.map(([ok, ms], i) => (
                              <em
                                key={i}
                                className={ok ? "" : "bad"}
                                title={
                                  (ok ? "符合预期" : "异常") +
                                  " · " +
                                  ms +
                                  " ms"
                                }
                              />
                            ))}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {!visible.length && (
                <p>{updated ? "没有匹配的检测项" : "正在等待首次检测…"}</p>
              )}
            </div>
            <footer>
              TCP 仅验证端口连通性。HTTP 401
              表示收到预期认证挑战，未验证登录或工具调用。
            </footer>
          </>
        )}
      </section>
    </main>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
