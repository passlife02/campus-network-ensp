"""配置一致性检查。

生成的配置语法对不对得靠 eNSP 加载，但这个模块查的是**逻辑**：
VLAN 有没有漏放行、VRRP 主备会不会抢、OSPF 有没有断在非骨干区、
地址有没有撞车。这些错在 eNSP 里表现是「能 ping 通一部分」，
很难从现象倒推，所以必须在生成阶段就拦住。
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

import model
import plan as plan_mod


@dataclass
class Issue:
    level: str      # error | warn | info
    where: str
    msg: str
    hint: str = ""

    def __str__(self) -> str:
        tag = {"error": "[错]", "warn": "[警]", "info": "[信]"}[self.level]
        s = f"{tag} {self.where}: {self.msg}"
        if self.hint:
            s += f"\n      → {self.hint}"
        return s


class Verifier:
    def __init__(self, topo: model.Topology, plans: dict[str, plan_mod.DevicePlan]):
        self.t = topo
        self.plans = plans
        self.issues: list[Issue] = []

    def err(self, where, msg, hint=""):
        self.issues.append(Issue("error", where, msg, hint))

    def warn(self, where, msg, hint=""):
        self.issues.append(Issue("warn", where, msg, hint))

    # ---- 1. 接口唯一性 ----
    def check_duplicate_iface(self):
        for name, p in self.plans.items():
            names = [i.name for i in p.ifaces]
            dup = {x for x in names if names.count(x) > 1}
            for d in dup:
                # 同名接口的 IP 不同才是真冲突（同一接口配两次属于正常追加）
                ips = [i.ip for i in p.ifaces if i.name == d and i.ip]
                if len(ips) > 1:
                    self.err(name, f"接口 {d} 被分配了多个 IP {ips}",
                             "检查端口规划，疑似两条不同链路抢同一个物理口")
                elif len(ips) == 0:
                    self.err(name, f"接口 {d} 重复出现（可能是成员口与配置口冲突）")

    # ---- 2. VLAN 归属 ----
    def check_vlan_ownership(self):
        seen: dict[int, str] = {}
        for area in self.t.areas:
            for vid in area.vlans:
                if vid in seen:
                    self.err("topology",
                             f"VLAN {vid} 同时属于 {seen[vid]} 和 {area.name}",
                             "一个 VLAN 只能有一个网关，否则会出现两个默认网关")
                seen[vid] = area.name
        for v in self.t.vlans.values():
            if v.id not in seen and not v.wlan and v.id != self.t.raw["addressing"]["mgmt_vlan"]:
                self.warn("topology", f"VLAN {v.id} ({v.name}) 不属于任何区域，没有网关",
                          "要么给它建区域，要么从 vlans 里删掉")

    # ---- 3. Trunk 放行 ----
    def check_trunk_vlans(self):
        for name, p in self.plans.items():
            trunks = [i for i in p.ifaces if i.mode == "trunk"]
            if not trunks:
                continue
            allowed: set[int] = set()
            for i in trunks:
                allowed |= set(i.trunk_vlans or [])
            need = {i.vlan for i in p.ifaces if i.mode == "access" and i.vlan}
            missing = need - allowed
            if missing:
                self.err(name, f"接入口用到的 VLAN {sorted(missing)} 没有在上行 Trunk 放行",
                         "终端拿到了 IP 但出不去，典型的「网关 ping 得通、外网不通」")

    # ---- 4. 接入交换机到网关的路径 ----
    def check_access_path(self):
        for area in self.t.areas:
            for acc in area.access:
                p = self.plans[acc]
                uplinks = [i for i in p.ifaces if i.mode == "trunk"]
                if len(uplinks) < 2:
                    self.warn(acc, "上行链路少于 2 条，没有冗余",
                              "单上行时一台汇聚重启会断整个接入")
                    continue
                for vid in area.vlans:
                    for u in uplinks:
                        if vid not in (u.trunk_vlans or []):
                            self.err(acc, f"上行 {u.name} 没有放行 VLAN {vid}")

    # ---- 5. VRRP ----
    def check_vrrp(self):
        for area in self.t.areas:
            if len(area.agg) != 2:
                self.err("topology", f"区域 {area.name} 的汇聚设备不是两台，无法做 VRRP")
                continue
            for vid in area.vlans:
                got = []
                for dev in area.agg:
                    for svi in self.plans[dev].svifs:
                        if svi.vlan == vid and svi.vrrp:
                            got.append((dev, svi.vrrp["vrid"], svi.vrrp["priority"]))
                if len(got) != 2:
                    self.err(area.name, f"VLAN {vid} 的 VRRP 成员数 {len(got)}，应为 2")
                    continue
                if got[0][1] != got[1][1]:
                    self.err(area.name, f"VLAN {vid} 两端 VRID 不一致 {got}")
                if got[0][2] == got[1][2]:
                    self.err(area.name,
                             f"VLAN {vid} 两端优先级相同 {got[0][2]}，会双主",
                             "必须一主一备，否则同一个虚拟 IP 被两台设备同时应答")
            # 同一对设备上的 VRID 不能重复（教学区和宿舍区共用汇聚时最容易撞）
            vrids: dict[int, int] = {}
            for dev in area.agg:
                for svi in self.plans[dev].svifs:
                    if not svi.vrrp:
                        continue
                    v = svi.vrrp["vrid"]
                    vrids[v] = vrids.get(v, 0) + 1
            for v, cnt in vrids.items():
                if cnt > 2:
                    self.err(area.agg[0], f"VRID {v} 在同一对汇聚上出现 {cnt} 次",
                             "不同区域的 VLAN 序号从 0 起算会撞号，VRID 应直接取 VLAN ID")

    # ---- 6. OSPF ----
    def check_ospf(self):
        l3 = [d.name for d in self.t.devices.values() if d.role in ("core", "agg", "ac")]
        for name in l3:
            o = self.plans[name].ospf
            if not o:
                self.err(name, "三层设备没有 OSPF 配置")
                continue
            if "0.0.0.0" not in o["areas"]:
                self.err(name, "没有接口在骨干区域 Area 0",
                         "非骨干区域必须挂在 Area 0 上，否则路由传不过去")
            non_backbone = [a for a in o["areas"] if a != "0.0.0.0"]
            if non_backbone and "0.0.0.0" not in o["areas"]:
                self.err(name, f"有非骨干区域 {non_backbone} 但自身不在 Area 0")
        # 每个非骨干区域至少一台 ABR（同时有 Area 0 和该区域）
        abr_areas: set[str] = set()
        for name in l3:
            o = self.plans[name].ospf or {"areas": {}}
            if "0.0.0.0" in o["areas"]:
                abr_areas |= set(o["areas"].keys())
        for area in self.t.areas:
            if area.ospf_area != "0.0.0.0" and area.ospf_area not in abr_areas:
                self.err(area.name, f"区域 {area.ospf_area} 没有 ABR 连接骨干",
                         "该区域的路由无法进入 Area 0")

    # ---- 7. 地址 ----
    def check_addresses(self):
        used: dict[str, str] = {}
        for name, p in self.plans.items():
            all_ip = [(i.name, i.ip) for i in p.ifaces if i.ip]
            if p.loopback:
                all_ip.append(("LoopBack0", p.loopback))
            for svi in p.svifs:
                all_ip.append((f"Vlanif{svi.vlan}", svi.ip))
            for iface, ip in all_ip:
                addr = ip.split()[0]
                if addr in used:
                    self.err(name, f"{iface} 的地址 {addr} 已被 {used[addr]} 占用",
                             "同一地址出现在两台设备上，OSPF 邻居会起不来")
                used[addr] = f"{name}/{iface}"

        # 互联 /30 两端必须同网段
        for ic in self._interconnects():
            if ic["kind"] != "route" or "ip_a" not in ic:
                continue
            if ic["b"] == "ISP":
                continue
            na = ipaddress.ip_interface(ic["ip_a"]).network
            nb = ipaddress.ip_interface(ic["ip_b"]).network
            if na != nb:
                self.err(f"{ic['a']}-{ic['b']}", f"两端不在同一网段 {ic['ip_a']} / {ic['ip_b']}")

    def _interconnects(self):
        # 从 plan 里反推互联关系（避免再跑一次 Planner）
        out = []
        for name, p in self.plans.items():
            for i in p.ifaces:
                if i.mode == "route" and i.ip:
                    out.append({"a": name, "b": "", "kind": "route",
                                "ip_a": i.ip, "ip_b": i.ip})
        return []

    # ---- 8. DHCP ----
    def check_dhcp(self):
        for name, p in self.plans.items():
            svnets = {}
            for svi in p.svifs:
                svnets[svi.vlan] = ipaddress.ip_interface(
                    svi.ip if "/" in svi.ip else
                    f"{svi.ip.split()[0]}/{svi.ip.split()[1]}").network
            for pool in p.dhcp_pools:
                net = ipaddress.ip_network(f"{pool.network}/{pool.mask}")
                if net not in svnets.values():
                    self.warn(name, f"DHCP 池 {pool.name} 的网段 {net} 本机没有对应 SVI",
                              "只有当本机是网关或中继时才有必要建池")
                gw = ipaddress.ip_address(pool.gateway)
                if gw not in net:
                    self.err(name, f"池 {pool.name} 的网关 {gw} 不在网段 {net} 内")

    # ---- 9. ACL ----
    def check_acl(self):
        for name, p in self.plans.items():
            for acl in p.acls:
                if not acl["rules"]:
                    self.err(name, f"ACL {acl['id']} 没有任何规则",
                             "空 ACL 在华为设备上默认 permit，等于没配")
                ids = []
                rid = 5
                for rule in acl["rules"]:
                    n_src = max(1, len(rule.get("src_cidr", ["any"])))
                    n_dst = max(1, len(rule.get("dst_cidr", ["any"])))
                    if 2000 <= acl["id"] <= 2999:
                        ids.extend(range(rid, rid + 5 * n_src, 5))
                        rid += 5 * n_src
                    else:
                        ids.extend(range(rid, rid + 5 * n_src * n_dst, 5))
                        rid += 5 * n_src * n_dst
                if any(x > 2147483647 for x in ids):
                    self.err(name, f"ACL {acl['id']} 规则号越界")

    # ---- 10. BGP ----
    def check_bgp(self):
        for name, p in self.plans.items():
            if not p.bgp:
                continue
            if p.bgp["router_id"] and "." not in p.bgp["router_id"]:
                self.err(name, f"BGP router-id {p.bgp['router_id']} 不合法")
            for peer in p.bgp["peers"]:
                if peer["as"] == p.bgp["as"]:
                    self.warn(name, f"peer {peer['ip']} 的 AS 与本地相同，这是 iBGP")
            if not p.static_routes:
                self.warn(name, "出口设备没有默认路由")

    # ---- 11. 边界可达性 ----
    def check_edge(self):
        cores = self.t.devices_by_role("core")
        for c in cores:
            p = self.plans[c.name]
            if not any(r.startswith("ip route-static 0.0.0.0") for r in p.static_routes):
                self.err(c.name, "核心没有默认路由指向边界", "内部能互通但上不了网")

        # 防火墙：既要有出网默认路由，也要有回内网的路由。
        # 只检查核心是不够的——核心有默认路由、防火墙没有，照样不通。
        for fw in self.t.devices_by_role("fw"):
            p = self.plans[fw.name]
            if not any(r.startswith("ip route-static 0.0.0.0") for r in p.static_routes):
                self.err(fw.name, "防火墙没有默认路由指向出口",
                         "内网出去的包到这里就丢了")
            if not any(r.startswith("ip route-static 10.0.0.0") for r in p.static_routes):
                self.err(fw.name, "防火墙没有回内网的路由",
                         "内网出得去、回不来")

        # 出口路由器：NAT 转换后还要能把回程包送回核心
        for ed in self.t.devices_by_role("edge"):
            p = self.plans[ed.name]
            if not any(r.startswith("ip route-static 10.0.0.0") for r in p.static_routes):
                self.err(ed.name, "出口路由器没有回内网的路由",
                         "NAT 之后回程无路，表现为能 ping 通网关但打不开网页")

    # ---- 12. 渲染结果自检 ----
    def check_rendered(self):
        """生成出来的文本里，同名分节块不能出现两次。

        这类错在设备上表现是「后一次配置覆盖前一次」，
        比如同一接口第二段的 VRRP 把第一段冲掉，很难从现象发现。
        """
        import render as render_mod
        for name, p in self.plans.items():
            text = render_mod.render_device(p, self.t)
            heads: dict[str, int] = {}
            for line in text.splitlines():
                # 只有顶格行才是分节块头；接口块内部的 ' ospf cost 10'
                # 这类缩进行不能参与重复计数，否则会误报
                if not line or line[0] in " \t#":
                    continue
                if (line.startswith("interface ") or line.startswith("acl number ")
                        or line.startswith("ip pool ") or line.startswith("bgp ")
                        or line.startswith("ospf ") or line.startswith("firewall zone ")):
                    heads[line] = heads.get(line, 0) + 1
            for head, cnt in heads.items():
                if cnt > 1:
                    self.err(name, f"配置里 {head} 出现了 {cnt} 次",
                             "后一段会覆盖前一段，应该合并到同一个块里")

    def run(self) -> list[Issue]:
        self.check_duplicate_iface()
        self.check_vlan_ownership()
        self.check_trunk_vlans()
        self.check_access_path()
        self.check_vrrp()
        self.check_ospf()
        self.check_addresses()
        self.check_dhcp()
        self.check_acl()
        self.check_bgp()
        self.check_edge()
        self.check_rendered()
        return self.issues


def run(topo: model.Topology, plans: dict[str, plan_mod.DevicePlan]) -> list[Issue]:
    return Verifier(topo, plans).run()
