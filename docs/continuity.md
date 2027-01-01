# 网络迁移和独立恢复

登录控制台，打开「迁移与灾备」。向导按已登记且未吊销的 Ubuntu、macOS、Windows 三个名称识别设备。它们是当前注册表主键，换网时保持不变。每个名称需要唯一的私有 IPv4 地址。暂不处理多网卡地址歧义或 IPv6。

## 换网前

1. 先做双包备份并在另一台主机试恢复，保留独立登录路径。不要用唯一的远程管理通道修改它自身的网络。
2. 填写目标 CIDR、网关和三机新地址，核对端口、反向代理 upstream、Cloudflare 源站和代理例外。冲突、网络地址、广播地址或越界会被拒绝。下载 migration.json，妥善保管其中的内网信息。
3. 在新地址可达的主机上，从版本目录执行下列命令。确认码来自预览，用于核对清单和计划，不能代替身份认证。请使用自己生成且核对过的计划。

~~~sh
.venv/bin/python nestops/rescue.py migrate ~/.local/share/nestops ~/candidate \
  --plan migration.json --confirm "预览确认码"
~~~

程序在目标同级 snapshots 创建加密副本，重写副本内的服务和专项检测地址、接收器绑定、代理环境变量及本机 endpoint。按清单逐项建立 TCP 连接。端口失败、清单过期或确认码错误时不发布候选目录，原目录不变。候选目录含解密后的凭据，请限制访问。

4. 逐一确认目标机身份、证书 SAN、Agent 接收端、路由器网关、反向代理、隧道源站及代理例外。在独立端口启动候选控制台，确认三机心跳和应用层检查。外部系统需人工授权变更，向导不会直接修改网卡、DNS、网关或云端路由。TCP 成功仅代表端口可连。
5. 维护窗口内切换服务工作目录和数据路径。保留原目录、服务定义和旧地址。切换后若失联，从独立入口恢复旧路径、外部路由和地址，再复测。程序自动保护范围截止到候选目录发布前。

## 备份策略

浏览器下载包含常规加密包和独立脚本。常规包保存 NestOps 程序、前端构建、服务清单、公开证书、版本信息、SQLite 历史和修复审计。不要在服务名、路径或说明中填写秘密。控制台不会导出设备凭据。完整备份使用下面的本地命令。

~~~sh
.venv/bin/python nestops/rescue.py backup ~/.local/share/nestops ~/vault \
  --mirror /mnt/backup/nestops --rotate
~~~

先确认异机目录已挂载。没有挂载时省略 --mirror 仅做本地备份。两个独立口令各至少 14 字符，建议使用密码管理器随机生成并异地保存。采用 scrypt 派生密钥和 AES-256-GCM 认证加密。credentials.nest 包含设备登记、密钥、运行环境、接收端及专项检测配置。两包配对恢复时检查快照 ID。仅备份 NestOps 管理目录内的白名单文件，外部 Cloudflare、Clash、系统账号和其他机器上的独立密钥需另行保存。

每次执行 --rotate 后在各目标保留最近 7 个有快照的日期、4 个自然周及 12 个自然月各自的最新副本，取并集。默认不清理，未自动创建定时任务。命令只在两份副本写入并校验后执行轮换。SQLite 逐库在线快照，不保证多个文件之间的全局事务一致性。

## 控制台和网络均不可用时

将可信副本目录复制到同架构的干净主机。Ubuntu 发布目录提供与 Python 3.12 和 Linux x64 匹配的 offline.zip，内含依赖 wheel 和锁定哈希。其他平台请提前准备兼容环境。请从独立可信渠道核对恢复脚本和依赖清单，勿直接运行来源不明的脚本。

~~~sh
python3 -m zipfile -e offline.zip bootstrap
python3 -m venv recovery-env
recovery-env/bin/python -m pip install --no-index --find-links bootstrap/wheels \
  --require-hashes -r bootstrap/requirements.txt
recovery-env/bin/python rescue.py restore config.nest inspection
recovery-env/bin/python rescue.py restore-secrets credentials.nest private-check
recovery-env/bin/python rescue.py restore config.nest recovered --credentials credentials.nest
~~~

三个目标均须尚不存在。常规包可独立检查，凭据也可仅导出至隔离目录。正式恢复请使用同批次双包。确认环境变量、SSH 登录方式及权限后可先在隔离网络启动回环测试实例。

~~~sh
PYTHON="$PWD/recovery-env/bin/python"
cd recovered
NESTOPS_DATA="$PWD/data" NESTOPS_SSH_USER="<本机已授权账户>" \
 "$PYTHON" -m uvicorn nestops.app:app --host 127.0.0.1 --port 18906
~~~

按 [Ubuntu 运维说明](ubuntu.md) 复核服务定义和自启动项。不要直接加载未经检查的环境文件。恢复完成后安全清理多余明文副本。

## v0.6 验收范围

在隔离网络命名空间内将三个虚拟接口从原网段切换到测试网段。使用模拟监听器测 9 个实际清单端口，故意关闭一个后确认拒绝发布，再恢复入口并通过检查。在无外网、无原控制台的空目录中，从镜像副本离线安装依赖、恢复两包、校验 SQLite 并启动控制台。Mac 和 Windows 使用临时样例验证地址变化及恢复，另将 Mac 测试副本传至 Ubuntu 恢复并比对摘要。没有改动真实网络或执行生产切换。
