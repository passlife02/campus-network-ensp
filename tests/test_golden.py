"""黄金文件：configs/ 里提交的配置必须能由源码原样复现。

这条测试拦住「手改了 .cfg 但忘了改代码」——下一次重新生成就会覆盖手改内容，
线上跑的和仓库里看到的不是一回事。
"""

import unittest

import helpers
import render


class TestGoldenConfigs(unittest.TestCase):
    def test_repo_configs_match_source(self):
        topo, plans = helpers.build()
        missing = []
        for name, p in plans.items():
            f = helpers.CONFIGS / f"{name}.cfg"
            if not f.exists():
                missing.append(f"{name}.cfg")
                continue
            expect = render.render_device(p, topo)
            actual = f.read_text(encoding="utf-8")
            self.assertEqual(actual, expect,
                             f"{f.name} 与源码生成结果不一致，请重跑 "
                             f"`python -m src.cli generate`")
        self.assertFalse(missing, f"缺少配置文件：{missing}")

    def test_no_extra_cfg_files(self):
        _, plans = helpers.build()
        on_disk = {p.name for p in helpers.CONFIGS.glob("*.cfg")}
        self.assertEqual(on_disk, {f"{n}.cfg" for n in plans},
                         "configs/ 里有源码不认识的 .cfg")


if __name__ == "__main__":
    unittest.main(verbosity=2)
