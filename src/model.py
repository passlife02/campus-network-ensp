"""拓扑数据模型与加载（仅标准库）。

设计说明：整份网络只在一处声明（topology/topology.json），
21 台设备的配置全部由 plan.py 推导出来。手写 21 份配置的问题是
改一个 VLAN 要改 21 个文件，而且必然改漏——这里把「改漏」变成不可能。
"""

from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass, field
from typing import Any


class TopologyError(ValueError):
    """拓扑声明本身有错（不是配置生成错），抛出时直接指出哪一条。"""


@dataclass
class Vlan:
    id: int
    name: str
    subnet: ipaddress.IPv4Network
    purpose: str
    dhcp: bool = True
    net: str = "internal"
    wlan: bool = False

    @property
    def gateway(self) -> ipaddress.IPv4Address:
        """网关取 .1（VRRP 虚地址），真实接口取 .2 / .3。"""
        return self.subnet[1]

    @property
    def vrrp_vrid(self) -> int:
        return self.id


@dataclass
class Device:
    name: str
    role: str
    model: str
    mgmt: int
    loopback: int | None = None

    @property
    def is_l3(self) -> bool:
        return self.role in ("core", "agg", "edge", "fw", "ac")

    @property
    def mgmt_ip(self) -> str:
        return f"10.99.0.{self.mgmt}"


@dataclass
class Area:
    name: str
    label: str
    ospf_area: str
    agg: list[str]
    access: list[str]
    vlans: list[int]
    vrrp_base: int

    def vrid(self, vlan_id: int) -> int:
        """VRID 直接用 VLAN ID。

        早先用 vrrp_base + index*10，但 AGG3/AGG4 同时承载教学区和宿舍区，
        两个区域各自从 base 起算会撞号（VLAN21 与 VLAN30 都是 40）。
        VLAN 在园区内唯一，直接拿来当 VRID 既不冲突也好记。
        """
        return vlan_id


@dataclass
class Link:
    """一条逻辑链路。kind:
      trunk   - 二层 Trunk 互联（放行 vlans）
      access  - 接终端
      route   - 三层直连（两端各一个 /30 地址）
      eth     - Eth-Trunk 成员
    """
    a: str
    a_port: str
    b: str
    b_port: str
    kind: str
    vlans: list[int] = field(default_factory=list)
    subnet: ipaddress.IPv4Network | None = None
    trunk_id: int | None = None
    desc: str = ""
    area: str = "backbone"


@dataclass
class Topology:
    raw: dict[str, Any]
    vlans: dict[int, Vlan]
    devices: dict[str, Device]
    areas: list[Area]

    def vlan(self, vid: int) -> Vlan:
        try:
            return self.vlans[vid]
        except KeyError:
            raise TopologyError(f"VLAN {vid} 在 areas/vlans 里被引用但没有定义") from None

    def device(self, name: str) -> Device:
        try:
            return self.devices[name]
        except KeyError:
            raise TopologyError(f"设备 {name} 未在 devices 里定义") from None

    def devices_by_role(self, role: str) -> list[Device]:
        return [d for d in self.devices.values() if d.role == role]


def load(path: str) -> Topology:
    """从 JSON 文件加载；校验逻辑都在 from_dict 里。"""
    with open(path, encoding="utf-8") as f:
        return from_dict(json.load(f))


def from_dict(raw: dict) -> Topology:
    """从已解析的 dict 构建拓扑，便于测试时直接改字段再构造。"""
    vlans: dict[int, Vlan] = {}
    for item in raw["vlans"]:
        vid = int(item["id"])
        if vid in vlans:
            raise TopologyError(f"VLAN {vid} 重复定义")
        vlans[vid] = Vlan(
            id=vid,
            name=item["name"],
            subnet=ipaddress.ip_network(item["subnet"]),
            purpose=item.get("purpose", ""),
            dhcp=bool(item.get("dhcp", True)),
            net=item.get("net", "internal"),
            wlan=bool(item.get("wlan", False)),
        )

    devices: dict[str, Device] = {}
    for item in raw["devices"]:
        name = item["name"]
        if name in devices:
            raise TopologyError(f"设备 {name} 重复定义")
        devices[name] = Device(
            name=name,
            role=item["role"],
            model=item["model"],
            mgmt=int(item["mgmt"]),
            loopback=item.get("loopback"),
        )

    areas: list[Area] = []
    for item in raw["areas"]:
        area = Area(
            name=item["name"],
            label=item["label"],
            ospf_area=item["ospf_area"],
            agg=list(item["agg"]),
            access=list(item["access"]),
            vlans=[int(v) for v in item["vlans"]],
            vrrp_base=int(item["vrrp_base"]),
        )
        for n in area.agg + area.access:
            if n not in devices:
                raise TopologyError(f"区域 {area.name} 引用了不存在的设备 {n}")
        for v in area.vlans:
            if v not in vlans:
                raise TopologyError(f"区域 {area.name} 引用了不存在的 VLAN {v}")
        areas.append(area)

    # 每个 VLAN 必须且只能属于一个区域
    seen: dict[int, str] = {}
    for area in areas:
        for v in area.vlans:
            if v in seen:
                raise TopologyError(
                    f"VLAN {v} 同时属于 {seen[v]} 和 {area.name}，网关会出现两个"
                )
            seen[v] = area.name

    # eNSP 里做不了的部分提前挡掉
    for v in vlans.values():
        if v.id < 1 or v.id > 4094:
            raise TopologyError(f"VLAN {v.id} 超出 1-4094")

    return Topology(raw=raw, vlans=vlans, devices=devices, areas=areas)
