# v0.3 运维手册

## 三个平台

每台设备使用稳定的设备名称和独立凭据。设备名作为登记 ID，应与 services.json 中的 device 一致。用户终端登录前 Mac LaunchAgent 与 Windows 计划任务不运行。Ubuntu 用户单元使用 Linger。采样间隔约 30 秒，超过 90 秒未收到数据展示离线，上次样本保留。IP 地址变化不影响设备令牌，固定端口检测地址仍需维护。

Agent 只需要 Python 3.12、psutil 和 nestops/agent.py。独立安装时将 endpoint、agent.key、receiver.crt 与脚本放在同一受限目录，或通过 NESTOPS_DATA 指定。使用专用虚拟环境，Mac LaunchAgent 运行 python agent.py，Windows 计划任务登录时运行 pythonw.exe agent.py。只向控制台发送汇总指标、指定进程状态和服务端口。温度只认平台可提供的 CPU 传感器。进程与 TCP 连接均不能证明远程操作完整成功。

## 接收端与登录

服务器数据目录为 ~/.local/share/nestops。在 console.env 设置 NESTOPS_SSH_USER 为允许的 SSH 用户。后端核对本机 Ed25519 公钥后仅向回环地址的 OpenSSH 发起密码认证，不启动 shell。保留空格，不保存密码。连续失败 5 次需等待一分钟。管理密钥登录仅用于未设置此参数的独立安装。生产升级时必须保留 console.env 并确认 /api/auth-mode 返回 ssh=true。仅通过受信任的本地 SSH 转发登录。

在 receiver.env 设置 NESTOPS_BIND 为服务器局域网 IP。receiver.crt 的 SAN 须匹配此地址，私钥 receiver.key 仅服务端可读。将证书经可信通道分发给设备。endpoint 填 https://服务器地址:8803，服务器本机可使用 http://127.0.0.1:8800。接收器只提供 POST /api/heartbeat。变更 IP 或轮换证书时同步更新客户端。保管好登记令牌，严禁将私钥、令牌和运行清单提交到 Git。

## 诊断

本地 checks.json 为数组，每项包括 name、type。支持 tunnel（Cloudflare /ready）、oauth（元数据与边缘证书）、mcp（HTTPS + headers）、http 以及 mihomo（socket）。HTTPS 探测可设置专用 proxy。该文件可能包含高权限凭据，应设为 0600，父目录 0700。控制台仅下发结果。MCP 调用限于初始化、工具清单和 get_config，返回正文不保存。代理使用私有 Unix socket，具备控制权限，不能发布到 LAN。每 5 分钟采集，最近 10 次变化保存在进程内，重启清空。

服务的 startup、via 是管理员在 services.json 中登记的属性。展开服务名称查看探测记录，WebSSH 可直接跳转，RDP 可下载连接文件，RustDesk 可复制地址。服务日志仅指检测记录，不读取系统原始日志。代理出口探测不代表独立异地监测。界面不会自动执行修复。
