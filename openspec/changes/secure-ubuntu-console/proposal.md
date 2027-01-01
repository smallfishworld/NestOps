# Proposal

## Why

采集器迁移到常驻主机后，服务清单需要访问控制。设备在线性需要独立的心跳证据。

## What Changes

- 管理员登录、退出、会话过期和设备凭据隔离。
- 增加心跳、吊销及状态展示，部署用户服务。

## Capabilities

### New Capabilities
- `console-access` 保护监控数据并验证上报者。

### Modified Capabilities

无。

## Impact

状态接口需要登录。保留旧采集配置，客户端需更新。仅通过本机或 SSH 访问。
