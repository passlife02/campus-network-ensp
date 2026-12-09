"""从拓扑推导出每台设备要做什么。

输入 topology.json，输出 DevicePlan 列表——里面是「结构化意图」，
还没变成华为命令。render.py 只负责把意图翻译成 VRP 语法。

这样分层的好处：换厂商（思科/华为）只改 render，验证逻辑不用动。
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field

import model


# ---------------------------------------------------------------- 结构

@dataclass
class Iface:
    name: str
    desc: str = ""
    mode: str = "route"                 # route | trunk | access | member
    vlan: int | None = None
    trunk_vlans: list[int] | None = None
    ip: str | None = None               # "10.0.10.1 255.255.255.252"
    trunk_id: int | None = None
    stp_edge: bool = False
    cost: int | None = None             # OSPF 接口 cost，None 表示不输出
    extra: list[str] = field(default_factory=list)   # 接口块内的附加配置


@dataclass
class Svi:
    vlan: int
    ip: str                             # "10.10.10.2 255.255.255.0"
    vrrp: dict | None = None            # {"vrid":.., "priority":.., "vip":..}
    area: str = ""
    cost: int | None = None             # OSPF 接口 cost
    extra: list[str] = field(default_factory=list)


@dataclass
class DhcpPool:
    name: str
    network: str
    mask: str
    gateway: str
    dns: list[str]
    lease_days: int
    excluded: list[str] = field(default_factory=list)


@dataclass
class DevicePlan:
    name: str
    role: str
    model: str
    mgmt_ip: str
    ifaces: list[Iface] = field(default_factory=list)
    trunks: dict[int, list[str]] = field(default_factory=dict)   # trunk_id -> [ports]
    svifs: list[Svi] = field(default_factory=list)
    loopback: str | None = None
    loopback_cost: int | None = None   # LoopBack0 的 OSPF cost
    ospf: dict | None = None
    bgp: dict | None = None
    dhcp_pools: list[DhcpPool] = field(default_factory=list)
    dhcp_relay: list[str] = field(default_factory=list)          # server-group 地址
    acls: list[dict] = field(default_factory=list)
    nat: dict | None = None
    stp: dict | None = None
    static_routes: list[str] = field(default_factory=list)
    wlan: dict | None = None
    vlans_extra: list[int] = field(default_factory=list)
    fw_zones: dict | None = None
    fw_policies: list | None = None
    vty_acl: int | None = None
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- 工具

def _mask(net: ipaddress.IPv4Network) -> str:
    return str(net.netmask)


def _host(net: ipaddress.IPv4Network, offset: int) -> str:
    return f"{net[offset]} {_mask(net)}"


class Planner:
    def __init__(self, topo: model.Topology):
        self.t = topo
        self.raw = topo.raw
        self.plans: dict[str, DevicePlan] = {}
        for d in topo.devices.values():
            self.plans[d.name] = DevicePlan(
                name=d.name, role=d.role, model=d.model, mgmt_ip=d.mgmt_ip
            )
        self.interconnects: list[dict] = []

    # -- 1. 三层互联：CORE1-CORE2 / CORE-AGG / CORE-FW-EDGE / AC
    def build_interconnects(self) -> None:
        cores = [d.name for d in self.t.devices_by_role("core")]
        aggs = [d.name for d in self.t.devices_by_role("agg")]

        # 核心之间：Eth-Trunk 1，2×10G
        net = ipaddress.ip_network("10.0.1.0/30")
        self._eth_trunk_link(cores[0], cores[1], trunk_id=1,
                             a_ports=[1, 2], b_ports=[1, 2],
                             subnet=net, desc="CORE 互联", area="backbone")

        # 每台 AGG 双上行到两台 CORE，各自一个 Eth-Trunk（同对设备，合法）
        for i, agg in enumerate(aggs, start=1):
            net = ipaddress.ip_network(f"10.0.{i * 10}.0/30")
            self._eth_trunk_link(cores[0], agg, trunk_id=10 + i,
                                 a_ports=[2 * i + 1, 2 * i + 2],
                                 b_ports=[1, 2], subnet=net,
                                 desc=f"CORE1-{agg}", area="backbone")
            net = ipaddress.ip_network(f"10.0.{i * 10 + 1}.0/30")
            self._eth_trunk_link(cores[1], agg, trunk_id=20 + i,
                                 a_ports=[2 * i + 1, 2 * i + 2],
                                 b_ports=[3, 4], subnet=net,
                                 desc=f"CORE2-{agg}", area="backbone")

        # 核心 ↔ 边界防火墙 ↔ 出口路由器
        fw = [d.name for d in self.t.devices_by_role("fw")][0]
        edge = [d.name for d in self.t.devices_by_role("edge")][0]
        for idx, core in enumerate(cores):
            net = ipaddress.ip_network(f"10.0.{200 + idx}.0/30")
            self._route_link(core, fw, net, core_port=11 + idx, peer_port=1 + idx,
                             desc=f"{core}-{fw}", area="edge")
        net = ipaddress.ip_network("10.0.203.0/30")
        self._route_link(fw, edge, net, core_port=3, peer_port=1,
                         desc=f"{fw}-{edge}", area="edge")

        # 出口 ↔ ISP：两端地址在 topology 里显式给出（一端是运营商分配的）
        bcfg = self.raw["bgp"]
        isp_ip = bcfg["edge_to_isp_peer"]
        edge_ip = bcfg["edge_public_ip"]
        self.plans[edge].ifaces.append(
            Iface("XGigabitEthernet0/0/2", desc="EDGE-ISP", mode="route",
                  ip=f"{edge_ip.split('/')[0]} {ipaddress.ip_network(edge_ip, strict=False).netmask}"))
        self.interconnects.append({
            "a": edge, "b": "ISP",
            "net": ipaddress.ip_network(edge_ip, strict=False),
            "area": "edge", "kind": "route",
            "ip_a": f"{edge_ip.split('/')[0]} {ipaddress.ip_network(edge_ip, strict=False).netmask}",
            "ip_b": f"{isp_ip} "
                    f"{ipaddress.ip_network(edge_ip, strict=False).netmask}",
        })

        # AC 挂两台核心
        ac = [d.name for d in self.t.devices_by_role("ac")][0]
        for idx, core in enumerate(cores):
            net = ipaddress.ip_network(f"10.0.{204 + idx}.0/30")
            self._route_link(core, ac, net, core_port=13 + idx, peer_port=1 + idx,
                             desc=f"{core}-{ac}", area="backbone")

    def _eth_trunk_link(self, a, b, trunk_id, a_ports, b_ports, subnet, desc, area):
        for side, dev, ports in (("a", a, a_ports), ("b", b, b_ports)):
            p = self.plans[dev]
            p.trunks.setdefault(trunk_id, [])
            for port in ports:
                p.trunks[trunk_id].append(f"XGigabitEthernet0/0/{port}")
        # 三层口放在 Eth-Trunk 上
        ip_a = _host(subnet, 1)
        ip_b = _host(subnet, 2)
        self.plans[a].ifaces.append(
            Iface(f"Eth-Trunk{trunk_id}", desc=desc, mode="route", ip=ip_a, trunk_id=trunk_id))
        self.plans[b].ifaces.append(
            Iface(f"Eth-Trunk{trunk_id}", desc=desc, mode="route", ip=ip_b, trunk_id=trunk_id))
        self.interconnects.append({"a": a, "b": b, "net": subnet, "area": area,
                                   "kind": "eth-trunk", "trunk_id": trunk_id})

    def _route_link(self, a, b, subnet, core_port, peer_port, desc, area,
                    peer_is_external=False):
        ip_a = _host(subnet, 1)
        ip_b = _host(subnet, 2)
        self.plans[a].ifaces.append(
            Iface(f"XGigabitEthernet0/0/{core_port}", desc=desc, mode="route", ip=ip_a))
        if not peer_is_external:
            self.plans[b].ifaces.append(
                Iface(f"XGigabitEthernet0/0/{peer_port}", desc=desc, mode="route", ip=ip_b))
        self.interconnects.append({"a": a, "b": b, "net": subnet, "area": area,
                                   "kind": "route", "ip_a": ip_a, "ip_b": ip_b})

    # -- 2. 汇聚/核心上的网关 SVI + VRRP
    def build_svis(self) -> None:
        for area in self.t.areas:
            primary, secondary = area.agg[0], area.agg[1]
            for vid in area.vlans:
                v = self.t.vlan(vid)
                vrid = area.vrid(vid)
                for idx, dev in enumerate((primary, secondary)):
                    offset = 2 + idx                     # .2 主 / .3 备
                    self.plans[dev].svifs.append(Svi(
                        vlan=vid,
                        ip=_host(v.subnet, offset),
                        vrrp={
                            "vrid": vrid,
                            "priority": 120 if idx == 0 else 100,
                            "vip": str(v.gateway),
                            "preempt": True,
                        },
                        area=area.ospf_area,
                    ))

    # -- 3. 接入交换机下挂端口
    def build_access_ports(self) -> None:
        pattern = self.raw["access_ports"]["pattern"]
        # 同一台汇聚可能同时服务多个区域（教学区与宿舍区共用 AGG3/AGG4），
        # 端口号必须跨区域连续递增，不能每个区域各自从 1 起算。
        if not hasattr(self, "_agg_port_used"):
            self._agg_port_used: dict[str, int] = {}
        for area in self.t.areas:
            for idx, acc in enumerate(area.access):
                vid = area.vlans[idx % len(area.vlans)]
                v = self.t.vlan(vid)
                p = self.plans[acc]
                # 终端口
                for port in range(1, pattern["user_ports"] + 1):
                    p.ifaces.append(Iface(
                        f"GigabitEthernet0/0/{port}",
                        desc=f"{v.purpose}-{port:02d}",
                        mode="access", vlan=vid, stp_edge=True))
                # AP 口
                for port in range(pattern["user_ports"] + 1,
                                  pattern["user_ports"] + pattern["ap_ports"] + 1):
                    p.ifaces.append(Iface(
                        f"GigabitEthernet0/0/{port}",
                        desc=f"AP-{port:02d}", mode="access", vlan=99, stp_edge=True))
                # 双上行到两台 AGG
                for j, agg in enumerate(area.agg):
                    uplink = pattern["user_ports"] + pattern["ap_ports"] + 1 + j
                    p.ifaces.append(Iface(
                        f"GigabitEthernet0/0/{uplink}", desc=f"to-{agg}",
                        mode="trunk", trunk_vlans=sorted(area.vlans + [99])))
                    agg_plan = self.plans[agg]
                    agg_port = self._agg_port_used.get(agg, 0) + 1
                    self._agg_port_used[agg] = agg_port
                    agg_plan.ifaces.append(Iface(
                        f"GigabitEthernet0/0/{agg_port}",
                        desc=f"to-{acc}", mode="trunk",
                        trunk_vlans=sorted(area.vlans + [99])))

    # -- 4. OSPF
    def build_ospf(self) -> None:
        proc = int(self.raw["ospf"]["process"])
        for dev in self.t.devices.values():
            p = self.plans[dev.name]
            if dev.role not in ("core", "agg", "ac"):
                continue
            nets: dict[str, list[str]] = {}
            if dev.loopback is not None:
                p.loopback = f"10.255.0.{dev.loopback} 255.255.255.255"
                nets.setdefault("0.0.0.0", []).append("10.255.0.0 0.0.0.255")
            for ic in self.interconnects:
                if ic["area"] != "backbone":
                    continue
                for side in ("a", "b"):
                    if ic[side] == dev.name:
                        n = ic["net"]
                        nets.setdefault("0.0.0.0", []).append(
                            f"{n.network_address} {n.hostmask}")
            for svi in p.svifs:
                if not svi.area:
                    continue          # 管理 VLAN 不用进 OSPF，全园区同网段
                nets.setdefault(svi.area, []).append(
                    self._net_phrase(svi.ip))
            # 把 ospf.cost 落到具体接口上：互联段便宜、业务 VLAN 贵，
            # 这样跨区流量会走骨干互联，不会绕行到别的业务 Vlanif 上去。
            cst = self.raw["ospf"].get("cost") or {}
            if dev.loopback is not None:
                p.loopback_cost = int(cst.get("loopback", 0))
            backbone_nets = {n for n in nets.get("0.0.0.0", [])}
            for ifc in p.ifaces:
                if ifc.mode != "route" or not ifc.ip:
                    continue
                addr, mask = ifc.ip.split()
                net = ipaddress.ip_network(f"{addr}/{mask}", strict=False)
                phrase = f"{net.network_address} {net.hostmask}"
                if phrase in backbone_nets and net.prefixlen == 30:
                    ifc.cost = int(cst.get("interconnect", 10))
            for svi in p.svifs:
                if svi.area:
                    svi.cost = int(cst.get("user_vlan", 100))

            p.ospf = {
                "process": proc,
                "router_id": f"10.255.0.{dev.loopback}" if dev.loopback else dev.mgmt_ip,
                "areas": nets,
            }

    def _ic_peer_ip(self, dev: str, peer: str) -> str:
        """从互联表里取对端 IP。约定 a 侧用 .1、b 侧用 .2。"""
        for ic in self.interconnects:
            if {ic["a"], ic["b"]} == {dev, peer}:
                net = ic["net"]
                return str(net[2] if ic["a"] == dev else net[1])
        raise model.TopologyError(f"{dev} 与 {peer} 之间没有互联")

    def _net_phrase(self, ip_cidr: str) -> str:
        addr, mask = ip_cidr.split()
        net = ipaddress.ip_network(f"{addr}/{mask}", strict=False)
        return f"{net.network_address} {net.hostmask}"

    # -- 5. DHCP
    def build_dhcp(self) -> None:
        dcfg = self.raw["dhcp"]
        for area in self.t.areas:
            primary = area.agg[0]
            for vid in area.vlans:
                v = self.t.vlan(vid)
                if not v.dhcp:
                    continue
                self.plans[primary].dhcp_pools.append(DhcpPool(
                    name=f"pool-{v.name}",
                    network=str(v.subnet.network_address),
                    mask=_mask(v.subnet),
                    gateway=str(v.gateway),
                    dns=dcfg["dns"],
                    lease_days=dcfg["lease_days"],
                    excluded=[f"{v.subnet[1]} {v.subnet[2]} {v.subnet[3]}"]
                    if v.subnet.num_addresses > 4 else [],
                ))
        # 备用汇聚与核心做中继
        for dev in self.t.devices_by_role("agg") + self.t.devices_by_role("core"):
            server = None
            for area in self.t.areas:
                if dev.name == area.agg[1]:
                    server = self.plans[area.agg[0]].svifs[0].ip.split()[0]
            if server:
                self.plans[dev.name].dhcp_relay.append(server)

        # 管理 VLAN 的池在核心上
        mgmt = self.t.vlan(int(self.raw["addressing"]["mgmt_vlan"]))
        self.plans["CORE1"].dhcp_pools.append(DhcpPool(
            name=f"pool-{mgmt.name}", network=str(mgmt.subnet.network_address),
            mask=_mask(mgmt.subnet), gateway=str(mgmt.gateway),
            dns=dcfg["dns"], lease_days=dcfg["lease_days"], excluded=[]))

    # -- 6. 边界：BGP / NAT / 静态默认路由
    def build_edge(self) -> None:
        b = self.raw["bgp"]
        edge = [d.name for d in self.t.devices_by_role("edge")][0]
        fw = [d.name for d in self.t.devices_by_role("fw")][0]
        p = self.plans[edge]
        p.bgp = {
            "as": b["as_internal"],
            "router_id": p.loopback.split()[0] if p.loopback else "10.255.0.254",
            "peers": [
                {"ip": b["edge_to_isp_peer"], "as": b["as_isp"], "desc": "ISP"},
            ],
            "networks": b["nets_to_isp"],
            "default_originate": True,
        }
        p.nat = {
            "acl": int(self.raw["nat"]["outbound_acl"]),
            "server": self.raw["nat"]["server_mappings"],
        }
        p.static_routes.append("ip route-static 0.0.0.0 0.0.0.0 "
                               f"{b['edge_to_isp_peer']}")
        # 核心/汇聚的默认路由指到防火墙内网侧
        fw_trust_ip = self.plans[fw].ifaces[0].ip.split()[0]
        cores = [d.name for d in self.t.devices_by_role("core")]
        for core in cores:
            self.plans[core].static_routes.append(
                f"ip route-static 0.0.0.0 0.0.0.0 {fw_trust_ip}")

        # 防火墙自己也要有路由：出网默认指向出口路由器，
        # 回内网则两条等价路径分别指向两台核心。
        # 少了这两段，内网出去的包在防火墙上就被丢掉了。
        fw_plan = self.plans[fw]
        fw_plan.static_routes.append(
            f"ip route-static 0.0.0.0 0.0.0.0 {self._ic_peer_ip(fw, edge)}")
        internal_nets = sorted({str(v.subnet) for v in self.t.vlans.values()
                                if v.net in ("internal", "guest", "mgmt", "dmz_in")})
        for core in cores:
            fw_plan.static_routes.append(
                "ip route-static 10.0.0.0 255.0.0.0 "
                f"{self._ic_peer_ip(fw, core)}")
        # 出口路由器同样要能把包送回核心，否则 NAT 之后回程无路
        p.static_routes.append(
            "ip route-static 10.0.0.0 255.0.0.0 "
            f"{self._ic_peer_ip(edge, fw)}")
        self.plans[fw].notes.append("trust: 核心侧两跳; untrust: 出口侧一跳; dmz: 服务器区")
        self.plans[fw].fw_zones = {
            "trust": [i.name for i in self.plans[fw].ifaces[:2]],
            "untrust": [self.plans[fw].ifaces[2].name],
        }
        self.plans[fw].fw_policies = [
            {"name": "trust-to-untrust", "src": "trust", "dst": "untrust",
             "action": "permit", "desc": "内网出访"},
            {"name": "untrust-to-internal-web", "src": "untrust", "dst": "trust",
             "action": "permit", "service": ["tcp/443", "tcp/80"],
             "desc": "NAT server 回程：仅放行 443/80 到内网门户，其余拒绝"},
        ]

    # -- 7. ACL
    def build_acls(self) -> None:
        # 出口 NAT 用的 ACL：匹配所有内网网段
        edge = [d.name for d in self.t.devices_by_role("edge")][0]
        nat_acl = {"id": int(self.raw["nat"]["outbound_acl"]),
                   "name": "NAT-INSIDE", "rules": []}
        for v in self.t.vlans.values():
            if v.net in ("internal", "guest", "mgmt", "dmz_in"):
                cidr = f"{v.subnet.network_address} {v.subnet.hostmask}"
                nat_acl["rules"].append(
                    {"action": "permit", "proto": "ip",
                     "src_cidr": [cidr], "dst_cidr": ["0.0.0.0 255.255.255.255"]})
        self.plans[edge].acls.append(nat_acl)

        # 分区互访策略：每个挂载点只挂一个 ACL，避免同一接口同方向互相覆盖
        for pol in self.raw["acl_policies"]:
            targets: list[str] = []
            for t in pol.get("devices") or ["core"]:
                if t in self.t.devices:
                    targets.append(t)
                else:
                    targets += [d.name for d in self.t.devices_by_role(t)]
            rule_set = [self._resolve_rule(r) for r in pol["rules"]]
            apply = pol.get("apply") or {}
            for dn in targets:
                pl = self.plans[dn]
                pl.acls.append({"id": pol["id"], "name": pol["name"],
                                "desc": pol["desc"], "rules": rule_set})
                if apply.get("type") == "interface":
                    line = (f"traffic-filter {apply.get('dir', 'inbound')} "
                            f"acl {pol['id']}")
                    svi = next((x for x in pl.svifs
                                if f"Vlanif{x.vlan}" == apply["iface"]), None)
                    if svi is None:
                        raise model.TopologyError(
                            f"{dn} 上没有 {apply['iface']}，无法挂载 ACL {pol['id']}")
                    svi.extra.append(line)
                elif apply.get("type") == "vty":
                    pl.vty_acl = pol["id"]

    def _resolve_rule(self, rule: dict) -> dict:
        out = dict(rule)
        out["src_cidr"] = self._group_cidrs(rule["src"])
        out["dst_cidr"] = self._group_cidrs(rule["dst"])
        return out

    def _group_cidrs(self, key: str) -> list[str]:
        mapping = {
            "office": ["office"], "teaching": ["teaching"],
            "dorm": ["dorm"], "server": ["server"],
        }
        if key == "any":
            return ["0.0.0.0 255.255.255.255"]
        if key == "internal":
            return ["10.0.0.0 0.255.255.255"]
        if key == "mgmt":
            return ["10.99.0.0 0.0.0.255"]
        if key == "guest":
            return ["10.50.101.0 0.0.0.255"]
        names = mapping.get(key)
        if not names:
            raise model.TopologyError(f"ACL 里出现未知的对象组 {key}")
        out = []
        for a in self.t.areas:
            if a.name in names:
                for vid in a.vlans:
                    v = self.t.vlan(vid)
                    out.append(f"{v.subnet.network_address} {v.subnet.hostmask}")
        return out

    # -- 7.5 管理 VLAN（全园区一个二层域，设备管理地址都在这）
    def build_mgmt(self) -> None:
        mgmt_id = int(self.raw["addressing"]["mgmt_vlan"])
        for dev in self.t.devices.values():
            if dev.role in ("core", "agg", "access", "ac"):
                self.plans[dev.name].svifs.append(Svi(
                    vlan=mgmt_id,
                    ip=f"{dev.mgmt_ip} 255.255.255.0",
                    vrrp=None, area=""))

    # -- 8. STP / WLAN
    def build_stp(self) -> None:
        cfg = self.raw["stp"]
        for dev in self.t.devices_by_role("core") + self.t.devices_by_role("agg"):
            prio = cfg["root_priority"].get(dev.name)
            if prio is None:
                continue
            self.plans[dev.name].stp = {
                "mode": cfg["mode"], "priority": prio,
                "edge_port": cfg["bpdu_protection"],
            }

    def build_wlan(self) -> None:
        w = self.raw["wlan"]
        ac = w["ac"]
        self.plans[ac].vlans_extra = [s["vlan"] for s in w["ssids"]]
        self.plans[ac].wlan = {
            "capwap_source": w["capwap_source"],
            "ssids": w["ssids"],
            "ap_count": sum(len(v) for v in self.raw["access_ports"]["ap_bindings"].values()),
        }

    def run(self) -> dict[str, DevicePlan]:
        self.build_interconnects()
        self.build_svis()
        self.build_access_ports()
        self.build_ospf()
        self.build_mgmt()
        self.build_dhcp()
        self.build_edge()
        self.build_acls()
        self.build_stp()
        self.build_wlan()
        return self.plans


def build(topo: model.Topology) -> dict[str, DevicePlan]:
    return Planner(topo).run()
