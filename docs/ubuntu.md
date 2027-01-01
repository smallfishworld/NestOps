# Ubuntu 部署与恢复

使用有 Python 3.12、venv、uv、npm 和 systemd 用户管理器的普通账户。以下命令假设仓库位于 ~/.local/opt/nestops。也可在构建机执行前端构建和 uv export，将 nestops、deploy、web/dist 与 requirements.txt 传到同一目录。生产机无需安装 Node 或 uv。

~~~sh
cd ~/.local/opt/nestops
npm ci --prefix web
npm run build --prefix web
uv export --frozen --no-dev --no-emit-project -o requirements.txt
~~~

在目标机执行以下安装命令。首次部署前准备只包含授权检测目标的 services.json，示例默认检测本机。

~~~sh
set -eu
umask 077
cd ~/.local/opt/nestops
export NESTOPS_DATA="$HOME/.local/share/nestops"
mkdir -p "$NESTOPS_DATA" ~/.config/systemd/user
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
test -e "$NESTOPS_DATA/services.json" || cp services.example.json "$NESTOPS_DATA/services.json"
test -s "$NESTOPS_DATA/agent.key" || .venv/bin/python -m nestops.access register Ubuntu > "$NESTOPS_DATA/agent.key"
cp deploy/*.service ~/.config/systemd/user/
systemctl --user daemon-reload
echo http://127.0.0.1:8800 > "$NESTOPS_DATA/endpoint"
systemctl --user enable --now nestops.service nestops-heartbeat.service
loginctl show-user "$USER" -p Linger
~~~

如需无人登录启动且 Linger 为 no，由管理员执行 `sudo loginctl enable-linger "$USER"`。更新版本后执行 `systemctl --user restart nestops nestops-heartbeat`。首次心跳可能等待 30 秒，设备名与清单 device 字段严格匹配。

v0.3 启用前请阅读 [三机配置](fleet.md)。服务器本机 Agent 必须先在数据目录的 endpoint 写入 http://127.0.0.1:8800，再启动心跳。只有配置证书和 receiver.env 后才启用 nestops-receiver.service。

## 在客户端登录

在 Mac 上将下方的 server 替换为实际 SSH 别名。首条命令保持运行，SSH 模式直接使用指定的 Ubuntu 账户密码。只有未设置 SSH 模式时，才在另一个终端执行第二条复制管理密钥。

~~~sh
ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:8802:127.0.0.1:8800 server
ssh server 'cat ~/.local/share/nestops/admin.key' | pbcopy
~~~

打开 [控制台](http://127.0.0.1:8802)，按页面选择的模式登录。不要将 8800 发布到局域网或公网。单进程会话有效期八小时，重启后失效。仅使用受信任的本机环境，Cookie 不按端口隔离。需要换密钥时先停止服务，将原密钥移出数据目录妥善保管，启动后自动生成新密钥。

## 设备与权限

在服务器安装目录设置上面的 NESTOPS_DATA 后执行 `.venv/bin/python -m nestops.access revoke Ubuntu` 吊销设备。重新登记使用 `umask 077` 后运行 `.venv/bin/python -m nestops.access register Ubuntu > "$NESTOPS_DATA/agent.key"` 并重启心跳服务。同名登记使旧令牌失效。服务端登记表只保存摘要，发送端需要独立保管原始令牌。心跳仅允许提交当前设备在线信号，没有读取权限。当前两项服务使用相同的 Unix 用户，主机账户本身仍属于信任边界。

## 验证与撤回

检查两个单元均 enabled 和 active。未登录访问 /api/status 应为 401。登录查看最近心跳，重启控制台后再次登录确认历史保留。

撤回时执行 `systemctl --user disable --now nestops-receiver nestops-heartbeat nestops`，关闭本地转发。保留数据目录，恢复旧版程序和对应单元后再启动。不要将未认证的旧版暴露到网络。
