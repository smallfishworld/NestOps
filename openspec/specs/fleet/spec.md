# fleet Specification

## Purpose
为家庭三平台设备提供有身份的实时指标、可区分的离线状态和可复核的应用层检测，并仅允许指定的服务器账户通过已验证的 SSH 服务器访问管理界面。

## Requirements
### Requirement: 设备指标
每台 Agent SHALL 在地址变化后保留身份，提供系统、CPU、内存、磁盘、网卡、运行时间、可用温度及指定服务状态。
#### Scenario: 上报中断
- **WHEN** 超过 90 秒未收到上报
- **THEN** 显示离线和上次数据时间，恢复上报后自动上线
### Requirement: 登录
启用 SSH 模式后系统 SHALL 仅接受允许的本机 SSH 账户密码。
#### Scenario: 访问隔离
- **WHEN** 访问者使用旧管理密钥或设备凭据
- **THEN** 拒绝访问控制台数据
### Requirement: 诊断
控制台 SHALL 分层呈现端口、认证、工具调用、隧道和代理检测，缺失证据时不推断正常。
#### Scenario: 入口可达但调用失败
- **WHEN** HTTP 符合预期而工具调用失败
- **THEN** 记录独立的失败结果
