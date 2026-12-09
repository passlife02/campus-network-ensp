#!/usr/bin/env bash
# 一次跑完所有静态检查：单测 + 一致性检查 + 配置块重复扫描。
# 用法：bash scripts/check_configs.sh

set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> 1/3 一致性检查"
python -m src.cli verify

echo "==> 2/3 单元测试"
python -m unittest discover -s tests -t . -q

echo "==> 3/3 配置块重复扫描"
dup=0
for f in configs/*.cfg; do
    d=$(grep -E "^(interface |acl number |ip pool |bgp |ospf |firewall zone )" "$f" \
        | sort | uniq -d || true)
    if [ -n "$d" ]; then
        echo "[重复块] $f"
        echo "$d" | sed 's/^/    /'
        dup=1
    fi
done
[ "$dup" -eq 0 ] && echo "全部干净"

echo "==> OK"
