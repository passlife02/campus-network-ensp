# 排障手册

按「先物理与二层 → 再看路由 → 最后看策略」的顺序查，不要一上来就看 ACL。

---

## 一、终端拿不到地址

### 1.1 接入口 VLAN 不对

```text
display port vlan
```

接终端的口应该是 `PVID 10 / Tagged: -`。如果 PVID 是 1，说明
`port default vlan` 没生效或配到了别的口。

### 1.2 上行 Trunk 没放行业务 VLAN

这是最常见的一条。现象很典型：**终端能拿到 IP，但 ping 不通网关**。

```text
display port vlan active
```

看 `T: 10 11 12 99` 这一行，缺哪个补哪个。为什么会这样——接入口是 access 口，
终端发的帧不带 tag，交换机打上 PVID 后要送上 trunk，trunk 的 allow-pass 列表
决定了它能不能过去。没放行就被丢了，而 DHCP 如果是本地池也可能还能应答，
于是出现「有 IP 但不同网段不通」。

### 1.3 DHCP 池没建在同网关上

```text
display ip pool
display dhcp server statistics
```

池里的 `network` 必须和本机某个 `Vlanif` 的网段一致。写在备用汇聚上而没配中继，
请求就没人应答。

### 1.4 中继没指对

```text
display dhcp relay server-group all
display dhcp relay interface Vlanif30
```

---

## 二、能通内网，上不了外网

### 2.1 核心没有默认路由

```text
display ip routing-table | include 0.0.0.0
```

应该有 `0.0.0.0/0` 指向 `10.0.200.2`（FW1 的 trust 侧）。
`src/verify.py::check_edge` 会强制检查这一条。

### 2.2 防火墙策略没放行

FW1 上：

```text
display security-policy rule all
display firewall session table
```

内网出访的会话在 `display firewall session table` 里应该能看到。
看不到说明包在策略或安全域这一步就被丢了。

### 2.3 NAT 没命中

EDGE 上：

```text
display nat outbound
display nat session all
```

`display nat outbound` 里 `acl 2000` 的匹配计数不涨，说明报文没到这个接口，
或者被 ACL 2000 拒了（检查内网网段有没有漏写进 ACL）。

### 2.4 出口没有默认路由

```text
display ip routing-table | include 0.0.0.0
```

EDGE 上应该指向 `203.0.113.1`。

---

## 三、OSPF 邻居起不来

### 3.1 接口没进区域

```text
display ospf interface all
```

列出来的接口才是参与了 OSPF 的。如果互联口不在里面，是 `network` 语句
的网段写错了。**注意通配符掩码是反掩码**：`10.0.10.0 0.0.0.3` 对应 /30，
写成 `0.0.0.255` 会匹配到一个更大的范围，可能把不该宣告的接口也拖进来。

### 3.2 Router ID 冲突

```text
display ospf peer
```

两个邻居如果 Router ID 相同，会一直停在 `Init` 或 `2-Way`。
本项目用 LoopBack0 的地址做 Router ID，`10.255.0.x` 段保证唯一。

### 3.3 区域不匹配

两端 `area` 不同，邻居停在 `ExStart`。这个在 ABR 上最容易踩：
核心侧互联口在 Area 0，汇聚侧如果也配成 Area 1，就永远起不来。

### 3.4 MTU 或认证不一致

eNSP 里少见，真实设备上排查顺序放在最后。

---

## 四、三层可通但业务不通

### 4.1 ACL 拦了

```text
display acl 3000
display traffic-filter applied-record
```

`display acl` 会显示每条规则的匹配计数，**哪个 rule 的计数在涨，就是它挡的**。
这一条比盲猜快得多。

### 4.2 同一接口挂了两个 ACL

```text
display current-configuration interface Vlanif40
```

如果看到两条 `traffic-filter inbound`，后一条已经覆盖了前一条。
本项目通过 `src/verify.py::check_rendered` 在生成阶段就拦住这种配置。

### 4.3 ACL 顺序写反

permit 写在 deny 后面，deny 永远命中不了或反过来。
`display acl` 的匹配计数能看出来是哪一条在生效。

---

## 五、VRRP 双主

### 5.1 两端优先级相同

```text
display vrrp
```

两台都是 `Master` 就是双主。优先级必须一高一低（150 与 120 这种），
本项目是 120 / 100。`src/verify.py::check_vrrp` 强制检查。

### 5.2 VRID 撞号

同一对汇聚上不同 VLAN 用了同一个 VRID，会互相打架。
本项目的 VRID 直接取 VLAN ID，从根上避免撞号——
这个规则是被一次真实的 bug 逼出来的：教学区和宿舍区共用 AGG3/AGG4，
按「区域序号 × 10」算 VRID 时，教学区的 VLAN 21 和宿舍区的 VLAN 30 都算出 40。

### 5.3 VRRP 报文明明通但备机不切

检查 `preempt-mode`。本项目配了 `preempt-mode timer delay 20`，
主设备恢复后等 20 秒再抢回，避免 OSPF 还没收敛完就切主导致黑洞。

---

## 六、无线相关

| 现象 | 先查什么 |
|---|---|
| AP 一直处于 `R` 之外的状态 | `display ap all` 看 State；AP 口 VLAN 是否 99；CAPWAP 源地址是否可达 |
| 有 SSID 连不上 | `security-profile` 是否定义；密码是否一致 |
| 连上了没 IP | 业务 VLAN 的 DHCP 池；隧道转发模式下 AC 到核心的链路 |
| 访客能访问内网 | ACL 3001 规则顺序——permit any 在前会把 deny 架空 |

---

## 七、把问题缩小到一台设备

```text
display interface brief                    # 哪些口 up
display logbuffer                          # 最近的告警
display cpu-usage
display memory-usage
```

本项目里定位「AGG3/AGG4 端口冲突」这类规划错误，靠的就是把生成的配置
按设备 grep 一遍同名接口——具体做法见 `scripts/check_configs.sh`。
