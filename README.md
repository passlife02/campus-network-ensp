# campus-network-ensp

中型园区网络（21 台设备 / 13 个网段 / 5 个业务区）的 **规划文档 + 可生成配置 + 一致性检查器**。

拓扑只在一处声明（`topology/topology.json`），21 份华为 VRP 配置由代码推导出来，
改一个 VLAN 或加一台接入交换机，不用手工去改七八台设备的 trunk 放行列表。

```bash
python -m src.cli verify      # 检查规划本身有没有逻辑错误
python -m src.cli generate    # 生成 configs/ 下 21 份 .cfg
python -m src.cli report      # 输出地址/VLAN/路由规划表
bash scripts/check_configs.sh # 上面两件事 + 单元测试
```

零第三方依赖，Python 3.9+ 直接用。

---

## 为什么不是手写配置

手写 21 台设备的配置，真正难的不是写，是**改**。

改一个 VLAN，要动：接入交换机的 `port default vlan`、它的上行 trunk
`allow-pass` 列表、汇聚的 trunk 列表、汇聚的 `vlan batch`、SVI、VRRP、
DHCP 池、OSPF network、核心的 `vlan batch`、出口的 NAT ACL、防火墙策略——
漏掉任何一处都不会报错，只会「不通」，然后从现象倒推。

这个项目把手写过程里最容易漏的东西变成了**检查项**：

| 生成的错 | 在设备上的表现 | 检查器怎么抓 |
|---|---|---|
| 上行 trunk 少放行一个 VLAN | 终端有 IP，ping 不通网关 | 比对接入口的 VLAN 与上行 trunk 的放行列表 |
| 两台汇聚 VRRP 优先级相同 | 网关时通时断（双主） | 同一 VLAN 的两个成员优先级必须不同 |
| 不同区域 VRID 撞号 | 一个 VLAN 的 VRRP 被另一个覆盖 | 同一对设备上 VRID 不能重复出现 |
| 接入交换机只有一条上行 | 汇聚重启时整段断网 | 每台接入至少两条 trunk |
| 非骨干区域没有 ABR | 该区路由进不了骨干 | 每个 OSPF 区域必须有设备同时接 Area 0 |
| 空 ACL | 华为对空 ACL 默认 permit，等于没配 | ACL 规则不能为空 |
| 同一接口挂两个 `traffic-filter` | 后一条覆盖前一条 | 渲染结果里同名块不能出现两次 |

`src/verify.py` 里一共 12 组检查，`tests/test_verify.py` 用故障注入证明
每一组都真的会报错（而不是一个永远返回 0 错误的摆设）。

**其中 5 个是真在开发中抓到的 bug**，写进了 `docs/troubleshooting.md`：
AGG3/AGG4 同时服务教学区和宿舍区导致端口分配撞号、VRID 按「区域序号 × 10」
算导致 VLAN 21 与 VLAN 30 撞成同一个 VRID、ACL 3001 的 permit 写在 deny 前面
把隔离架空了、NAT 接口块被输出两遍、DHCP 中继块与 SVI 块重复。

---

## 拓扑

```
                        ISP 203.0.113.1
                              │
                        EDGE (AR6121E)        NAT · 默认路由 · BGP AS65001
                              │ 10.0.203.0/30
                        FW1 (USG6000V)        trust/untrust · 安全策略
                       ╱              ╲
          10.0.200.0/30              10.0.201.0/30
            CORE1 ─────── Eth-Trunk1 ─────── CORE2      10.0.1.0/30
              │ ╲                          ╱ │
              │   ╲    AGG1  AGG2  AGG3  AGG4  ╱   │     每区两台汇聚，双上行
              │     ╲    │     │     │     │   ╱     │
              │      ACC1─3  ACC4─12（教学 3 + 宿舍 6）│
              └──────────── AC1 (AC6605) ────────────┘
```

| 区域 | VLAN | 汇聚 | 接入 | OSPF Area |
|---|---|---|---|---|
| 办公区 | 10 / 11 / 12 | AGG1、AGG2 | ACC1–3 | 0.0.0.1 |
| 教学区 | 20 / 21 / 22 | AGG3、AGG4 | ACC4–6 | 0.0.0.2 |
| 宿舍区 | 30 / 31 | AGG3、AGG4 | ACC7–12 | 0.0.0.3 |
| 服务器区 | 40 / 41 | CORE1、CORE2 | — | 0.0.0.4 |
| 无线区 | 100 / 101 | CORE1、CORE2 | — | 0.0.0.5 |
| 管理 | 99 | 全园区二层域 | — | 不进 OSPF |

全园区 `10.0.0.0/8`，互联用 `/30`，LoopBack 用 `10.255.0.x/32`，
公网段 `203.0.113.0/24`（RFC 5737 文档专用段）。

---

## 结构

```
topology/topology.json   唯一的事实来源：设备、VLAN、区域、互联、ACL 策略、WLAN
src/model.py             加载与校验（VLAN 归属唯一、设备存在、VLAN 号合法）
src/plan.py              推导：接口→SVI→端口→OSPF→管理→DHCP→边界→ACL→STP→WLAN
src/render.py            渲染成华为 VRP 语法
src/verify.py            12 组一致性检查 + 渲染结果自检
src/cli.py               generate / verify / report
configs/                 21 份 .cfg（由代码生成，不要手改）
tests/                   40 个单元测试，含故障注入
docs/                    拓扑、地址、路由、安全、无线、验收、排障、部署
scripts/check_configs.sh 一把梭：检查 + 单测 + 重复块扫描
```

### 数据流

```
topology.json ──model.load──> Topology
                                  │
                              plan.build
                                  │
                            {设备名: DevicePlan}
                             ╱        ╲
                      verify.run     render.render_device
                             │            │
                        错误清单      configs/XX.cfg
```

`DevicePlan` 是中间表示：接口、SVI、VRRP、OSPF 区域、DHCP 池、
ACL 与挂载点、静态路由、BGP、防火墙域。检查器查它，渲染器读它，
两者不互相依赖。

---

## 几个设计决定

**为什么用 JSON 不用 YAML。** 不想为了个格式引依赖。JSON 写中文也没问题，
但**不能写注释**——所以每个字段的含义都写在 `docs/` 里，而不是散在配置文件里。

**为什么 LoopBack 做 OSPF Router ID。** 用互联地址做 Router ID，
某条链路一断 Router ID 就变，邻居要重建。LoopBack 永远 up。

**为什么 VRID 直接等于 VLAN ID。** 最初按「区域序号 × 10 + 序号」算，
AGG3/AGG4 同时承载教学区（VLAN 20–22）和宿舍区（VLAN 30/31）时，
VLAN 21 和 VLAN 30 都算出了 VRID 40，互相覆盖。
直接用 VLAN ID 不会撞，也不需要记任何映射表。

**为什么上传口数不固定。** 每台汇聚可能服务一个区也可能服务两个区，
端口号必须跨区域连续分配。这行原来写成 `1 + area.access.index(acc)`，
每个区各自从 1 起算，第二个区一接上就撞。

**为什么 ACL 挂在 VTY 而不是接口。** 管理 VLAN 99 是全园区一个二层域，
在 SVI 上挂 `traffic-filter` 会把穿越管理网段的流量一起拦掉。
「只允许运维网段登录」这件事属于 VTY 层，不属于转发层。

---

## 文档

| 文件 | 内容 |
|---|---|
| [docs/topology.md](docs/topology.md) | 设备清单、逐条连线、接入上行表 |
| [docs/addressing.md](docs/addressing.md) | VLAN / 网段 / 网关 / 设备管理地址（`report` 生成） |
| [docs/routing.md](docs/routing.md) | OSPF 区域划分、默认路由、BGP、验证命令 |
| [docs/routing-deep-dive.md](docs/routing-deep-dive.md) | 路由设计深度说明：ABR 落点、LSA 边界、cost 权衡、三条路径逐跳推演、故障收敛、替代方案 |
| [docs/security.md](docs/security.md) | 三层安全、ACL 设计规则、防火墙域、NAT |
| [docs/wireless.md](docs/wireless.md) | CAPWAP 组网、SSID 与 profile、信道规划 |
| [docs/acceptance.md](docs/acceptance.md) | 7 个阶段的验收清单 + 7 项故障演练 |
| [docs/troubleshooting.md](docs/troubleshooting.md) | 按「二层 → 路由 → 策略」顺序的排障手册 |
| [docs/deploy.md](docs/deploy.md) | eNSP 安装、设备型号、加载配置、启动顺序 |

---

## 限制

- **没有在真机上跑过。** 配置是按华为 VRP 语法生成的，逻辑经过 40 个单测
  与 12 组一致性检查，但没有在真实 S5735 / USG6000V 上验证。
  在 eNSP 里按 `docs/acceptance.md` 逐项验证是下一步。
- **防火墙策略是简化的。** 服务器区在核心上属于 trust 侧，
  没有独立物理出口划 dmz 域，所以 `untrust-to-dmz` 实际写成了 untrust→trust。
- **无线是 PSK 不是 802.1X。** eNSP 里搭 RADIUS 要额外设备，对讲清楚设计没有增益。
- **没有做 IPv6、没有做 QoS、没有做 NetStream。**

## License

MIT
