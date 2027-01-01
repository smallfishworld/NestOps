# operations Specification

## Purpose
家庭管理员需要在不暴露主机凭据和控制能力的情况下观察三台设备的历史质量，获得可解释的故障和恢复证据，并在控制台失效时通过独立探针发现异常。
## Requirements
### Requirement: Trends and alerts
系统 SHALL 统计可用率、延迟、故障时长、流量，并持久化去重后的异常、恢复、切换和到期事件。
#### Scenario: Repeated outage
- **WHEN** 多个下游共用一个故障入口并连续失败
- **THEN** 仅发出一次根因告警，恢复后追加一次通知。
### Requirement: Limited recovery
系统 SHALL 限制修复对象和频率，保留独立探针及审计记录。
#### Scenario: Persistent failure
- **WHEN** 重复尝试仍然失败
- **THEN** 冷却期间跳过动作，耗尽预算时熔断。
### Requirement: Read-only tools
系统 SHALL 提供脱敏的健康、拓扑、趋势和诊断查询。
#### Scenario: Unauthorized request
- **WHEN** 请求写操作或传入未定义参数
- **THEN** 返回错误且不读取原始密钥或执行动作。
