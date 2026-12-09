"""拓扑加载与校验。"""

import copy
import unittest

import helpers


class TestLoad(unittest.TestCase):
    def test_loads_all_devices_and_areas(self):
        topo, _ = helpers.build()
        self.assertEqual(len(topo.devices), 21)
        self.assertEqual(len(topo.areas), 5)
        self.assertEqual(len(topo.vlans), 13)

    def test_gateway_is_first_usable_ip(self):
        topo, _ = helpers.build()
        for v in topo.vlans.values():
            self.assertEqual(str(v.gateway), str(v.subnet.network_address + 1),
                             f"VLAN {v.id} 的网关不是网段第一个可用地址")

    def test_every_vlan_belongs_to_exactly_one_area(self):
        topo, _ = helpers.build()
        count = {}
        for a in topo.areas:
            for v in a.vlans:
                count[v] = count.get(v, 0) + 1
        for vid in topo.vlans:
            if vid in (99,):        # 管理 VLAN 不进区域
                self.assertNotIn(vid, count)
            else:
                self.assertEqual(count.get(vid), 1, f"VLAN {vid} 归属不唯一")


class TestValidation(unittest.TestCase):
    def setUp(self):
        self.raw = helpers.load_raw()

    def test_duplicate_vlan_rejected(self):
        self.raw["vlans"].append(dict(self.raw["vlans"][0]))
        with self.assertRaises(Exception) as cm:
            helpers.build(self.raw)
        self.assertIn("重复", str(cm.exception))

    def test_duplicate_device_rejected(self):
        self.raw["devices"].append(dict(self.raw["devices"][0]))
        with self.assertRaises(Exception) as cm:
            helpers.build(self.raw)
        self.assertIn("重复", str(cm.exception))

    def test_area_referencing_missing_device_rejected(self):
        self.raw["areas"][0]["access"].append("ACC99")
        with self.assertRaises(Exception) as cm:
            helpers.build(self.raw)
        self.assertIn("不存在的设备", str(cm.exception))

    def test_area_referencing_missing_vlan_rejected(self):
        self.raw["areas"][0]["vlans"].append(4094)
        with self.assertRaises(Exception) as cm:
            helpers.build(self.raw)
        self.assertIn("不存在的 VLAN", str(cm.exception))

    def test_vlan_in_two_areas_rejected(self):
        # 把办公区的 VLAN 10 也塞进教学区
        self.raw["areas"][1]["vlans"].append(10)
        with self.assertRaises(Exception) as cm:
            helpers.build(self.raw)
        self.assertIn("同时属于", str(cm.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
