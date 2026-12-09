"""规划推导：端口分配、VRRP、地址、DHCP 落点。"""

import unittest

import helpers


class TestPortAllocation(unittest.TestCase):
    def setUp(self):
        self.topo, self.plans = helpers.build()

    def test_no_duplicate_interface_per_device(self):
        for name, p in self.plans.items():
            names = [i.name for i in p.ifaces]
            self.assertEqual(len(names), len(set(names)),
                             f"{name} 有重复接口 {sorted(n for n in set(names) if names.count(n) > 1)}")

    def test_agg_serving_two_areas_gets_continuous_ports(self):
        # AGG3/AGG4 同时承载教学区和宿舍区，端口必须连续分配不能撞号
        for agg in ("AGG3", "AGG4"):
            ports = sorted(i.name for i in self.plans[agg].ifaces
                           if i.name.startswith("GigabitEthernet"))
            self.assertEqual(len(ports), 9, f"{agg} 应有 9 个下联口，实际 {len(ports)}")
            self.assertEqual(len(set(ports)), len(ports))

    def test_uplink_count_per_access_switch(self):
        for area in self.topo.areas:
            for acc in area.access:
                trunks = [i for i in self.plans[acc].ifaces if i.mode == "trunk"]
                self.assertEqual(len(trunks), 2, f"{acc} 应双上行")

    def test_access_port_count_matches_pattern(self):
        raw = helpers.load_raw()
        pat = raw["access_ports"]["pattern"]
        expect = pat["user_ports"] + pat["ap_ports"] + 2
        for area in self.topo.areas:
            for acc in area.access:
                n = len([i for i in self.plans[acc].ifaces
                         if i.name.startswith("GigabitEthernet")])
                self.assertEqual(n, expect, f"{acc} 端口数应为 {expect}")


class TestVrrp(unittest.TestCase):
    def setUp(self):
        self.topo, self.plans = helpers.build()

    def test_vrid_equals_vlan_id(self):
        for name, p in self.plans.items():
            for svi in p.svifs:
                if svi.vrrp:
                    self.assertEqual(svi.vrrp["vrid"], svi.vlan,
                                     f"{name} Vlanif{svi.vlan} 的 VRID 不等于 VLAN ID")

    def test_master_backup_priority_differs(self):
        for area in self.topo.areas:
            for vid in area.vlans:
                prios = []
                for dev in area.agg:
                    for svi in self.plans[dev].svifs:
                        if svi.vlan == vid and svi.vrrp:
                            prios.append(svi.vrrp["priority"])
                self.assertEqual(len(prios), 2, f"VLAN {vid} 的 VRRP 成员不是 2")
                self.assertNotEqual(prios[0], prios[1],
                                    f"VLAN {vid} 两端优先级相同会双主")

    def test_virtual_ip_is_gateway(self):
        for area in self.topo.areas:
            for vid in area.vlans:
                gw = str(self.topo.vlan(vid).gateway)
                for dev in area.agg:
                    for svi in self.plans[dev].svifs:
                        if svi.vlan == vid and svi.vrrp:
                            self.assertEqual(svi.vrrp["vip"], gw)


class TestAddressing(unittest.TestCase):
    def setUp(self):
        self.topo, self.plans = helpers.build()

    def test_no_duplicate_ip_anywhere(self):
        seen = {}
        for name, p in self.plans.items():
            items = [(i.name, i.ip) for i in p.ifaces if i.ip]
            if p.loopback:
                items.append(("LoopBack0", p.loopback))
            items += [(f"Vlanif{s.vlan}", s.ip) for s in p.svifs]
            for iface, ip in items:
                addr = ip.split()[0]
                self.assertNotIn(addr, seen, f"{addr} 同时出现在 {seen.get(addr)} 和 {name}/{iface}")
                seen[addr] = f"{name}/{iface}"

    def test_loopbacks_are_unique_and_host_routes(self):
        lbs = [p.loopback for p in self.plans.values() if p.loopback]
        self.assertEqual(len(lbs), len(set(lbs)))
        for lb in lbs:
            self.assertTrue(lb.endswith("255.255.255.255"))


class TestDhcp(unittest.TestCase):
    def setUp(self):
        self.topo, self.plans = helpers.build()

    def test_pools_land_on_primary_agg(self):
        for area in self.topo.areas:
            primary = area.agg[0]
            self.assertTrue(self.plans[primary].dhcp_pools,
                            f"{primary} 是 {area.name} 的主汇聚，应有 DHCP 池")

    def test_pool_gateway_inside_network(self):
        for name, p in self.plans.items():
            for pool in p.dhcp_pools:
                net = pool.network.rsplit(".", 1)[0]
                self.assertTrue(pool.gateway.startswith(net),
                                f"{name} 的池 {pool.name} 网关不在网段内")


if __name__ == "__main__":
    unittest.main(verbosity=2)
