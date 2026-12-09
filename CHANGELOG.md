# 更新日志

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 格式，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-09

首个公开版本。

### 新增

- 拓扑单一事实来源 `topology/topology.json`：21 台设备、13 个 VLAN、5 个业务区、15 条设备间连线。
- 配置生成：`python -m src.cli generate` 一次产出 21 份华为 VRP 配置与 `INDEX.md`。
- 一致性检查：12 组规则（VLAN 归属、trunk 放行、双上行、VRRP、OSPF 边界、地址重叠、
  DHCP、ACL、BGP、出口 NAT、渲染重复块）。
- 47 个单元测试：端口 / SVI / VRRP / OSPF 推导、渲染规则、故障注入、配置金标准比对。
- 9 篇设计文档：拓扑、地址、路由、路由深度推演、安全、无线、验收、排障、部署。
- `scripts/check_configs.sh`：一致性检查 + 单测 + 配置块去重一次跑完。
- GitHub Actions 工作流模板（`docs/ci.yml`）：Python 3.9–3.13 矩阵，并校验仓库内配置可由源码原样复现。
- README 中英双语（`README.md` / `README.en.md`）与真实命令输出截图。

### 变更

- README 按统一模板重写，补齐安装、配置、测试、路线图、安全与已知限制章节。
- 配置生成流程明确为「先检查、有错误则拒绝生成，除非 `--force`」。

### 修复

- 修正 README 中与实际不符的测试数量（两处 40 → 47）。
- 移除失效的旧截图，替换为当前真实命令输出。

### 已知问题

- 尚未在 eNSP / 真实设备上完成 `docs/acceptance.md` 的逐项验收。
