"""测试公用工具：统一从 src/ 导入，并构造一个最小可跑的拓扑。"""

from __future__ import annotations

import copy
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import model      # noqa: E402
import plan       # noqa: E402
import render     # noqa: E402
import verify     # noqa: E402

TOPOLOGY = ROOT / "topology" / "topology.json"
CONFIGS = ROOT / "configs"


def load_raw() -> dict:
    return json.loads(TOPOLOGY.read_text(encoding="utf-8"))


def build(raw: dict | None = None):
    """从 dict 直接建拓扑 + 规划，不必落盘。"""
    if raw is None:
        raw = load_raw()
    topo = model.from_dict(copy.deepcopy(raw))
    plans = plan.build(topo)
    return topo, plans


def errors(issues):
    return [i for i in issues if i.level == "error"]
