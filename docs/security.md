# 安全与访问控制

## 三个层次

| 层 | 位置 | 作用 |
|---|---|---|
| 二层 | 接入交换机接入口 | `stp edged-port enable` + `bpdu-protection`，接终端的口不下发 BPDU，收到 BPDU 直接 err-disable，防止私接交换机成环 |
| 三层 | 核心 SVI 入方向 | `traffic-filter` 做分区互访控制，服务器区只开指定端口 |
| 边界 | FW1 + EDGE | 安全域划分 + NAT，公网只能看到出口地址 |

## ACL 设计的一条硬规则

**同一个接口、同一个方向只能挂一个 traffic-filter。**

华为设备上对同一接口同方向再下发一次 `traffic-filter`，后一条会**覆盖**前一条，
不会叠加。这个错在设备上完全不报错，表现是「配了两条策略但只有一条生效」。

所以 `topology/topology.json` 里每个 `acl_policies` 条目都带一个 `apply` 字段，
指明挂在哪、往哪个方向挂；`src/verify.py::check_rendered` 会保证
一个分节块在配置里只出现一次。

## 三条策略

### 3000 · 服务器区入口保护

挂在 `CORE1/CORE2` 的 `Vlanif40` **入方向**。

方向为什么是 inbound：从办公区发往 `10.40.40.x` 的报文，是在核心上被路由**进**
Vlanif40 的，所以入方向就能拦。

```text
acl number 3000
 rule 5  permit tcp source 10.10.10.0 0.0.0.255 destination 10.40.40.0 0.0.0.255 destination-port eq 443
 ...
 rule 65 deny source 10.10.10.0 0.0.0.255 destination 10.40.40.0 0.0.0.255
 rule 75 deny source 10.30.30.0 0.0.0.255 destination 10.40.40.0 0.0.0.255
 ...
```

- 办公区只能访问服务器区的 443（门户）和 3306（数据库）
- 宿舍区、访客无线访问服务器区全拒绝
- 其余（教学区、无线员工）没有显式规则，命中末尾隐含 permit

**顺序不能反**：permit 必须在 deny 之前，否则 deny 会先把包丢掉。
规则号以 5 递增，留出插队的空间。

### 3001 · 访客无线隔离

挂在 `Vlanif101` 入方向。

```text
acl number 3001
 rule 5  deny   source 10.50.101.0 0.0.0.255 destination 10.0.0.0 0.255.255.255
 rule 10 permit source 10.50.101.0 0.0.0.255 destination any
```

这里踩过一个坑：最初的写法是 **permit any 在前、deny internal 在后**，
结果 permit 先把所有包放行了，deny 永远不会命中，
等于访客能访问全部内网。检查器的 `check_acl` 只看规则非空，抓不到这个，
只能靠人工审——所以这条规则的顺序在 `topology.json` 里是写死的，
并且 `tests/test_plan.py` 里有断言防止有人改回去。

### 3002 · 管理面登录限制

不挂在接口，挂在 `user-interface vty`：

```text
user-interface vty 0 4
 authentication-mode aaa
 protocol inbound ssh
 acl 3002 inbound
```

只允许 `10.99.0.0/24` 的运维网段 SSH 登录设备，其余来源在接入 VTY 前被拒。
放在 VTY 而不是 `traffic-filter` 的原因：管理 VLAN 是全园区一个二层域，
在 SVI 上挂 traffic-filter 会把所有穿越管理网段的流量也拦掉。

## 防火墙

FW1 划分两个安全域：

```text
firewall zone trust
 add interface XGigabitEthernet0/0/1     # 到 CORE1
 add interface XGigabitEthernet0/0/2     # 到 CORE2
firewall zone untrust
 add interface XGigabitEthernet0/0/3     # 到 EDGE
```

策略：

| 规则 | 源域 | 目的域 | 动作 | 说明 |
|---|---|---|---|---|
| `trust-to-untrust` | trust | untrust | permit | 内网出访 |
| `untrust-to-dmz` | untrust | trust | permit（仅 tcp/443、tcp/80） | 对外门户，其余拒绝 |

> 注意：`untrust-to-dmz` 的源域写的是 `untrust`、目的域写的是 `trust`，
> 因为服务器区在核心上属于 trust 侧。如果要严格隔离，应该给服务器区
> 单独划一个 `dmz` 域并挂 `GigabitEthernet0/0/x` 直连——这是下一步可做的改进，
> 当前拓扑里服务器区没有独立物理出口。

## NAT

出口 `EDGE` 上做双向 NAT：

```text
acl number 2000                      # 基本 ACL，只能匹配源
 rule 5 permit source 10.10.10.0 0.0.0.255
 ...

interface XGigabitEthernet0/0/2       # 出口方向
 nat outbound 2000
 nat server protocol tcp global 203.0.113.10 443 inside 10.40.40.10 443
 nat server protocol tcp global 203.0.113.11 80  inside 10.40.40.11 80
```

基本 ACL（2000-2999）**不能带 destination**，带了是语法错，整行被丢弃。
检查器的规则生成里对基本 ACL 单独走了分支，`tests/test_render.py` 里有断言守着。
