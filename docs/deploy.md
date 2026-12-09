# 在 eNSP 里跑起来

## 1. 装 eNSP 与设备包

- 华为 eNSP（1.3.00.100 或更新）
- 依赖 **WinPcap / Npcap**、**VirtualBox**（AR 系列路由器必须）
- 设备包要包含：`S5735`、`AR6121E`、`USG6000V`、`AC6605`

USG6000V 首次启动需要导入镜像（`USG6000V.zip`），否则设备起不来。

## 2. 生成配置

```bash
python -m src.cli verify      # 先确认没有逻辑错误
python -m src.cli generate    # 生成 configs/*.cfg
```

`generate` 默认在检查不通过时拒绝写文件，确认要生成可以加 `--force`。

## 3. 在 eNSP 里搭拓扑

按 `docs/topology.md` 的连线表拖设备、连线。**设备名必须和 `topology.json` 里的 `name` 一致**，
因为配置文件里的 `sysname` 和后续脚本都按名字对应。

设备型号对应：

| 角色 | 型号 | 数量 |
|---|---|---|
| CORE | S5735-S24T4X | 2 |
| AGG | S5735-S24T4X | 4 |
| ACC | S5735-L24T4S | 12 |
| EDGE | AR6121E | 1 |
| FW | USG6000V | 1 |
| AC | AC6605 | 1 |

## 4. 加载配置

单台设备手工加载：

```text
<Huawei> system-view
[Huawei] sysname ACC1
[ACC1] return
<ACC1> save
```

然后把 `configs/ACC1.cfg` 的内容整段粘进命令行。
如果内容被截断（eNSP 的粘贴缓冲有限），分成两三次粘，
每次粘完 `return` 再继续。

批量加载（推荐）：

1. 把 `configs/*.cfg` 通过「文件传输」放进设备 flash
2. 在设备上执行：

```text
startup saved-configuration ACC1.cfg
reboot
```

## 5. 启动顺序

按依赖顺序起，别一次全开：

1. **CORE1、CORE2** → 等 OSPF 起来
2. **AGG1–AGG4** → `display ospf peer brief` 各看到 2 个 Full
3. **ACC1–ACC12** → 二层，起来即可
4. **FW1** → 安全域与策略
5. **EDGE** → NAT 与 BGP
6. **AC1** → 最后，等 AP 上线

USG6000V 启动慢（2–5 分钟），别急着判断它挂了。

## 6. 连通性自检

```text
display ip interface brief        # 所有该 up 的口
display ospf peer brief           # 邻居全 Full
display vrrp brief                # 一主一备
display ip routing-table          # 有默认路由
```

## 7. 常见启动问题

| 现象 | 原因 |
|---|---|
| AR 路由器起不来，报 VirtualBox 错误 | 没装 VirtualBox 或版本不兼容，换 5.2.x |
| USG6000V 一直 `####` | 镜像没导入，或虚拟机内存不足 |
| 粘贴配置只生效了一半 | 缓冲截断，分批粘 |
| `nat outbound` 报错 | AR 需要先 `acl` 定义，且基本 ACL 不能带 destination |
| AP 不上线 | AC 与 AP 之间 VLAN 99 不通，或 `capwap source` 没配 |
