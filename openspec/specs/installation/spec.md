# installation Specification

## Purpose
家庭网络管理员可以为三台不同操作系统的电脑生成可重复执行的部署清单，在不干扰既有服务、账号和网络环境的条件下验证软件来源、安装新副本并恢复失败的变更。

## Requirements
### Requirement: Deployment templates
系统 SHALL 仅向已登录用户提供 Ubuntu、macOS 和 Windows 选装模板，列出自启动和人工授权步骤。
#### Scenario: Export
- **WHEN** 选择设备和组件
- **THEN** 导出无凭据的部署包并说明依赖、端口及授权。
### Requirement: Isolated installation
安装器 SHALL 校验目标平台和软件摘要，支持独立安装、重装、升级和卸载，保留用户配置。
#### Scenario: Rollback
- **WHEN** 切换后健康检查失败
- **THEN** 恢复之前的可用版本，已有服务保持运行。
