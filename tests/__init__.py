"""把 tests/ 目录本身加进 sys.path，这样 `python -m unittest discover` 能找到 helpers。"""

import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
