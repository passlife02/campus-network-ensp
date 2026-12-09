"""把 DevicePlan 翻译成华为 VRP 配置。

输出是可直接 `system-view` 后粘贴的 .cfg 文件，或者用
`execute batch` / 上传到设备 flash 后 `startup saved-configuration` 加载。
"""

from __future__ import annotations

import plan as plan_mod

BANNER = "#"


class Cfg:
    """带缩进的分节构建器。空行也显式加，方便 diff。"""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def raw(self, text: str = "") -> None:
        self.lines.append(text)

    def cmd(self, text: str, indent: int = 0) -> None:
        self.lines.append(" " * indent + text)

    def block(self, head: str, body: list[str]) -> None:
        self.lines.append(head)
        for b in body:
            self.lines.append(" " + b)
        self.lines.append("#")

    def attach(self, iface: str, body: list[str]) -> bool:
        """把 body 并进已存在的 interface 块；找到返回 True。"""
        head = f"interface {iface}"
        for i, line in enumerate(self.lines):
            if line == head:
                j = i + 1
                while j < len(self.lines) and self.lines[j] != "#":
                    j += 1
                for k, b in enumerate(body):
                    self.lines.insert(j + k, " " + b)
                return True
        return False

    def text(self) -> str:
        return "\n".join(self.lines).rstrip() + "\n"


def _iface_sort_key(name: str) -> tuple:
    """按接口类型 + 编号排，别让 Vlanif 混在 GigabitEthernet 中间。"""
    order = {"XGigabitEthernet": 0, "GigabitEthernet": 1,
             "Eth-Trunk": 2, "LoopBack": 3, "Vlanif": 4}
    for prefix, idx in order.items():
        if name.startswith(prefix):
            tail = name[len(prefix):]
            parts = [int(p) for p in tail.replace("/", " ").split() if p.isdigit()]
            # Eth-Trunk1 要排在 Eth-Trunk10 前面
            return (idx, parts, "")
    return (9, [], name)


def render_device(p: plan_mod.DevicePlan, topo) -> str:
    c = Cfg()
    c.raw(f"#\n# {p.name}  {p.model}  role={p.role}")
    c.raw(f"# 由 topology/topology.json 生成，不要手改；改拓扑后重跑 "
          f"`python -m src.cli generate`\n#")
    c.cmd(f"sysname {p.name}")
    c.raw(BANNER)

    # --- VLAN ---
    vlans = sorted({s.vlan for s in p.svifs} |
                   {i.vlan for i in p.ifaces if i.mode == "access" and i.vlan} |
                   {v for i in p.ifaces for v in (i.trunk_vlans or [])} |
                   set(p.vlans_extra))
    if vlans:
        c.cmd("vlan batch " + " ".join(str(v) for v in vlans))
        c.raw(BANNER)

    # --- STP ---
    if p.stp:
        c.cmd(f"stp mode {p.stp['mode']}")
        c.cmd(f"stp instance 0 priority {p.stp['priority']}")
        if p.stp["edge_port"]:
            c.cmd("stp edged-port enable")
            c.cmd("stp bpdu-protection")
        c.raw(BANNER)

    # --- Eth-Trunk 成员口 ---
    for tid in sorted(p.trunks):
        members = p.trunks[tid]
        for m in members:
            c.block(f"interface {m}", [f"eth-trunk {tid}"])

    # --- 物理 / 逻辑口 ---
    for iface in sorted(p.ifaces, key=lambda i: _iface_sort_key(i.name)):
        body: list[str] = []
        if iface.desc:
            body.append(f"description {iface.desc}")
        if iface.mode == "route":
            if iface.name.startswith("Eth-Trunk"):
                body.append("undo portswitch")
            if iface.ip:
                body.append(f"ip address {iface.ip}")
            if iface.cost is not None:
                body.append(f"ospf cost {iface.cost}")
        elif iface.mode == "trunk":
            body.append("port link-type trunk")
            body.append("port trunk allow-pass vlan "
                        + " ".join(str(v) for v in sorted(iface.trunk_vlans)))
            body.append("stp edged-port disable")
        elif iface.mode == "access":
            body.append("port link-type access")
            body.append(f"port default vlan {iface.vlan}")
            if iface.stp_edge:
                body.append("stp edged-port enable")
        c.block(f"interface {iface.name}", body)

    # --- SVI ---
    for svi in sorted(p.svifs, key=lambda s: s.vlan):
        body = [f"ip address {svi.ip}"]
        if svi.vrrp:
            v = svi.vrrp
            body.append(f"vrrp vrid {v['vrid']} virtual-ip {v['vip']}")
            body.append(f"vrrp vrid {v['vrid']} priority {v['priority']}")
            if v.get("preempt"):
                body.append(f"vrrp vrid {v['vrid']} preempt-mode timer delay 20")
        if svi.cost is not None:
            body.append(f"ospf cost {svi.cost}")
        body.extend(svi.extra)
        c.block(f"interface Vlanif{svi.vlan}", body)

    # --- Loopback ---
    if p.loopback:
        lb = [f"ip address {p.loopback}"]
        if p.loopback_cost is not None:
            lb.append(f"ospf cost {p.loopback_cost}")
        c.block("interface LoopBack0", lb)

    # --- DHCP ---
    if p.dhcp_pools:
        c.cmd("dhcp enable")
        c.raw(BANNER)
        for pool in p.dhcp_pools:
            body = [
                f"network {pool.network} mask {pool.mask}",
                f"gateway-list {pool.gateway}",
                f"dns-list {' '.join(pool.dns)}",
                f"lease day {pool.lease_days}",
            ]
            for seg in pool.excluded:
                body.append(f"excluded-ip-address {seg}")
            c.block(f"ip pool {pool.name}", body)
    if p.dhcp_relay:
        c.cmd(f"dhcp relay server-group 1 ip {p.dhcp_relay[0]}")
        c.raw(BANNER)
        relay_body = ["dhcp select relay", "dhcp relay server-select 1"]
        for svi in sorted(p.svifs, key=lambda s: s.vlan):
            if svi.area and not c.attach(f"Vlanif{svi.vlan}", relay_body):
                c.block(f"interface Vlanif{svi.vlan}", relay_body)

    # --- ACL ---
    for acl in p.acls:
        head = f"acl number {acl['id']}"
        body = [f"description {acl.get('desc') or acl['name']}"] if (acl.get("desc") or acl.get("name")) else []
        rule_id = 5
        basic = 2000 <= acl["id"] <= 2999
        for rule in acl["rules"]:
            for src in rule.get("src_cidr", ["any"]):
                if basic:
                    body.append(_acl_rule(rule_id, rule, src, "any", basic=True))
                    rule_id += 5
                    continue
                for dst in rule.get("dst_cidr", ["any"]):
                    body.append(_acl_rule(rule_id, rule, src, dst))
                    rule_id += 5
        c.block(head, body)

    # --- OSPF ---
    if p.ospf:
        c.raw(f"ospf {p.ospf['process']} router-id {p.ospf['router_id']}")
        for area_id in sorted(p.ospf["areas"]):
            c.cmd(f"area {area_id}", 1)
            for net in p.ospf["areas"][area_id]:
                c.cmd(f"network {net}", 2)
        c.raw(BANNER)

    # --- BGP ---
    if p.bgp:
        c.raw(BANNER)
        c.raw(f"bgp {p.bgp['as']}")
        c.cmd(f"router-id {p.bgp['router_id']}", 1)
        for peer in p.bgp["peers"]:
            c.cmd(f"peer {peer['ip']} as-number {peer['as']}")
        c.cmd("ipv4-family unicast")
        for peer in p.bgp["peers"]:
            c.cmd(f"peer {peer['ip']} enable", 1)
        for net in p.bgp["networks"]:
            import ipaddress as _ip
            n = _ip.ip_network(net, strict=False)
            c.cmd(f"network {n.network_address} {n.netmask}", 1)
        c.raw(BANNER)

    # --- NAT ---
    if p.nat:
        body = [f"nat outbound {p.nat['acl']}"]
        for m in p.nat["server"]:
            body.append(f"nat server protocol {m['proto']} global {m['public']} "
                        f"{m['port']} inside {m['private']} {m['port']}")
        # 优先并进已有的出口接口块，没有再单独起一个
        if not c.attach("XGigabitEthernet0/0/2", body):
            c.block("interface XGigabitEthernet0/0/2", body)

    # --- 防火墙安全域与策略 ---
    if p.fw_zones:
        for zone, ifaces in p.fw_zones.items():
            body = [f"add interface {i}" for i in ifaces]
            c.block(f"firewall zone {zone}", body)
        for pol in p.fw_policies or []:
            body = [f"source-zone {pol['src']}",
                    f"destination-zone {pol['dst']}"]
            if pol.get("service"):
                body.append("service " + " ".join(pol["service"]))
            body.append(f"action {pol['action']}")
            body.append(f"description {pol.get('desc','')}")
            c.block(f"security-policy rule name {pol['name']}", body)

    # --- WLAN ---
    if p.wlan:
        for s in p.wlan["ssids"]:
            c.block(f"security-profile name {s['name']}-sec", [
                f"security wpa2 psk pass-phrase {s['passphrase']} aes",
                "security wpa2 psk authentication open",
            ])
        c.cmd(f"capwap source interface {p.wlan['capwap_source']}")
        c.raw(BANNER)
        for ssid in p.wlan["ssids"]:
            c.raw(f"vap-profile name {ssid['name']}")
            c.cmd(f"service-vlan vlan-id {ssid['vlan']}")
            c.cmd(f"security-profile {ssid['name']}-sec")
            c.raw(BANNER)
            c.raw(f"ssid-profile name {ssid['name']}")
            c.cmd(f"ssid {ssid['name']}")
            c.raw(BANNER)

    # --- 静态路由 ---
    for r in p.static_routes:
        c.cmd(r)
    if p.role == "access":
        c.cmd("ip route-static 0.0.0.0 0.0.0.0 10.99.0.1")

    # --- 本地账号 ---
    c.raw(BANNER)
    c.block("aaa", [
        "local-user admin password irreversible-cipher Admin@12345",
        "local-user admin privilege level 15",
        "local-user admin service-type telnet ssh http",
    ])
    vty_body = ["authentication-mode aaa", "protocol inbound ssh"]
    if getattr(p, "vty_acl", None):
        vty_body.append(f"acl {p.vty_acl} inbound")
    c.block("user-interface vty 0 4", vty_body)

    c.raw("return")
    return c.text()


def _acl_rule(rule_id: int, rule: dict, src: str, dst: str,
              basic: bool = False) -> str:
    """生成一条 ACL 规则。

    basic=True 表示基本 ACL（2000-2999）：华为只允许匹配源地址，
    写成 destination 是语法错误——这是最容易忽略的一处。
    """
    action = rule["action"]
    proto = rule.get("proto", "ip")

    def fmt(cidr: str) -> str:
        if cidr.replace(" ", "") in ("0.0.0.00.0.0.0", "0.0.0.0255.255.255.255"):
            return "any"
        return cidr

    parts = [f"rule {rule_id} {action}"]
    if proto != "ip" and not basic:
        parts.append(proto)
    src_txt = fmt(src)
    parts.append("source any" if src_txt == "any" else f"source {src_txt}")
    if not basic:
        dst_txt = fmt(dst)
        parts.append("destination any" if dst_txt == "any"
                     else f"destination {dst_txt}")
        if proto in ("tcp", "udp") and rule.get("dst_port"):
            parts.append(f"destination-port eq {rule['dst_port']}")
    return " ".join(parts)
