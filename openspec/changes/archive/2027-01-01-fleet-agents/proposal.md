# Proposal
## Why
端口连通无法判断主机负载、进程状态或认证链路。用户希望通过 Ubuntu SSH 账户登录。
## What Changes
部署三平台采集、设备详情和服务专项检测，切换服务器登录方式。
## Capabilities
### New Capabilities
- `fleet` 主机、服务和 SSH 身份。
## Impact
新增只写 TLS 监听。管理界面仍仅回环可达。
