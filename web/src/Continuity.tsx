import { useState } from "react";
import { Route, Download } from "lucide-react";
type Hosts = Record<string, string>;
type Plan = {
  old: Hosts;
  new: Hosts;
  gateway: string;
  cidr: string;
  probes: { device: string; name: string; port: number }[];
  confirm: string;
};
function save(data: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(data);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
async function call(path: string, body?: object) {
  const r = await fetch("/api/" + path, {
    cache: "no-store",
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json", "X-NestOps": "continuity" },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    const msg = (await r.json().catch(() => ({}))).detail;
    throw Error(typeof msg === "string" ? msg : "操作失败，请检查登录和配置");
  }
  return r;
}
export function Continuity() {
  const [old, load] = useState<Hosts>({}),
    [plan, show] = useState<Plan>(),
    [error, fail] = useState(""),
    [notice, info] = useState(""),
    [busy, lock] = useState(false);
  async function run(fn: () => Promise<void>) {
    fail("");
    info("");
    lock(true);
    try {
      await fn();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      lock(false);
    }
  }
  return (
    <details
      className="install panel continuity"
      onToggle={(e) => {
        if (e.currentTarget.open && !Object.keys(old).length)
          void run(async () => load(await (await call("migration")).json()));
      }}
    >
      <summary>
        <Route size={19} />
        迁移与灾备 <span>换网预览 · 离线恢复</span>
      </summary>
      <div className="dr-grid">
        <div>
          <b>01　网络迁移向导</b>
          <p>填写新网络。设备按登记名称匹配，预览不会改动网卡或在线配置。</p>
          {Object.keys(old).length > 0 && (
            <form
              onChange={() => show(undefined)}
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                const body = {
                  new: Object.fromEntries(
                    Object.keys(old).map((k) => [k, f.get(k)]),
                  ),
                  cidr: f.get("cidr"),
                  gateway: f.get("gateway"),
                };
                void run(async () =>
                  show(await (await call("migration", body)).json()),
                );
              }}
            >
              {[
                ["cidr", "目标网段", "10.60.0.0/24"],
                ["gateway", "新网关", "10.60.0.1"],
                ...Object.entries(old).map(([k, v], i) => [
                  k,
                  k + " · " + v,
                  "10.60.0." + (11 + i),
                ]),
              ].map(([name, label, hint]) => (
                <label key={name}>
                  {label}
                  <input
                    required
                    name={name}
                    placeholder={hint}
                    autoComplete="off"
                  />
                </label>
              ))}
              <button disabled={busy}>预览迁移</button>
            </form>
          )}
          {plan && (
            <div className="review">
              <b>02　核对变更 · {plan.probes.length} 个入口</b>
              <p>
                网关 {plan.gateway} · {plan.cidr}
              </p>
              {Object.keys(plan.new).map((k) => (
                <div key={k}>
                  <strong>{k}</strong>　{plan.old[k]} → {plan.new[k]}
                  <p>
                    {plan.probes
                      .filter((p) => p.device === k)
                      .map((p) => p.name + " (" + p.port + ")")
                      .join(" · ")}
                  </p>
                </div>
              ))}
              <p>
                接收器与 Agent 指向 {plan.new.Ubuntu}，复核 TLS
                证书。逐项核对上方 MCP 端口对应的 Cloudflare 源站及反向代理
                upstream，保留公网域名。
              </p>
              <p>
                代理例外 NO_PROXY 建议加入 {Object.values(plan.new).join(", ")}
                。云端路由、系统网关和第三方配置需要手动切换。
              </p>
              <p>
                确认码 <code>{plan.confirm}</code> ·
                在目标机运行迁移程序。任一入口失联时不发布候选目录。
              </p>
              <button
                onClick={() =>
                  save(
                    new Blob([JSON.stringify(plan, null, 2)]),
                    "migration.json",
                  )
                }
              >
                确认并下载计划
              </button>
            </div>
          )}
        </div>
        <div>
          <b>离线恢复包</b>
          <p>
            下载包含程序、服务清单和历史记录的加密备份及独立恢复脚本。密钥、设备登记和专项检测配置只通过主机命令行另行备份。
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const f = new FormData(form);
              void run(async () => {
                const password = f.get("password");
                if (password !== f.get("repeat")) throw Error("两次口令不同");
                const r = await call("backup", { password });
                save(await r.blob(), "NestOps-recovery.zip");
                form.reset();
                info("加密包已校验，下载已开始。请将口令另存。");
              });
            }}
          >
            <label>
              备份口令
              <input
                type="password"
                name="password"
                autoComplete="new-password"
                minLength={14}
                maxLength={256}
                placeholder="至少 14 个字符"
                required
              />
            </label>
            <label>
              再次输入
              <input
                type="password"
                name="repeat"
                autoComplete="new-password"
                minLength={14}
                maxLength={256}
                required
              />
            </label>
            <button className="export" disabled={busy}>
              <Download size={16} />
              加密并下载
            </button>
          </form>
          <p role="status">{notice}</p>
          <details>
            <summary>主机操作与恢复命令</summary>
            <p>
              在发布目录执行，DATA 为数据目录，VAULT
              为独立备份目录。恢复和迁移目标必须尚不存在。
            </p>
            {[
              "python nestops/rescue.py backup DATA VAULT --mirror MOUNT --rotate",
              "python nestops/rescue.py migrate DATA CANDIDATE --plan migration.json --confirm " +
                (plan?.confirm || "确认码"),
              "python rescue.py restore config.nest RESTORED",
              "python rescue.py restore config.nest FULL --credentials credentials.nest",
            ].map((line) => (
              <pre key={line}>{line}</pre>
            ))}
            <p>
              离线恢复前准备 Python 3.12、cryptography
              和依赖包。先验证副本，再手动切换服务。
            </p>
          </details>
        </div>
      </div>
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
