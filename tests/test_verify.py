"""检查器的有效性验证。

每个用例都故意往规划里注入一种真实故障，断言 verify 能抓到。
没有这组测试，检查器可能一直是「永远返回 0 错误」的摆设。
"""

import unittest

import helpers
import plan as plan_mod
import verify


class TestVerifierCatches(unittest.TestCase):
    def setUp(self):
        self.topo, self.plans = helpers.build()
        self.assertFalse(helpers.errors(verify.run(self.topo, self.plans)),
                         "基线拓扑本身就应该 0 错误")

    def run_verify(self):
        return verify.run(self.topo, self.plans)

    def assertCaught(self, keyword):
        errs = helpers.errors(self.run_verify())
        self.assertTrue(errs, "注入故障后检查器没有报错")
        blob = "\n".join(str(e) for e in errs)
        self.assertIn(keyword, blob, f"报错里没有提到「{keyword}」：\n{blob}")

    # ---- VRRP ----
    def test_same_priority_detected(self):
        area = self.topo.areas[0]
        for dev in area.agg:
            for svi in self.plans[dev].svifs:
                if svi.vrrp:
                    svi.vrrp["priority"] = 120
        self.assertCaught("优先级相同")

    def test_vrid_mismatch_detected(self):
        area = self.topo.areas[0]
        svi = next(s for s in self.plans[area.agg[1]].svifs if s.vrrp)
        svi.vrrp["vrid"] = 999
        self.assertCaught("VRID 不一致")

    # ---- Trunk ----
    def test_trunk_missing_vlan_detected(self):
        area = self.topo.areas[0]
        acc = area.access[0]
        for i in self.plans[acc].ifaces:
            if i.mode == "trunk":
                i.trunk_vlans = [v for v in i.trunk_vlans if v != area.vlans[0]]
                break
        self.assertCaught("没有放行")

    # ---- 地址 ----
    def test_duplicate_ip_detected(self):
        a, b = "CORE1", "CORE2"
        svi_a = self.plans[a].svifs[0]
        svi_b = self.plans[b].svifs[0]
        svi_b.ip = svi_a.ip
        self.assertCaught("已被")

    # ---- OSPF ----
    def test_missing_area0_detected(self):
        for name, p in self.plans.items():
            if p.ospf:
                p.ospf["areas"] = {k: v for k, v in p.ospf["areas"].items() if k != "0.0.0.0"}
                break
        self.assertCaught("骨干区域")

    # ---- ACL ----
    def test_empty_acl_detected(self):
        p = next(p for p in self.plans.values() if p.acls)
        p.acls[0]["rules"] = []
        self.assertCaught("没有任何规则")

    # ---- DHCP ----
    def test_pool_gateway_outside_detected(self):
        p = next(p for p in self.plans.values() if p.dhcp_pools)
        p.dhcp_pools[0].gateway = "192.168.99.1"
        self.assertCaught("不在网段")

    # ---- 渲染 ----
    def test_duplicate_interface_block_detected(self):
        plan_mod.Iface  # 确保类型存在，下面直接塞一个同名不同 IP 的口
        p = self.plans["CORE1"]
        p.ifaces.append(plan_mod.Iface(
            name="XGigabitEthernet0/0/1", mode="route",
            ip="10.99.99.1 255.255.255.0", desc="故意重复"))
        self.assertCaught("出现了 2 次")

    # ---- 边界 ----
    def test_firewall_without_default_route_detected(self):
        self.plans["FW1"].static_routes = [
            r for r in self.plans["FW1"].static_routes
            if not r.startswith("ip route-static 0.0.0.0")
        ]
        self.assertCaught("防火墙没有默认路由")

    def test_firewall_without_return_route_detected(self):
        self.plans["FW1"].static_routes = [
            r for r in self.plans["FW1"].static_routes
            if not r.startswith("ip route-static 10.0.0.0")
        ]
        self.assertCaught("防火墙没有回内网的路由")

    def test_edge_without_return_route_detected(self):
        self.plans["EDGE"].static_routes = [
            r for r in self.plans["EDGE"].static_routes
            if not r.startswith("ip route-static 10.0.0.0")
        ]
        self.assertCaught("出口路由器没有回内网的路由")

    def test_core_without_default_route_detected(self):
        for name in ("CORE1", "CORE2"):
            self.plans[name].static_routes = []
        self.assertCaught("默认路由")


class TestVerifierClean(unittest.TestCase):
    def test_baseline_is_clean(self):
        topo, plans = helpers.build()
        self.assertEqual(helpers.errors(verify.run(topo, plans)), [])
        self.assertEqual([i for i in verify.run(topo, plans) if i.level == "warn"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
