"""campus-network-ensp 命令行入口。

    python -m src.cli generate     # 从 topology.json 生成全部 .cfg
    python -m src.cli verify       # 只做一致性检查，不写文件
    python -m src.cli report       # 输出地址/VLAN/路由规划表（Markdown）
"""

from __future__ import annotations

import argparse
import pathlib
import sys

# 允许 `python -m src.cli` 与 `python src/cli.py` 两种调用方式
_HERE = pathlib.Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import model          # noqa: E402
import plan as plan_mod  # noqa: E402
import render            # noqa: E402
import verify            # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOPO = ROOT / "topology" / "topology.json"
CONFIGS = ROOT / "configs"


def _load():
    topo = model.load(TOPO)
    plans = plan_mod.build(topo)
    return topo, plans


def cmd_verify(_args) -> int:
    topo, plans = _load()
    issues = verify.run(topo, plans)
    errs = [i for i in issues if i.level == "error"]
    warns = [i for i in issues if i.level == "warn"]
    for i in issues:
        print(i)
    print(f"\n检查完成：{len(errs)} 个错误，{len(warns)} 个警告，"
          f"{len(plans)} 台设备")
    return 1 if errs else 0


def cmd_generate(args) -> int:
    topo, plans = _load()
    issues = verify.run(topo, plans)
    errs = [i for i in issues if i.level == "error"]
    if errs and not args.force:
        for i in errs:
            print(i)
        print(f"\n有 {len(errs)} 个错误，已中止生成（加 --force 可强制生成）")
        return 1

    CONFIGS.mkdir(exist_ok=True)
    count = 0
    for name, p in sorted(plans.items()):
        text = render.render_device(p, topo)
        (CONFIGS / f"{name}.cfg").write_text(text, encoding="utf-8")
        count += 1
    # 设备名 → 配置文件 的对照表，eNSP 批量导入时用
    index = CONFIGS / "INDEX.md"
    lines = ["# 配置文件索引", "",
             "| 设备 | 角色 | 型号 | 管理地址 | 配置文件 |", "|---|---|---|---|---|"]
    for name, p in sorted(plans.items()):
        dev = topo.devices[name]
        lines.append(f"| {name} | {dev.role} | {dev.model} | "
                     f"{dev.mgmt_ip} | `{name}.cfg` |")
    index.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"已生成 {count} 份配置到 {CONFIGS}")
    return 0


def cmd_report(_args) -> int:
    topo, plans = _load()
    out: list[str] = []

    out.append("# 地址与 VLAN 规划\n")
    out.append("| VLAN | 名称 | 用途 | 区域 | 网段 | 网关(VRRP) | DHCP |")
    out.append("|---|---|---|---|---|---|---|")
    area_of = {}
    for a in topo.areas:
        for v in a.vlans:
            area_of[v] = a
    for vid in sorted(topo.vlans):
        v = topo.vlans[vid]
        a = area_of.get(vid)
        out.append(f"| {vid} | {v.name} | {v.purpose} | "
                   f"{a.label if a else '—'} | {v.subnet} | {v.gateway} | "
                   f"{'是' if v.dhcp else '静态'} |")

    out.append("\n## 设备管理地址\n")
    out.append("| 设备 | 角色 | 型号 | LoopBack0 | 管理地址 |")
    out.append("|---|---|---|---|---|")
    for name, d in sorted(topo.devices.items()):
        lb = f"10.255.0.{d.loopback}" if d.loopback is not None else "—"
        out.append(f"| {name} | {d.role} | {d.model} | {lb} | {d.mgmt_ip} |")

    out.append("\n## 互联链路\n")
    out.append("| 本端 | 本端接口 | 对端 | 对端接口 | 网段 | 入 OSPF |")
    out.append("|---|---|---|---|---|---|")
    for ic in plans[list(plans)[0]].interconnects if False else []:
        pass
    from plan import Planner  # noqa: E402
    pl = Planner(topo)
    pl.run()
    for ic in pl.interconnects:
        net = ic.get("net")
        out.append(f"| {ic['a']} | {ic.get('if_a','—')} | {ic['b']} | "
                   f"{ic.get('if_b','—')} | {net if net else '—'} | "
                   f"{'是' if ic['area']=='backbone' else '否'} |")

    out.append("\n## OSPF 区域\n")
    out.append("| 区域 | 说明 | OSPF Area | 汇聚 | 接入 | VLAN |")
    out.append("|---|---|---|---|---|---|")
    for a in topo.areas:
        out.append(f"| {a.name} | {a.label} | {a.ospf_area} | "
                   f"{', '.join(a.agg)} | {len(a.access)} 台 | "
                   f"{', '.join(map(str, a.vlans))} |")

    text = "\n".join(out) + "\n"
    dest = ROOT / "docs" / "addressing.md"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    print(text)
    print(f"\n已写入 {dest}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="campus-network-ensp")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="生成全部设备配置")
    g.add_argument("--force", action="store_true", help="有错误也强制生成")
    g.set_defaults(fn=cmd_generate)

    v = sub.add_parser("verify", help="一致性检查")
    v.set_defaults(fn=cmd_verify)

    r = sub.add_parser("report", help="输出规划表")
    r.set_defaults(fn=cmd_report)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
