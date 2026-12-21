# 0.3 单实例后端与地区出口

在仓库根目录执行 `./scripts/start-local.sh`。控制地址、管理码、证书和云节点前置条件见[内测手册](../docs/internal-test.md)。生产式联调用 `python -m control_plane.local`，不要将 `control_plane.app:app` 的 v1 演示服务作为真实后端。

## 接口

- 本机后台使用独立的 Bearer 管理码。GET /v2/admin/status 汇总用户、节点和连接。POST /v2/admin/memberships 建立或调整订阅，POST /v2/admin/inspect 仅读 SSH 指纹。POST /v2/admin/nodes 首次接入或继续部署，POST /v2/admin/nodes/{id}/pause 控制新分配。
- 用户通过 POST /v2/login 登录，GET /v2/me?platform=windows 等查看当前权益、最近连接及流量，POST /v2/connections 申请地区，POST /v2/connections/{id}/close 回收自己的连接。POST /v2/logout 撤销登录令牌。凭据只在申请成功时返回。鉴权和地区校验由服务端执行。
- 数据目录默认 ~/.regional-vpn/server。数据库自动创建空表，首次用独立目录，不与旧演示数据库混用。版本更新前停服备份 control.db 与 keys，回退时恢复同一版本的程序和数据目录。create_all 不会自动变更已有列。

## 会话和数据

同一用户每次订阅生成一个独立套餐版本、地区绑定、金额（分）和收款标记。更新时关闭此前权益并回收旧会话。会话历史按用户、订阅、设备、节点关联，记录申请、首次观察到连接、关闭、有效期和上下行字节。后台展示最近创建的 100 个用户，连接优先显示未关闭的会话，用户最多展示 30 条，后台最多 100 条。累计流量从全部记录计算。

单实例通过 SQLite 短事务预留容量，SSH 请求在事务提交后按节点串行执行。按占用比例、累计分配与容量排序，排除暂停、过载或心跳过旧节点。节点无对外管理 API。后台每轮完成后等待约 10 秒，通过固定指纹的 SSH 通道同步授权和计数。节点本地定时器每 5 秒采样并清理到期授权。节点重启将丢失内存中的临时凭据，用户需重新连接。

服务不记录用户访问的网站、检测页面所得 IP 或 SSH 密码。节点的授权密码只发给 IKEv2 服务和本次申请的设备，数据库不存明文。系统 VPN 可能在本机保留本次凭据，手动设置后请主动清理。管理私钥可以操作远端主机，需像保护云平台管理权限一样保护该目录。

## 验证

使用 Python 3.11+ 安装 service/requirements.txt，在仓库根目录执行 `.venv/bin/python -m pytest -q service/tests`。单元测试使用临时目录、进程内 SSH 测试端或模拟节点，不访问真实云主机。
