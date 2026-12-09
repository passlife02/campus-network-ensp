# 验收测试

按这份清单逐项打勾，任何一项不过都要回到对应章节查。
每项都写清了「在哪台设备执行」和「期望结果」，可以照着做，不用猜。

> 环境假设：eNSP 里已按 `docs/deploy.md` 导入 21 台设备并连线，
> 各设备已 `startup saved-configuration` 加载 `configs/<设备名>.cfg` 并重启。

## 阶段一 · 二层与接入（单台设备）

| # | 设备 | 操作 | 期望 |
|---|---|---|---|
| 1.1 | 任一 ACC | `display port vlan` | 接入口 PVID 是对应业务 VLAN，Tagged 为空 |
| 1.2 | 任一 ACC | `display port vlan active` | 上行两条 trunk 均为 `T: <业务VLAN> 99` |
| 1.3 | 任一 ACC | `display stp brief` | 两条上行，一条 `FORWARDING/Root`，一条 `ALTE/Discarding` |
| 1.4 | 任一 ACC | `display vlan` | 业务 VLAN 与 99 都是 `UT:GE0/0/23(U) GE0/0/24(U)` |
| 1.5 | AGG1 | `display eth-trunk 11` | 两个成员口均 `Selected`，`Up` |

## 阶段二 · 网关与冗余

| # | 设备 | 操作 | 期望 |
|---|---|---|---|
| 2.1 | AGG1/AGG2 | `display vrrp brief` | 同一 VLAN 一台 `Master` 一台 `Backup` |
| 2.2 | AGG1 | 断开一条上行 | VRRP 不变（VRRP 走 SVI，与上行无关），OSPF 邻居在一台 CORE 上掉 |
| 2.3 | AGG1 | 断开到 CORE1 的上行 | `display ospf peer brief` 只剩 CORE2 一个 Full，业务不断 |
| 2.4 | AGG1 | 主设备断电 | 备份 3 秒内变 Master，`display vrrp` 的 State 变化，终端 ping 丢 2~4 包 |
| 2.5 | 任一 ACC | 拔掉一条上行 | `display stp brief` 备用口 30 秒内转 FORWARDING |

## 阶段三 · 路由

| # | 设备 | 操作 | 期望 |
|---|---|---|---|
| 3.1 | CORE1 | `display ospf peer brief` | 与 CORE2、AGG1–4、AC1 全部 `Full` |
| 3.2 | CORE1 | `display ospf lsdb` | 有 `Router`/`Network`/`Sum-Net` 三类，ABR 上能看到 `Sum-Asbr` |
| 3.3 | CORE1 | `display ip routing-table` | 13 个业务网段 + 互联段 + `0.0.0.0/0` 指向 10.0.200.2 |
| 3.4 | AGG3 | `display ip routing-table 10.40.40.0` | 下一跳是 CORE1 或 CORE2 的互联地址 |
| 3.5 | ACC1 | 无三层路由 | 接入交换机是纯二层，`display ip routing-table` 只有管理网段 |

## 阶段四 · 端到端连通

在办公区终端（接 ACC1 的一个 access 口，VLAN 10）上执行：

| # | 目标 | 期望 | 说明 |
|---|---|---|---|
| 4.1 | `ping 10.10.10.1` | 通 | 本网段网关（VRRP 虚地址） |
| 4.2 | `ping 10.20.20.1` | 通 | 跨区域到教学区网关 |
| 4.3 | `ping 10.40.40.10 443` | 通 | 服务器门户，ACL 3000 permit |
| 4.4 | `ping 10.40.40.10 22` | 不通 | ACL 3000 无此端口规则，落到 deny |
| 4.5 | `ping 203.0.113.1` | 通 | 出公网，经过 NAT |
| 4.6 | `tracert 203.0.113.1` | 路径 `10.10.10.1 → 10.0.x.1 → 10.0.200.2 → 10.0.203.2 → 203.0.113.1` | 经过核心、防火墙、出口 |

在宿舍区终端（VLAN 30）上：

| # | 目标 | 期望 |
|---|---|---|
| 4.7 | `ping 10.40.40.10 443` | 不通（ACL 3000 对宿舍区全 deny） |
| 4.8 | `ping 203.0.113.1` | 通 |

在访客无线终端（VLAN 101）上：

| # | 目标 | 期望 |
|---|---|---|
| 4.9 | `ping 10.10.10.1` | 不通（ACL 3001 隔离内网） |
| 4.10 | `ping 203.0.113.1` | 通 |

## 阶段五 · 安全与边界

| # | 设备 | 操作 | 期望 |
|---|---|---|---|
| 5.1 | EDGE | `display nat session all` | 办公区终端的出网会话，源地址已被翻译为 `203.0.113.2` |
| 5.2 | 外部主机 | 访问 `203.0.113.10:443` | 通（NAT server 映射到 10.40.40.10） |
| 5.3 | 外部主机 | 访问 `203.0.113.10:22` | 不通（没有映射） |
| 5.4 | FW1 | `display firewall session table` | 能看到内网出访会话 |
| 5.5 | 非管理网段主机 | SSH 到 `10.99.0.11` | 被拒（ACL 3002） |
| 5.6 | 管理网段主机 | SSH 到 `10.99.0.11` | 能登录 |

## 阶段六 · 无线

| # | 设备 | 操作 | 期望 |
|---|---|---|---|
| 6.1 | AC1 | `display ap all` | 所有 AP `State: nor`（正常） |
| 6.2 | AC1 | `display vap ssid campus-staff` | `Status: ON` |
| 6.3 | 无线终端 | 连 `campus-staff` | 拿到 `10.50.100.x`，能出公网，能访问服务器 443 |
| 6.4 | 无线终端 | 连 `campus-guest` | 拿到 `10.50.101.x`，能出公网，不能访问内网 |

## 阶段七 · 故障演练（这部分是简历里「排障手册」的来源）

每项都做了再记录，不要只写「已验证」。

| # | 注入的故障 | 现象 | 定位手段 | 恢复 |
|---|---|---|---|---|
| 7.1 | ACC1 上行 trunk 去掉 VLAN 10 | 终端有 IP 但 ping 不通网关 | `display port vlan active` 对比缺项 | 补回 allow-pass |
| 7.2 | 两台 AGG 把 VLAN 20 的 VRRP 优先级都改成 120 | 网关时通时断 | `display vrrp` 两台都是 Master | 改回 120/100 |
| 7.3 | CORE1 把 LoopBack0 地址改成 CORE2 的 | OSPF 邻居在 Full 与 Init 之间跳 | `display ospf peer` 看 Router ID 冲突 | 改回唯一地址 |
| 7.4 | AGG3 的 OSPF 去掉 `area 0` 宣告 | 宿舍区能到教学区，但到不了服务器区 | `display ospf lsdb` 缺 Sum-Net | 补回骨干宣告 |
| 7.5 | ACL 3001 把 permit 写在 deny 前面 | 访客能访问内网 | `display acl 3001` 规则号顺序 | 调整顺序 |
| 7.6 | EDGE 的 NAT ACL 漏掉 10.30.30.0 | 宿舍区上不了网，其他区正常 | `display nat outbound` 计数不涨 | 补 ACL 条目 |
| 7.7 | 接入层私接交换机成环 | 该交换机 CPU 飙高，全网广播风暴 | `stp bpdu-protection` 触发 err-disable，`display interface` 看 shutdown | 拔掉私接设备，`shutdown`/`undo shutdown` 恢复 |
