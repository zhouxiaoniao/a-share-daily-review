#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A股每日收盘复盘 Skill 主入口脚本（兼容 Windows / macOS）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 确保在 Windows 默认 GBK 控制台下输出中文不乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from fetch_market_data import build_demo_payload, collect_market_payload  # noqa: E402
from render_html import render_dashboard_html  # noqa: E402


def _build_summary(payload: dict, html_path: Path) -> dict:
    """提取精炼的客观盘面摘要 JSON，供 DeepSeek/WorkBuddy 读取汇报。"""
    meta = payload["meta"]
    t = payload["turnover"]
    b = payload["breadth"]
    ind = payload["industries"]

    def _fmt_top3(items: list[dict]) -> str:
        return "、".join(f"{x['name']}({x['pct']:+.2f}%)" for x in items[:3]) if items else "暂无"

    l1_1d = (ind.get("L1") or {}).get("periods", {}).get("1d", {})
    l2_1d = (ind.get("L2") or {}).get("periods", {}).get("1d", {})
    idx_map = {x["code"]: x["latest_pct"] for x in payload["indices"]}

    def _fmt_signed(val: float, suffix: str = "") -> str:
        return f"{val:+.2f}{suffix}"

    return {
        "trade_date": meta["trade_date"],
        "generated_at": meta["generated_at"],
        "is_demo": meta["is_demo"],
        "html_path": str(html_path),
        "breadth_days": meta["breadth_days"],
        "limit_days": meta["limit_days"],
        "amount_yi": t["amount_yi"],
        "qoq_diff_yi": t["qoq_diff_yi"],
        "qoq_pct": t["qoq_pct"],
        "qoq_diff_str": _fmt_signed(t["qoq_diff_yi"], " 亿元"),
        "qoq_pct_str": _fmt_signed(t["qoq_pct"], "%"),
        "yoy_date": t["yoy_date"],
        "yoy_diff_yi": t["yoy_diff_yi"],
        "yoy_pct": t["yoy_pct"],
        "yoy_diff_str": _fmt_signed(t["yoy_diff_yi"], " 亿元"),
        "yoy_pct_str": _fmt_signed(t["yoy_pct"], "%"),
        "up_count": b["up_count"],
        "up_pct": b["up_pct"],
        "down_count": b["down_count"],
        "down_pct": b["down_pct"],
        "flat_count": b["flat_count"],
        "zt_count": b["zt_count"],
        "zt_pct": b["zt_pct"],
        "dt_count": b["dt_count"],
        "dt_pct": b["dt_pct"],
        "l1_top3_up": _fmt_top3(l1_1d.get("top_up", [])),
        "l1_top3_down": _fmt_top3(l1_1d.get("top_down", [])),
        "l2_top3_up": _fmt_top3(l2_1d.get("top_up", [])),
        "l2_top3_down": _fmt_top3(l2_1d.get("top_down", [])),
        "sh_pct_str": _fmt_signed(idx_map.get("000001", 0.0), "%"),
        "sz_pct_str": _fmt_signed(idx_map.get("399001", 0.0), "%"),
        "cyb_pct_str": _fmt_signed(idx_map.get("399006", 0.0), "%"),
        "kc50_pct_str": _fmt_signed(idx_map.get("000688", 0.0), "%"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="生成每日 A 股收盘复盘可交互 HTML 看板")
    parser.add_argument("--date", default=None, help="指定交易日 YYYY-MM-DD（默认取最新收盘交易日）")
    parser.add_argument("--backfill", action="store_true", help="补齐近一年历史涨跌与涨跌停数据")
    parser.add_argument(
        "--only-trading-day",
        action="store_true",
        help="严格校验北京时间今日是否为A股开盘日，若为周末或法定节假日休市则静默跳过",
    )
    parser.add_argument("--output-dir", default=None, help="指定 HTML 输出目录（默认在技能目录 output/ 下）")
    parser.add_argument(
        "--demo-dry-run",
        action="store_true",
        help="离线调试专用：生成带明确模拟标识的演示页面用于校验前端排版",
    )
    args = parser.parse_args()

    out_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else (SKILL_ROOT / "output")
    cache_dir = SKILL_ROOT / "cache"
    assets_dir = SKILL_ROOT / "assets"

    if args.demo_dry_run:
        payload = build_demo_payload(args.date)
        suffix = "_DEMO"
    else:
        payload = collect_market_payload(
            cache_dir=cache_dir,
            target_date_arg=args.date,
            backfill=args.backfill,
            only_trading_day=args.only_trading_day,
        )
        if payload.get("skipped"):
            print(f"SKIPPED_NON_TRADING_DAY={payload.get('reason')}")
            return 0
        suffix = ""

    trade_date = payload["meta"]["trade_date"]
    html_path = out_dir / f"A股每日复盘_{trade_date}{suffix}.html"
    summary_path = out_dir / f"summary_{trade_date}{suffix}.json"

    render_dashboard_html(payload=payload, output_path=html_path, assets_dir=assets_dir)
    summary = _build_summary(payload=payload, html_path=html_path)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"HTML_PATH={html_path}")
    print(f"SUMMARY_PATH={summary_path}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
