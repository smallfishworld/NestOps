# Design

## Context

单进程 FastAPI 提供静态资源和只读快照，SQLite 存储历史。

## Goals / Non-Goals

实现单管理员和仅允许心跳的设备身份。跨平台指标、远程控制和公网发布留待后续。

## Decisions

使用随机高熵管理密钥和内存会话，HttpOnly、SameSite=Strict，八小时后失效。设备令牌仅保留摘要，心跳按服务端时间计，超过 90 秒离线。Ubuntu 仅监听回环，通过 SSH 转发，避免未加密的局域网登录。

## Risks / Trade-offs

重启清空会话，需要重新登录。SSH 通道中断不影响服务器采集。具有主机账户权限的人可以读取本地密钥。

## Migration Plan

将回环检测目标改为服务器视角。数据与发行目录分离，保留旧预览，停用新服务即可撤回。

## Deployment Notes

从 Ubuntu 验证时发现部分 HTTPS 目标直连失败。为这些目标显式指定回环代理端口并在界面标示，保留其他目标的直接检测。代理路径计入历史键，避免混合两种结果。
