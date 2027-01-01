# 服务监控

## Purpose

为家庭设备提供只读检测、搜索、导航和近期历史。通过明确区分 TCP 端口连通和 HTTP 预期状态，避免将网络层成功误判为应用认证成功。

## Requirements

### Requirement: 周期采集
控制台 SHALL 定期按清单采集 TCP 和 HTTP 结果，保留近期历史并展示采集时间。

#### Scenario: 认证挑战
- **WHEN** 目标期望 401 并返回 401
- **THEN** 显示 HTTP 401 符合预期，不宣称工具调用通过
