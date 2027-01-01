# NestOps

自托管的家庭网络控制台。用一份本地清单观察 Linux、macOS 和 Windows 上的服务。

**1.0 · [趋势、告警与只读 MCP](docs/operations.md) · [网络迁移和灾备](docs/continuity.md) · [安装中心与三机模板](docs/installation.md)**　按设备筛选、搜索、异常视图、服务拓扑、深色模式、HTTP 入口导航和 SQLite 历史。拓扑展示配置归属，不推断物理连线。支持管理员会话、设备登记、心跳和吊销。默认只读，SSH 模式可选择启用[修复中心](docs/repair.md)。详见 [Ubuntu 部署与恢复](docs/ubuntu.md)。

详见 [三机部署、SSH 登录和诊断配置](docs/fleet.md)。

## 从零运行

需要 Python 3.12、uv、Node.js 24 和 npm。以下命令在仓库根目录执行。

~~~sh
uv sync --frozen --python 3.12
npm ci --prefix web
npm run build --prefix web
mkdir -p local
cp -n services.example.json local/services.json
uv run --frozen uvicorn nestops.app:app --host 127.0.0.1 --port 8800
~~~

打开 [本机控制台](http://127.0.0.1:8800)。首次启动自动生成 local/admin.key，请从本机文件读取密钥登录。示例仅检测控制台自身。启动后等待第一次采集，若首次连接早于监听就绪，下轮会更新。停止时按 Ctrl+C。

## 配置自己的设备

修改 `local/services.json` 后重启。可通过环境变量 `NESTOPS_DATA` 将整个数据目录移到仓库外。保持单进程运行，每个实例都会独立采集。

| 字段 | 含义 |
| --- | --- |
| device / name | 设备名及设备内唯一的服务名称 |
| host + port | 检查 TCP 握手，无法证明应用可用 |
| url + expected | HTTP(S) GET，仅比对响应码，默认 200，不跟随跳转。401 可验证认证挑战，无法证明登录或工具可用 |

仅填写自己管理且允许定期访问的只读目标。不要在 URL、名称或路径中填入凭据。浏览器能读取所有检测地址。HTTP 客户端不继承系统代理。HTTPS 检测可单独配置 proxy_port 使用采集器本机的 HTTP 代理，界面显示代理端口。回环地址指向运行采集器的电脑。

每轮完成后等待 60 秒，单项超时 5 秒。页面每 10 秒读取快照，刷新按钮仅读取最新快照。SQLite 保留约 24 小时，图条按时间先后展示最近 30 次。异常或超过 90 秒未更新会显示警告。

## 开发

- 后端测试用 `uv run --frozen pytest -q`。
- 前端开发时保留后端，另开终端运行 `npm run dev --prefix web`，Vite 会转发 API。
- 本地清单和数据库禁止提交。不要将预览版转发到公网或共享网络。

见[版本计划与验收标准](docs/roadmap.md)。

[OpenSpec 需求索引](openspec/backlog.md) · [里程碑](https://github.com/smallfishworld/NestOps/milestones) · [任务列表](https://github.com/smallfishworld/NestOps/issues)

[GitHub Projects 看板](https://github.com/users/smallfishworld/projects/1/views/1) · 任务按 Todo、In Progress、Done 分列，版本按里程碑筛选。看板可见性由项目所有者管理。
