# 安装中心与三机恢复

登录后展开「安装中心」，选择设备和组件。默认选项可调整，下载的 ZIP 包包含安装器、计划、所选组件的操作说明和可选 Agent。请仅从自己的受信控制台下载并在目标设备的新目录解压。包内没有登录凭据、订阅、隧道令牌和已有配置。控制台不向 Agent 下发命令。

| 模板 | 适用架构 | 受管 Agent 自启 |
| --- | --- | --- |
| Ubuntu | x86_64 | systemd 用户服务，需要无人登录开机启动时由管理员启用 linger |
| macOS | Apple Silicon | LaunchAgent，登录生效 |
| Windows | x64 | 启动文件夹，登录生效 |

## 执行顺序

1. 使用 Python 3.11+，推荐 3.12 虚拟环境。选择 Agent 时先在此环境安装 psutil。使用同一解释器执行后续命令。在 macOS 和 Ubuntu 可将 python 换为 python3。
2. 查看 README.txt 和 plan.json。执行 `python deploy.py check` 校验架构、依赖和常见回环 TCP 端口。占用会提示，文件安装无需释放端口。实际监听地址、映射和端口须在启用前逐项确认。
3. 执行 `python deploy.py install`。FRP 客户端、Mihomo 和 cloudflared 按官方 GitHub Release 下载，或预先将同名压缩包或二进制放在部署脚本旁。摘要固定在仓库 nestops/assets.json，下载或离线读取后均核对 SHA-256。Agent 直接随包提供。摘要不能证明部署包本身可信。
4. 执行 `python deploy.py verify` 检查已安装文件摘要、二进制版本和 Agent 本机采集。组件在用户主目录 .nestops-managed/current。安装不会启动网络服务。启动前在同级 config 目录单独恢复个人配置，核对账号、接收端、证书、端口和访问控制。按服务文档显式指定配置路径。
5. 需要新 Agent 时按[设备登记](fleet.md)准备 config 下的 endpoint、receiver.crt、agent.key。避免重复登记同名在线设备。使用 `python startup.py enable` 写入独立启动项，下一次登录生效。卸载前使用原解释器和原部署包执行 `python startup.py disable`，并手动停止受管副本。不会接管原 Agent。

## 版本与恢复

每份部署包对应完整受管组件集。保留仍需要的组件，先停止受管副本，再用 reinstall 重装或用新版部署包的 upgrade 更新。两者与 install 使用同一事务。切换前后都做检查，后检失败恢复原目录。rollback 交换 current 和 previous，uninstall 删除两个版本并保留 config。命令格式均为 `python deploy.py 操作名`。锁目录 busy 防止并行修改。若遇断电，先确认没有安装进程，再检查 current、previous 并备份，必要时手工移回 previous 后清理锁。自动回滚覆盖安装过程报错，不保证断电恢复。

MCP、OAuth、OpenSSH、Nginx、WebSSH、Tailscale、RustDesk 和 Docker 提供人工安装、恢复与授权指引。不会自动变更管理员权限、系统服务、防火墙、路由或账户。纯人工清单请直接阅读 README.txt。

## v0.5 验收记录

三台真实设备使用独立临时目录安装 FRP 客户端和 Agent。Ubuntu 另含 Mihomo 和 cloudflared。验证重装保留配置，切换后破坏新文件触发摘要失败，断言恢复原文件身份和可执行性，再手工回滚、卸载并检查配置。未启用新服务、自启项或真实隧道。未实测跨版本升级、重启登录及第三方人工安装。浏览器测试覆盖三模板切换、取消选装、下载和窄屏宽度。
