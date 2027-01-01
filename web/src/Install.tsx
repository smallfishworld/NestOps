import { useState } from "react";
import { PackageOpen, Download } from "lucide-react";
type Template = {
  target: string;
  start: string;
  defaults: string[];
  items: {
    id: string;
    title: string;
    note: string;
    link: string;
    version: string | null;
    port: number;
  }[];
};
export function Install() {
  const [templates, set] = useState<Record<string, Template>>({});
  const [device, select] = useState("Ubuntu"),
    [ids, pick] = useState<string[]>([]),
    [error, fail] = useState(false);
  const t = templates[device];
  async function load() {
    fail(false);
    try {
      const res = await fetch("/api/installation", { cache: "no-store" });
      if (!res.ok) throw Error();
      const data = await res.json();
      set(data);
      pick(data[device].defaults);
    } catch {
      fail(true);
    }
  }
  const count =
    t?.items.filter((i) => ids.includes(i.id) && i.version).length || 0;
  return (
    <details
      className="install panel"
      onToggle={(e) => {
        if (e.currentTarget.open && !t) void load();
      }}
    >
      <summary>
        <PackageOpen size={19} />
        安装中心 <span>三机部署模板</span>
      </summary>
      {error ? (
        <p role="alert">无法载入模板，请重新登录或关闭后重试。</p>
      ) : !t ? (
        <p>正在读取模板…</p>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            {Object.keys(templates).map((k) => (
              <button
                key={k}
                aria-pressed={k === device}
                onClick={() => {
                  select(k);
                  pick(templates[k].defaults);
                }}
              >
                {k}
              </button>
            ))}
            <button onClick={() => pick(t.defaults)}>恢复推荐</button>
          </div>
          <p>
            {t.target} · Python 3.11+ · Agent 可选用{t.start}
          </p>
          <div className="choices">
            {t.items.map((i) => (
              <div key={i.id} className={ids.includes(i.id) ? "chosen" : ""}>
                <label>
                  <input
                    type="checkbox"
                    checked={ids.includes(i.id)}
                    onChange={(e) =>
                      pick(
                        e.target.checked
                          ? [...ids, i.id]
                          : ids.filter((x) => x !== i.id),
                      )
                    }
                  />
                  {i.title}
                </label>
                <small>
                  {i.version ? "文件安装 · " + i.version : "人工配置"}
                  {i.port ? " · TCP " + i.port : ""} ·{" "}
                  <a href={i.link} target="_blank" rel="noreferrer">
                    参考文档 ↗
                  </a>
                </small>
                <p>{i.note}</p>
              </div>
            ))}
          </div>
          <p>
            在目标机解压，先运行 <code>python deploy.py check</code>，确认后运行{" "}
            <code>python deploy.py install</code>
            。仅替换独立目录中整套受管文件，不启动服务。请先停用受管副本并保留要继续使用的组件。
          </p>
          <div className="flex flex-wrap gap-3 items-center">
            <b>
              文件安装 {count} · 人工配置 {ids.length - count}
            </b>
            {ids.length ? (
              <a
                className="export"
                download
                href={"/api/installation/" + device + "?items=" + ids.join(",")}
              >
                <Download size={16} />
                下载{count ? "部署包" : "操作清单"}
              </a>
            ) : (
              "请先选择组件"
            )}
          </div>
        </>
      )}
    </details>
  );
}
