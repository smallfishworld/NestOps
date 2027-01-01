# NestOps 需求索引

下文记录已交付范围和待排期需求。实际状态以对应 Issue 为准。启动每个版本前编写独立变更，完成验证后再归档到 specs。公开记录只使用通用示例。

### v0.1 · [#1 三机只读监控与服务拓扑](https://github.com/smallfishworld/NestOps/issues/1)

按设备筛选和搜索，展示 TCP 与 HTTP 预期结果、耗时、历史及异常。

验收时在桌面和手机视口验证深色模式、服务导航和拓扑跳转。

### v0.2 · [#2 控制台登录与权限隔离](https://github.com/smallfishworld/NestOps/issues/2)

匿名访问状态接口返回 401，登录后显示清单。

验收时验证退出、会话过期和错误凭据，设备凭据不能读取管理数据。

### v0.2 · [#3 设备身份、心跳和吊销](https://github.com/smallfishworld/NestOps/issues/3)

为每台设备签发独立凭据，记录稳定 ID 与最后心跳。

验收时超时显示离线，吊销后拒绝旧凭据，重启后保留吊销状态。

### v0.2 · [#4 Ubuntu 常驻部署与访问验证](https://github.com/smallfishworld/NestOps/issues/4)

配置独立数据目录、最小权限用户服务与加密访问路径。

验收时检查自启动、重启后数据保留、三机采集和撤回步骤。

### v0.3 · [#5 跨平台 Agent 与设备详情](https://github.com/smallfishworld/NestOps/issues/5)

Linux、macOS、Windows 上报系统版本、CPU、内存、磁盘、温度可用性、网络与运行时间。

验收时区分离线和不支持的指标，设备变更地址后仍保留身份。

### v0.3 · [#6 服务管理、导航与远程访问](https://github.com/smallfishworld/NestOps/issues/6)

展示启动类型、进程、监听、日志和依赖关系，提供 WebSSH、RDP、RustDesk 入口。

验收时按设备与权限过滤，链接不携带密码，区分端口与端到端状态。

### v0.3 · [#7 MCP、OAuth 和公网检测](https://github.com/smallfishworld/NestOps/issues/7)

分层验证认证、tools/list、只读工具和 OAuth 元数据。

验收时区分内网不可达、认证失败、边缘拦截和工具错误，支持外部探针。

### v0.3 · [#8 Cloudflare 与穿透链路](https://github.com/smallfishworld/NestOps/issues/8)

关联隧道、连接数、域名、源站、证书、Nginx、FRP、反向 SSH 和 Tailscale。

验收时展示真实依赖路径，识别进程存活但转发失败的情况。

### v0.3 · [#9 Clash 多级回退监控](https://github.com/smallfishworld/NestOps/issues/9)

显示当前出口、节点延迟、订阅健康、证书风险和切换记录。

验收时模拟首选出口掉线、第一订阅失效和恢复，验证目标网站及隧道独立性。

### v0.4 · [#10 故障诊断与依赖告警合并](https://github.com/smallfishworld/NestOps/issues/10)

逐层复测设备、进程、内网、公网和认证，提供根因证据与建议。

验收时设备休眠只生成一条主告警，区分降级和完全中断。

### v0.4 · [#11 修复中心、白名单操作与审计](https://github.com/smallfishworld/NestOps/issues/11)

为服务启停、配置校验、代理切换、证书和隧道恢复提供预览、备份、复测及回滚。

验收时区分自动、确认和严格确认，记录操作者与脱敏日志，拒绝任意命令。

### v0.5 · [#12 安装中心与跨平台服务目录](https://github.com/smallfishworld/NestOps/issues/12)

管理 MCP、OAuth、SSH、Nginx、WebSSH、Clash、FRP、Tailscale、RustDesk 和可选 Docker。

验收时校验架构、依赖、端口、官方来源与哈希，支持安装升级卸载、失败回滚。

### v0.5 · [#13 三机部署模板和新机恢复](https://github.com/smallfishworld/NestOps/issues/13)

定义服务器、Mac 和 Windows 模板，支持选装、重新部署和开机自启。

验收时重复执行保留配置，标注账号登录与系统授权步骤并进行功能测试。

### v0.6 · [#14 网络迁移向导](https://github.com/smallfishworld/NestOps/issues/14)

按稳定 ID 匹配新地址，预览网关、MCP、反向代理、隧道和代理例外变更。

验收时在隔离网段演练备份、确认、逐项复测、断连保护和回滚。

### v0.6 · [#15 加密备份和独立灾难恢复](https://github.com/smallfishworld/NestOps/issues/15)

分离密钥与配置，备份资产、脚本、历史和版本，支持异机副本与日周月保留。

验收时控制台完全离线时在空机恢复并验证完整性，单独恢复凭据。

### v1.0 · [#16 历史趋势、通知与有限自动恢复](https://github.com/smallfishworld/NestOps/issues/16)

展示可用率、流量、延迟、故障时长，发送离线、恢复、切换及到期通知。

验收时独立探针检测控制台失联，演练冷却、限次、熔断和通知去重。

### v1.0 · [#17 只读运维 MCP 与智能诊断](https://github.com/smallfishworld/NestOps/issues/17)

提供健康、拓扑、历史和诊断查询，按权限脱敏返回证据。

验收时验证 AI 可解释服务降级，无法获取秘密或执行写操作。

### v0.3 · [#18 Ubuntu SSH 登录](https://github.com/smallfishworld/NestOps/issues/18)

指定用户、校验主机公钥、拒绝旧凭据、限速和退出。真实密码只由机主在本地控制台验证。
