<div align="center">

# campus-network-ensp

**中型园区网络的规划文档、配置生成器与一致性检查器**

拓扑只在 `topology/topology.json` 里声明一次，21 份华为 VRP 配置由代码推导；
12 组检查在设备「配了但不通」之前，先把设计错误抓出来。

[![License](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Tests](https://img.shields.io/badge/tests-47%20passing-2ea44f?style=flat-square)](tests/)
[![Dependencies](https://img.shields.io/badge/dependencies-0-2ea44f?style=flat-square)](#环境要求)
[![Status](https://img.shields.io/badge/status-v1.0.0-0969da?style=flat-square)](CHANGELOG.md)

[简体中文](README.md) · [English](README.en.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md)

</div>

---

## 📖 项目是什么？

这是一套面向 **中型园区网（21 台设备 / 13 个 VLAN / 5 个业务区）** 的开源工程实践，
把「写 21 份手工配置」变成「声明一次拓扑，其余全部推导并检查」：

| 组成部分 | 作用 |
|---|---|
| **规划文档**（`docs/`，9 篇 1287 行） | 拓扑、地址、路由、安全、无线、验收、排障、部署，全部与代码同源 |
| **配置生成器**（`src/plan.py` + `src/render.py`） | 从拓扑推导接口 / SVI / VRRP / OSPF / DHCP / ACL / NAT / BGP / STP / WLAN，渲染成华为 VRP 语法，产出 `configs/` 下 21 份 `.cfg` |
| **一致性检查器**（`src/verify.py`） | 12 组规则校验「规划本身有没有逻辑错误」，并对渲染结果做重复块自检 |
| **回归测试**（`tests/`，47 个用例） | 用故障注入证明每一组检查真的会报错，而不是永远返回 0 错误的摆设 |

**适合谁**：正在准备 HCIE/HCIP 实验、在 eNSP 里搭园区网、或想理解「网络配置即代码」的工程师与学生。
**不适合谁**：需要厂商级编排平台（Nornir / Ansible / NSO）做批量下发的生产环境——这里生成的是配置文本，不负责下发。

## 📸 截图

| 一致性检查 + 单元测试 | 一行命令生成 21 份配置 |
|---|---|
| ![一致性检查](screenshots/01-verify.png) | ![生成配置](screenshots/02-generate.png) |

![由拓扑推导出的 VRRP / SVI](screenshots/03-config.png)

> 截图内容为仓库内真实命令输出。

## 💡 为什么开发这个项目？

手写 21 台设备的配置，真正难的不是写，是**改**。

改一个 VLAN，要动：接入交换机的 `port default vlan`、它的上行 trunk `allow-pass` 列表、
汇聚的 trunk 列表、汇聚的 `vlan batch`、SVI、VRRP、DHCP 池、OSPF network、
核心的 `vlan batch`、出口的 NAT ACL、防火墙策略——漏掉任何一处都不会报错，
只会在验收时表现为「不通」，然后从现象倒推。

这类错误的共同点是：**语法正确、逻辑错误、没有提示**。

现有工具的分工也留下了一个缺口：配置模板工具解决「批量生成」，但不会告诉你
「AGG3 的 9 个下联口有两个分配给了同一台接入」；仿真器能跑通，
但拓扑改错之后它只会给你一个 ping 不通的结果。

所以这个项目做了两件事：

1. 把「人容易漏的东西」变成机器可执行的推导（单一事实来源 + 生成器）；
2. 把「配错的症状」变成机器可判断的规则（12 组一致性检查 + 故障注入测试）。

## 🎯 项目目标

1. **单一事实来源**：设备、VLAN、区域、互联、策略只在 `topology/topology.json` 定义一次。
2. **设计错误左移**：能在生成配置之前发现的问题，绝不留给 ping。
3. **零依赖、可审计**：纯标准库，任何一台装了 Python 3.9+ 的机器都能复现同样的 21 份配置。
4. **文档与配置同源**：地址表由 `report` 生成，配置由 `generate` 生成，文档里的数字来自代码。

## ✨ 核心功能

- **拓扑驱动生成**：`python -m src.cli generate` 产出 21 份 `.cfg` + `INDEX.md`，改拓扑后重跑即可。
- **12 组一致性检查**：覆盖 VLAN 归属、trunk 放行、接入双上行、VRRP 双主、OSPF 区域边界、地址重叠、
  DHCP、ACL、BGP、出口 NAT、渲染重复块。
- **7 类高频错误 → 检查项映射**：

  | 生成的错 | 在设备上的表现 | 检查器怎么抓 |
  |---|---|---|
  | 上行 trunk 少放行一个 VLAN | 终端有 IP，ping 不通网关 | 比对接入口的 VLAN 与上行 trunk 的放行列表 |
  | 两台汇聚 VRRP 优先级相同 | 网关时通时断（双主） | 同一 VLAN 的两个成员优先级必须不同 |
  | 不同区域 VRID 撞号 | 一个 VLAN 的 VRRP 被另一个覆盖 | 同一对设备上 VRID 不能重复出现 |
  | 接入交换机只有一条上行 | 汇聚重启时整段断网 | 每台接入至少两条 trunk |
  | 非骨干区域没有 ABR | 该区路由进不了骨干 | 每个 OSPF 区域必须有设备同时接 Area 0 |
  | 空 ACL | 华为对空 ACL 默认 permit，等于没配 | ACL 规则不能为空 |
  | 同一接口挂两个 `traffic-filter` | 后一条覆盖前一条 | 渲染结果里同名块不能出现两次 |

- **故障注入测试**：`tests/test_verify.py` 的 13 个用例逐一篡改拓扑，证明每一条规则都会报错。
- **规划表**：`python -m src.cli report` 输出 VLAN / 网段 / 网关 / 设备管理地址表。
- **一键检查**：`bash scripts/check_configs.sh` 串起一致性检查、47 个单测和配置块去重扫描。

### 开发中真实抓到的 5 个 bug

这 5 个问题不是设计出来的示例，是开发过程中真实出现、被测试或检查器抓到的：

1. AGG3/AGG4 同时服务教学区和宿舍区，端口分配各自从 1 起算导致撞号；
2. VRID 按「区域序号 × 10」计算，导致 VLAN 21 与 VLAN 30 撞成同一个 VRID；
3. ACL 3001 的 `permit` 写在 `deny` 前面，隔离规则被架空；
4. NAT 接口块被输出两遍；
5. DHCP 中继块与 SVI 块重复。

定位过程与根因写进了 [`docs/troubleshooting.md`](docs/troubleshooting.md)。

## 🧭 网络拓扑

```mermaid
flowchart TB
    ISP["ISP 203.0.113.1"] --> EDGE["EDGE · AR6121E"]
    EDGE --> FW1["FW1 · USG6000V"]
    FW1 --> CORE1["CORE1 · S5735-S24T4X"]
    FW1 --> CORE2["CORE2 · S5735-S24T4X"]
    CORE1 --- CORE2
    CORE1 --> AC1["AC1 · AC6605"]
    CORE2 --> AC1
    CORE1 --> AGG1["AGG1"]
    CORE1 --> AGG2["AGG2"]
    CORE1 --> AGG3["AGG3"]
    CORE1 --> AGG4["AGG4"]
    CORE2 --> AGG1
    CORE2 --> AGG2
    CORE2 --> AGG3
    CORE2 --> AGG4
    AGG1 & AGG2 --> OFF["办公区 · ACC1–3<br/>VLAN 10/11/12 · Area 1"]
    AGG3 & AGG4 --> TE["教学区 · ACC4–6<br/>VLAN 20/21/22 · Area 2"]
    AGG3 & AGG4 --> DORM["宿舍区 · ACC7–12<br/>VLAN 30/31 · Area 3"]
    CORE1 & CORE2 --> SRV["服务器区 · VLAN 40/41<br/>Area 4"]
    CORE1 & CORE2 --> WLAN["无线区 · VLAN 100/101<br/>Area 5"]
```

| 区域 | VLAN | 汇聚 | 接入 | OSPF Area |
|---|---|---|---|---|
| 办公区 | 10 / 11 / 12 | AGG1、AGG2 | ACC1–3 | 0.0.0.1 |
| 教学区 | 20 / 21 / 22 | AGG3、AGG4 | ACC4–6 | 0.0.0.2 |
| 宿舍区 | 30 / 31 | AGG3、AGG4 | ACC7–12 | 0.0.0.3 |
| 服务器区 | 40 / 41 | CORE1、CORE2 | — | 0.0.0.4 |
| 无线区 | 100 / 101 | CORE1、CORE2 | —（AC1） | 0.0.0.5 |
| 管理 | 99 | 全园区二层域 | — | 不进 OSPF |

全园区 `10.0.0.0/8`，互联用 `/30`，LoopBack 用 `10.255.0.x/32`，
公网段 `203.0.113.0/24`（RFC 5737 文档专用段）。

设备清单、逐条连线、接入上行表见 [`docs/topology.md`](docs/topology.md)，
地址表见 [`docs/addressing.md`](docs/addressing.md)。

## 🏗️ 项目结构

```text
campus-network-ensp/
├── topology/topology.json   唯一的事实来源：设备、VLAN、区域、互联、ACL、WLAN
├── src/
│   ├── model.py             加载与结构校验（VLAN 归属唯一、设备存在、VLAN 号合法）
│   ├── plan.py              推导：接口 → SVI → 端口 → OSPF → 管理 → DHCP → 边界 → ACL → STP → WLAN
│   ├── render.py            渲染成华为 VRP 语法
│   ├── verify.py            12 组一致性检查 + 渲染结果自检
│   └── cli.py               generate / verify / report
├── configs/                 21 份 .cfg + INDEX.md（由代码生成，不要手改）
├── tests/                   47 个单元测试（含故障注入）
├── docs/                    拓扑、地址、路由、安全、无线、验收、排障、部署
├── screenshots/             README 截图
└── scripts/check_configs.sh 一把梭：一致性检查 + 单测 + 重复块扫描
```

### 数据流

```mermaid
flowchart LR
    T["topology/topology.json"] --> M["model.load<br/>结构校验"]
    M --> P["plan.build<br/>DevicePlan"]
    P --> V["verify.run<br/>12 组检查"]
    P --> R["render.render_device"]
    V --> E["错误 / 警告清单"]
    R --> C["configs/*.cfg"]
```

`DevicePlan` 是中间表示：接口、SVI、VRRP、OSPF 区域、DHCP 池、ACL 与挂载点、
静态路由、BGP、防火墙域。检查器查它，渲染器读它，两者不互相依赖。

## ⚙️ 环境要求

| 项 | 要求 |
|---|---|
| Python | 3.9 及以上（本地在 3.15 上跑通全部 47 个测试；[`docs/ci.yml`](docs/ci.yml) 提供 3.9–3.13 矩阵模板） |
| 第三方依赖 | **无**，不需要 `pip install` |
| 操作系统 | Windows / Linux / macOS 均可；Windows 下 `scripts/check_configs.sh` 需要 Git Bash 或 WSL |
| 可选 | 华为 eNSP（加载 VRP 配置做验证，见 [`docs/deploy.md`](docs/deploy.md)） |
| 可选 | Graphviz 等工具**不**需要 |

## 📥 下载项目

```bash
git clone https://github.com/passlife02/campus-network-ensp.git
cd campus-network-ensp
```

也可以直接下载 ZIP 解压。

## 📦 安装依赖

没有依赖需要安装。验证环境：

```bash
python --version    # 3.9+
python -m src.cli verify
```

## 🚀 启动项目

```bash
python -m src.cli verify      # 一致性检查：0 个错误，0 个警告，21 台设备
python -m src.cli generate    # 生成 configs/ 下 21 份 .cfg（加 --force 可在有错误时强制生成）
python -m src.cli report      # 打印地址 / VLAN / 路由规划表
bash scripts/check_configs.sh # 上面两件事 + 47 个单测 + 配置块去重
```

`generate` 会先跑一遍 `verify`，存在错误时拒绝写出配置（除非显式 `--force`）——
这样「检查器」不是可选项，而是生成流程的一部分。

示例输出：

```text
$ python -m src.cli verify

检查完成：0 个错误，0 个警告，21 台设备

$ python -m unittest discover -s tests -q
Ran 47 tests in 0.170s
OK
```

## 🔧 配置说明

### 1. 拓扑文件（唯一需要编辑的文件）

`topology/topology.json` 顶层字段：

| 字段 | 内容 |
|---|---|
| `meta` | 项目标题、作者、域名、时区 |
| `addressing` | LoopBack / 互联 / 管理网段 / 公网地址段 |
| `areas` | 业务区：名称、OSPF Area、汇聚、接入、VLAN、VRRP 基准 |
| `vlans` | VLAN 号、名称、用途、所属区域、网关、DHCP 方式 |
| `devices` | 设备名、角色、型号、LoopBack 序号、管理地址序号 |
| `access_ports` | 接入端口分配规则（用户口 / AP 口 / 上行口） |
| `ospf` / `bgp` / `nat` | 路由进程、AS 号、出口与 NAT 策略 |
| `dhcp` | 地址池与中继规则 |
| `acl_policies` | ACL 编号、规则、挂载点 |
| `wlan` | SSID、AP 组、安全模板 |
| `stp` / `link_aggregation` | RSTP 优先级、Eth-Trunk 成员规则 |

修改流程：

```bash
# 1. 改拓扑
vim topology/topology.json
# 2. 先检查设计
python -m src.cli verify
# 3. 再生成配置
python -m src.cli generate
# 4. 看 diff 是否符合预期
git diff --stat configs/
```

### 2. 命令行参数

| 命令 | 参数 | 说明 |
|---|---|---|
| `generate` | `--force` | 存在错误时仍然生成 |
| `verify` | — | 只检查，不写文件 |
| `report` | — | 输出 Markdown 规划表 |

### 3. 环境变量 / 第三方服务

本项目**不读取环境变量、不连接任何第三方服务**，所有输入都在 `topology/topology.json` 中，
所有输出都在 `configs/` 与标准输出中。

### 4. 几个设计取舍

**为什么用 JSON 不用 YAML。** 不想为了个格式引依赖。JSON 写中文也没问题，
但**不能写注释**——所以每个字段的含义都写在 `docs/` 里，而不是散在配置文件里。

**为什么 LoopBack 做 OSPF Router ID。** 用互联地址做 Router ID，某条链路一断 Router ID 就变，
邻居要重建。LoopBack 永远 up。

**为什么 VRID 直接等于 VLAN ID。** 最初按「区域序号 × 10 + 序号」算，AGG3/AGG4 同时承载
教学区（VLAN 20–22）和宿舍区（VLAN 30/31）时，VLAN 21 和 VLAN 30 都算出了 VRID 40，互相覆盖。
直接用 VLAN ID 不会撞，也不需要记任何映射表。

**为什么上传口数不固定。** 每台汇聚可能服务一个区也可能服务两个区，端口号必须跨区域连续分配。
这行原来写成 `1 + area.access.index(acc)`，每个区各自从 1 起算，第二个区一接上就撞。

**为什么 ACL 挂在 VTY 而不是接口。** 管理 VLAN 99 是全园区一个二层域，在 SVI 上挂
`traffic-filter` 会把穿越管理网段的流量一起拦掉。「只允许运维网段登录」属于 VTY 层，不属于转发层。

## 🧪 测试

```bash
python -m unittest discover -s tests -t . -q
# Ran 47 tests in 0.170s
# OK
```

| 文件 | 覆盖内容 | 用例数 |
|---|---|---|
| `test_model.py` | 拓扑加载与引用完整性（重复 VLAN / 设备、区域引用缺失） | 8 |
| `test_plan.py` | 端口分配、SVI、VRRP、OSPF、DHCP、ACL 推导 | 11 |
| `test_render.py` | 渲染语法与结构：无重复块、命名、VLAN 批处理、trunk 放行、OSPF cost | 13 |
| `test_verify.py` | 12 组规则的故障注入（每组至少一个反例） | 13 |
| `test_golden.py` | 21 份配置与金标准快照逐字节比对 | 2 |

仓库附了一份 GitHub Actions 工作流模板 [`docs/ci.yml`](docs/ci.yml)：复制到 `.github/workflows/ci.yml` 即可在
Python 3.9–3.13 矩阵上运行「一致性检查 + 单测 + 配置可复现校验」。

## 📚 文档

| 文件 | 内容 |
|---|---|
| [docs/topology.md](docs/topology.md) | 设备清单、逐条连线、接入上行表 |
| [docs/addressing.md](docs/addressing.md) | VLAN / 网段 / 网关 / 设备管理地址（`report` 生成） |
| [docs/routing.md](docs/routing.md) | OSPF 区域划分、默认路由、BGP、验证命令 |
| [docs/routing-deep-dive.md](docs/routing-deep-dive.md) | ABR 落点、LSA 边界、cost 权衡、三条路径逐跳推演、故障收敛、替代方案 |
| [docs/security.md](docs/security.md) | 三层安全、ACL 设计规则、防火墙域、NAT |
| [docs/wireless.md](docs/wireless.md) | CAPWAP 组网、SSID 与 profile、信道规划 |
| [docs/acceptance.md](docs/acceptance.md) | 7 个阶段的验收清单 + 7 项故障演练 |
| [docs/troubleshooting.md](docs/troubleshooting.md) | 按「二层 → 路由 → 策略」顺序的排障手册 |
| [docs/deploy.md](docs/deploy.md) | eNSP 安装、设备型号、加载配置、启动顺序 |

## 🗺️ 路线图

**已完成（v1.0.0）**

- [x] 拓扑单一事实来源 + 结构校验
- [x] 21 台设备配置生成（VRP）
- [x] 12 组一致性检查 + 渲染自检
- [x] 47 个单元测试（含故障注入与金标准快照）
- [x] 9 篇设计文档与规划表生成
- [x] GitHub Actions 工作流模板（[`docs/ci.yml`](docs/ci.yml)）

**正在开发**

- [ ] 在 eNSP 中按 `docs/acceptance.md` 完成 7 个阶段的实测验证，并把结果补进文档
- [ ] 拓扑变更影响分析（改一个 VLAN 时列出所有受影响设备与配置块）

**计划实现**

- [ ] 可选 YAML 输入（保留 JSON 为零依赖默认）
- [ ] 配置下发适配层（Nornir / Netmiko，作为可选插件，不进入核心路径）
- [ ] IPv6 地址规划与双栈
- [ ] QoS 与组播设计

## ⚠️ 已知限制

- **没有在真机上跑过。** 配置按华为 VRP 语法生成，逻辑经过 47 个单测与 12 组检查，
  但没有在真实 S5735 / USG6000V 上验证；eNSP 逐项验证是下一步。
- **防火墙策略是简化的。** 服务器区在核心上属于 trust 侧，没有独立物理出口划 dmz 域，
  所以 `untrust-to-dmz` 实际写成了 untrust→trust。
- **无线是 PSK 不是 802.1X。** eNSP 里搭 RADIUS 要额外设备，对讲清楚设计没有增益。
- **没有做 IPv6、QoS、NetStream。**

## 🤝 贡献

欢迎 Issue 与 PR：报告 bug 请附上拓扑片段与 `verify` 输出；提交代码前请跑
`bash scripts/check_configs.sh` 并阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 🔒 安全

本仓库只包含公开的规划示例（RFC 1918 / RFC 5737 地址），不包含任何真实凭据。
安全问题请按 [SECURITY.md](SECURITY.md) 的方式私下报告。

## 📄 许可证

[MIT](LICENSE) © 2026 叶放

## ⭐ 支持项目

如果这个项目帮你省下了改 21 份配置的时间：

- 点一个 **Star**，让更多在 eNSP 里搭园区网的人看到它；
- 把「配了但不通」的案例提成 Issue，让它变成第 13 组检查；
- 设计取舍与新检查项，欢迎来 [Discussions](https://github.com/passlife02/campus-network-ensp/discussions) 讨论；
- 分享给正在准备 HCIE 实验的同学。
