# 无线接入

## 组网

```
AP ──(接入交换机 AP 口, VLAN 99)── ACC ──trunk── AGG ──trunk── CORE ── AC1
                                                                  │
                                                        CAPWAP 管理隧道
```

- **AP 管理**：AP 接在接入交换机的 AP 口上，端口 `port default vlan 99`，
  从核心的 `pool-mgmt` 拿管理地址
- **业务转发**：VLAN 100（员工）/ 101（访客）的网关在核心上，隧道转发模式下
  业务流量由 AC 封装后送到核心的 SVI
- **AC 挂载**：AC1 双上行到 CORE1/CORE2，`capwap source interface loopback0`

用 LoopBack0 做 CAPWAP 源地址，好处是任一上联链路断开，AP 重新建隧道时
源地址不变，不用改 AP 侧的配置。

## SSID

| SSID | 业务 VLAN | 认证 | 说明 |
|---|---|---|---|
| `campus-staff` | 100 | WPA2-PSK (AES) | 员工用，可访问内网 |
| `campus-guest` | 101 | WPA2-PSK (AES) | 访客用，ACL 3001 隔离内网 |

生产环境应该把员工网络换成 802.1X + RADIUS，访客换成 Portal 认证。
这里用 PSK 是因为 eNSP 里搭 RADIUS 需要额外一台 Server 设备，
对「讲清楚设计」没有增益。`docs/security.md` 里记录了升级路径。

## 配置片段（AC1）

```text
security-profile name campus-staff-sec
 security wpa2 psk pass-phrase Campus@2026 aes
 security wpa2 psk authentication open

ssid-profile name campus-staff
 ssid campus-staff

vap-profile name campus-staff
 service-vlan vlan-id 100
 security-profile campus-staff-sec
```

三个 profile 缺一不可：`security-profile` 定义密钥，`ssid-profile` 定义广播名，
`vap-profile` 把两者和业务 VLAN 绑在一起。
只写 `vap-profile` 而漏了 `security-profile`，AP 上能有 SSID 但连不上——
这是一个很典型的「看起来配了但没用」的错误。

## 信道规划

2.4G 只用 1/6/11 三个不重叠信道，5G 用非 DFS 段（36/40/44/48、149/153/157/161）。
相邻 AP 同信道间隔 ≥ 2 个 AP 位。代码里没有生成这部分配置，
因为 eNSP 的 AP 不模拟真实射频，配了也是空转——写在这里作为真实部署时的依据。

## 验证

```text
display ap all                     # AP 是否 R 状态（在线）
display ap-group all
display station all                # 在线终端
display vap ssid campus-staff      # VAP 是否 up
```
