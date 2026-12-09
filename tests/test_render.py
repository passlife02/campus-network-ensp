"""配置渲染：语法形态、块完整性、VLAN 完整性。"""

import re
import unittest

import helpers
import render


class TestRenderShape(unittest.TestCase):
    def setUp(self):
        self.topo, self.plans = helpers.build()

    def test_no_duplicate_blocks(self):
        for name, p in self.plans.items():
            text = render.render_device(p, self.topo)
            heads = [l.strip() for l in text.splitlines()
                     if l.startswith(("interface ", "acl number ", "ip pool ", "bgp ", "ospf "))]
            dup = {h for h in heads if heads.count(h) > 1}
            self.assertFalse(dup, f"{name} 有重复块 {dup}")

    def test_every_device_ends_with_return(self):
        for name, p in self.plans.items():
            text = render.render_device(p, self.topo)
            self.assertTrue(text.rstrip().endswith("return"), f"{name} 没有以 return 结尾")

    def test_sysname_matches_device(self):
        for name, p in self.plans.items():
            text = render.render_device(p, self.topo)
            self.assertIn(f"sysname {name}", text)

    def test_no_cidr_in_config(self):
        """华为 VRP 只认「地址 + 反掩码」，写成 /24 会被整行丢弃。"""
        for name, p in self.plans.items():
            text = render.render_device(p, self.topo)
            bad = re.findall(r"\b\d+\.\d+\.\d+\.\d+/\d{1,2}\b", text)
            self.assertFalse(bad, f"{name} 里出现 CIDR 写法 {bad}")

    def test_no_tabs_and_no_trailing_space(self):
        for name, p in self.plans.items():
            for line in render.render_device(p, self.topo).splitlines():
                self.assertNotIn("\t", line, f"{name} 有制表符")
                self.assertEqual(line, line.rstrip(), f"{name} 有行尾空格")


class TestVlanCompleteness(unittest.TestCase):
    def setUp(self):
        self.topo, self.plans = helpers.build()

    def test_vlan_batch_covers_all_used_vlans(self):
        for name, p in self.plans.items():
            text = render.render_device(p, self.topo)
            m = re.search(r"^vlan batch (.+)$", text, re.M)
            declared = set(int(x) for x in m.group(1).split()) if m else set()
            used = {i.vlan for i in p.ifaces if i.mode == "access" and i.vlan}
            used |= {s.vlan for s in p.svifs}
            used |= {v for i in p.ifaces for v in (i.trunk_vlans or [])}
            missing = used - declared
            self.assertFalse(missing, f"{name} 的 vlan batch 少了 {sorted(missing)}")

    def test_trunk_allows_downstream_vlans(self):
        for area in self.topo.areas:
            for acc in area.access:
                allowed = set()
                for i in self.plans[acc].ifaces:
                    if i.mode == "trunk":
                        allowed |= set(i.trunk_vlans or [])
                self.assertTrue(set(area.vlans) <= allowed,
                                f"{acc} 的上行没放行 {sorted(set(area.vlans) - allowed)}")


class TestAclRender(unittest.TestCase):
    def setUp(self):
        self.topo, self.plans = helpers.build()

    def test_basic_acl_has_no_destination(self):
        """基本 ACL（2000-2999）只能匹配源，写 destination 是语法错。"""
        for name, p in self.plans.items():
            text = render.render_device(p, self.topo)
            cur = None
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("acl number "):
                    cur = int(s.split()[-1])
                elif s.startswith("rule ") and cur and 2000 <= cur <= 2999:
                    self.assertNotIn("destination", s,
                                     f"{name} 的基本 ACL {cur} 里出现 destination")

    def test_rule_ids_ascend(self):
        for name, p in self.plans.items():
            text = render.render_device(p, self.topo)
            cur, last = None, 0
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("acl number "):
                    cur, last = int(s.split()[-1]), 0
                elif s.startswith("rule ") and cur:
                    rid = int(s.split()[1])
                    self.assertGreater(rid, last, f"{name} ACL {cur} 规则号没有递增")
                    last = rid


class TestOspfCost(unittest.TestCase):
    """topology.json 的 ospf.cost 必须体现在渲染结果里。

    这三个数字不是随手写的：互联段便宜、业务 VLAN 贵，
    跨区流量因此会优先走骨干，而不是绕行别人的业务 Vlanif。
    """

    def setUp(self):
        self.topo, self.plans = helpers.build()

    def test_backbone_interconnect_costs_10(self):
        for name, p in self.plans.items():
            if not p.ospf:
                continue
            text = render.render_device(p, self.topo)
            self.assertIn("ospf cost 10", text, f"{name} 的骨干互联口没有下发 cost")

    def test_business_svi_costs_100(self):
        # AGG3 同时是教学区(20/21/22)与宿舍区(30/31)的 ABR，5 个业务 SVI
        text = render.render_device(self.plans["AGG3"], self.topo)
        self.assertEqual(text.count("ospf cost 100"), 5,
                         "AGG3 的业务 SVI 数量或 cost 不对")

    def test_mgmt_svi_has_no_cost(self):
        text = render.render_device(self.plans["CORE1"], self.topo)
        seg = text.split("interface Vlanif99")[1].split("#")[0]
        self.assertNotIn("ospf cost", seg,
                         "管理 VLAN 不进 OSPF，不该有 ospf cost")

    def test_non_ospf_device_has_no_cost(self):
        text = render.render_device(self.plans["EDGE"], self.topo)
        self.assertNotIn("ospf cost", text, "出口路由器不跑 OSPF")


if __name__ == "__main__":
    unittest.main(verbosity=2)
