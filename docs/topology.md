# 拓扑与连线

## 设备清单

| 设备 | 角色 | 型号 | LoopBack0 | 管理地址 |
|---|---|---|---|---|
| AC1 | ac | AC6605 | 10.255.0.252 | 10.99.0.3 |
| ACC1 | access | S5735-L24T4S | — | 10.99.0.101 |
| ACC10 | access | S5735-L24T4S | — | 10.99.0.110 |
| ACC11 | access | S5735-L24T4S | — | 10.99.0.111 |
| ACC12 | access | S5735-L24T4S | — | 10.99.0.112 |
| ACC2 | access | S5735-L24T4S | — | 10.99.0.102 |
| ACC3 | access | S5735-L24T4S | — | 10.99.0.103 |
| ACC4 | access | S5735-L24T4S | — | 10.99.0.104 |
| ACC5 | access | S5735-L24T4S | — | 10.99.0.105 |
| ACC6 | access | S5735-L24T4S | — | 10.99.0.106 |
| ACC7 | access | S5735-L24T4S | — | 10.99.0.107 |
| ACC8 | access | S5735-L24T4S | — | 10.99.0.108 |
| ACC9 | access | S5735-L24T4S | — | 10.99.0.109 |
| AGG1 | agg | S5735-S24T4X | 10.255.0.21 | 10.99.0.21 |
| AGG2 | agg | S5735-S24T4X | 10.255.0.22 | 10.99.0.22 |
| AGG3 | agg | S5735-S24T4X | 10.255.0.23 | 10.99.0.23 |
| AGG4 | agg | S5735-S24T4X | 10.255.0.24 | 10.99.0.24 |
| CORE1 | core | S5735-S24T4X | 10.255.0.1 | 10.99.0.11 |
| CORE2 | core | S5735-S24T4X | 10.255.0.2 | 10.99.0.12 |
| EDGE | edge | AR6121E | 10.255.0.254 | 10.99.0.1 |
| FW1 | fw | USG6000V | 10.255.0.253 | 10.99.0.2 |

## 设备间连线

Link 类型为 `route` 的用三层互联（`undo portswitch` + `ip address`），
`trunk` 的用二层 Trunk。「入 OSPF」为「否」的是非 OSPF 边界链路。

| 本端 | 本端接口 | 对端 | 对端接口 | 网段 | 入 OSPF |
|---|---|---|---|---|---|
| CORE1 | — | CORE2 | — | 10.0.1.0/30 | 是 |
| CORE1 | — | AGG1 | — | 10.0.10.0/30 | 是 |
| CORE2 | — | AGG1 | — | 10.0.11.0/30 | 是 |
| CORE1 | — | AGG2 | — | 10.0.20.0/30 | 是 |
| CORE2 | — | AGG2 | — | 10.0.21.0/30 | 是 |
| CORE1 | — | AGG3 | — | 10.0.30.0/30 | 是 |
| CORE2 | — | AGG3 | — | 10.0.31.0/30 | 是 |
| CORE1 | — | AGG4 | — | 10.0.40.0/30 | 是 |
| CORE2 | — | AGG4 | — | 10.0.41.0/30 | 是 |
| CORE1 | — | FW1 | — | 10.0.200.0/30 | 否 |
| CORE2 | — | FW1 | — | 10.0.201.0/30 | 否 |
| FW1 | — | EDGE | — | 10.0.203.0/30 | 否 |
| EDGE | — | ISP | — | 203.0.113.0/30 | 否 |
| CORE1 | — | AC1 | — | 10.0.204.0/30 | 是 |
| CORE2 | — | AC1 | — | 10.0.205.0/30 | 是 |

## 接入交换机上行

每台接入交换机双上行到本区的两台汇聚，用 Trunk 放行本区业务 VLAN + 管理 VLAN 99。

| 接入交换机 | 所属区域 | 上行 1 | 上行 2 | 放行 VLAN |
|---|---|---|---|---|
| ACC1 | 办公区 | GigabitEthernet0/0/23→AGG1 | GigabitEthernet0/0/24→AGG2 | 10, 11, 12 |
| ACC2 | 办公区 | GigabitEthernet0/0/23→AGG1 | GigabitEthernet0/0/24→AGG2 | 10, 11, 12 |
| ACC3 | 办公区 | GigabitEthernet0/0/23→AGG1 | GigabitEthernet0/0/24→AGG2 | 10, 11, 12 |
| ACC4 | 教学区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 20, 21, 22 |
| ACC5 | 教学区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 20, 21, 22 |
| ACC6 | 教学区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 20, 21, 22 |
| ACC7 | 宿舍区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 30, 31 |
| ACC8 | 宿舍区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 30, 31 |
| ACC9 | 宿舍区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 30, 31 |
| ACC10 | 宿舍区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 30, 31 |
| ACC11 | 宿舍区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 30, 31 |
| ACC12 | 宿舍区 | GigabitEthernet0/0/23→AGG3 | GigabitEthernet0/0/24→AGG4 | 30, 31 |

## 需要注意的连线上限

S5735-S24T4X 有 24 个 GE 口 + 4 个 10GE 口。本设计里：

- **AGG3/AGG4 各用了 9 个 GE 口做下联**（同时服务教学区 3 台 + 宿舍区 6 台），
  加上 4 个 10GE 做上联，余量充足
- **CORE1/CORE2 的 4 个 10GE 口全部用满**：Eth-Trunk1（东西向）、
  XGE0/0/11-12（到 FW1 与 AC1）。如果后续要加第二条出口，必须换成
  带更多 10GE 口的型号，或者把 AC1 改挂到汇聚上
