#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A股每日收盘复盘专业交易终端渲染器（融合大盘云图 Treemap + KPL 情绪双轴共振）。

离线自包含单文件输出：
1. 若 assets/echarts.min.js 存在则直接内联至 HTML，无外网也可直接打开；
2. 默认采用专业大A深色看盘终端风格，支持一键切换亮白汇报/打印模式；
3. 左侧边栏实时速览指数与市场宽度；右侧依次为【一二级行业热力云图】【量能与情绪双轴共振】
   【一级/二级行业前十独立榜单】【8大核心指数近一年日K交互看板】。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _load_echarts_script_tag(assets_dir: Path) -> str:
    """加载 ECharts 脚本标签：优先内联本地文件实现 100% 离线可用，否则回退多源 CDN。"""
    local_js = assets_dir / "echarts.min.js"
    if local_js.exists() and local_js.stat().st_size > 100_000:
        content = local_js.read_text(encoding="utf-8")
        return f"<script>\n{content}\n</script>"

    return """
<script src="https://registry.npmmirror.com/echarts/5.5.1/files/dist/echarts.min.js"></script>
<script>
if (typeof echarts === 'undefined') {
  document.write('<script src="https://cdn.staticfile.net/echarts/5.5.0/echarts.min.js"><\\/script>');
}
</script>
<script>
if (typeof echarts === 'undefined') {
  document.write('<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js"><\\/script>');
}
</script>
""".strip()


def render_dashboard_html(payload: dict[str, Any], output_path: Path, assets_dir: Path) -> Path:
    """将复盘 JSON 数据渲染成自包含大A专业复盘终端单文件 HTML。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data_json = json.dumps(payload, ensure_ascii=False)
    echarts_loader = _load_echarts_script_tag(assets_dir)

    meta = payload["meta"]
    is_demo = bool(meta.get("is_demo"))
    demo_banner = (
        '<div class="demo-banner">⚠️ 当前页面为【前端排版演示模拟数据】，仅用于离线界面校验，正式复盘请运行真实抓取模式。</div>'
        if is_demo
        else ""
    )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>A股收盘复盘终端 · {meta["trade_date"]}</title>
{echarts_loader}
<style>
  :root {{
    --bg: #0f1419;
    --sidebar: #0d1117;
    --card: #161b22;
    --card-inner: #0f1419;
    --text: #e6edf3;
    --muted: #8b949e;
    --border: #262f3f;
    --accent: #3b82f6;
    --accent-soft: rgba(59, 130, 246, 0.14);
    --up: #ef4444;
    --up-bg: rgba(239, 68, 68, 0.14);
    --down: #22c55e;
    --down-bg: rgba(34, 197, 94, 0.14);
    --flat: #64748b;
    --shadow: 0 6px 24px rgba(0, 0, 0, 0.32);
  }}
  body.light {{
    --bg: #f1f5f9;
    --sidebar: #ffffff;
    --card: #ffffff;
    --card-inner: #f8fafc;
    --text: #0f172a;
    --muted: #64748b;
    --border: #e2e8f0;
    --accent: #2563eb;
    --accent-soft: rgba(37, 99, 235, 0.1);
    --up: #dc2626;
    --up-bg: rgba(220, 38, 38, 0.08);
    --down: #16a34a;
    --down-bg: rgba(22, 163, 74, 0.08);
    --flat: #94a3b8;
    --shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html {{ scroll-behavior: smooth; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
    transition: background 0.2s, color 0.2s;
  }}
  .demo-banner {{
    background: #b91c1c;
    color: #fff;
    text-align: center;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 600;
    position: sticky;
    top: 0;
    z-index: 200;
  }}
  .app-shell {{
    display: flex;
    min-height: 100vh;
  }}
  /* 左侧固定专业看盘侧边栏 */
  aside.sidebar {{
    width: 280px;
    flex-shrink: 0;
    background: var(--sidebar);
    border-right: 1px solid var(--border);
    padding: 16px;
    position: sticky;
    top: 0;
    height: 100vh;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .side-brand {{
    padding-bottom: 12px;
    border-bottom: 1px solid var(--border);
  }}
  .side-brand h1 {{
    font-size: 17px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
  }}
  .badge {{
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--accent-soft);
    color: var(--accent);
    white-space: nowrap;
  }}
  .side-meta {{
    font-size: 11.5px;
    color: var(--muted);
    margin-top: 4px;
  }}
  .side-box {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px;
  }}
  .side-box-title {{
    font-size: 12px;
    color: var(--muted);
    font-weight: 600;
    margin-bottom: 8px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .side-amt {{
    font-size: 21px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    margin-bottom: 4px;
  }}
  .side-sub {{
    font-size: 11.5px;
    color: var(--muted);
    display: flex;
    flex-direction: column;
    gap: 2px;
  }}
  .progress-bar {{
    display: flex;
    height: 7px;
    border-radius: 999px;
    overflow: hidden;
    margin: 6px 0;
    background: var(--border);
  }}
  .side-stat-row {{
    display: flex;
    justify-content: space-between;
    font-size: 12px;
    font-variant-numeric: tabular-nums;
  }}
  .side-idx-list {{
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .side-idx-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 8px;
    border-radius: 7px;
    cursor: pointer;
    border: 1px solid transparent;
    background: transparent;
    color: var(--text);
    width: 100%;
    text-align: left;
    font-size: 12.5px;
    transition: background 0.15s, border-color 0.15s;
  }}
  .side-idx-row:hover {{
    background: var(--card-inner);
    border-color: var(--border);
  }}
  .side-idx-left {{
    display: flex;
    flex-direction: column;
  }}
  .side-idx-left span:last-child {{
    font-size: 10.5px;
    color: var(--muted);
  }}
  .side-idx-right {{
    text-align: right;
    font-variant-numeric: tabular-nums;
  }}
  .side-idx-right .pt {{ font-weight: 600; font-size: 12.5px; }}
  .side-idx-right .chg {{ font-weight: 700; font-size: 11.5px; }}
  .side-nav {{
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .side-nav a {{
    display: block;
    padding: 7px 10px;
    border-radius: 7px;
    color: var(--muted);
    text-decoration: none;
    font-size: 12.5px;
    font-weight: 500;
    border-left: 2px solid transparent;
    transition: all 0.15s;
  }}
  .side-nav a:hover {{
    color: var(--text);
    background: var(--card);
    border-left-color: var(--accent);
  }}
  /* 右侧主工作台 */
  main.workspace {{
    flex: 1;
    min-width: 0;
    padding: 18px 22px 48px;
  }}
  .topbar {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 16px;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px 18px;
    box-shadow: var(--shadow);
  }}
  .temp-pill {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    font-weight: 600;
  }}
  .temp-tag {{
    padding: 3px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 700;
  }}
  .actions {{
    display: flex;
    gap: 8px;
    align-items: center;
  }}
  button.btn {{
    border: 1px solid var(--border);
    background: var(--card-inner);
    color: var(--text);
    padding: 6px 12px;
    border-radius: 7px;
    font-size: 12.5px;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.15s;
  }}
  button.btn:hover {{
    border-color: var(--accent);
    color: var(--accent);
  }}
  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
    box-shadow: var(--shadow);
    margin-bottom: 18px;
    min-width: 0;
    overflow: hidden;
  }}
  .section-head {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    margin-bottom: 12px;
  }}
  .section-title {{
    font-size: 16px;
    font-weight: 700;
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .section-note {{
    font-size: 12px;
    color: var(--muted);
    font-weight: 400;
  }}
  .tab-group {{
    display: inline-flex;
    background: var(--card-inner);
    padding: 3px;
    border-radius: 8px;
    border: 1px solid var(--border);
    gap: 2px;
  }}
  .tab-btn {{
    border: none;
    background: transparent;
    color: var(--muted);
    padding: 5px 12px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s;
  }}
  .tab-btn.active {{
    background: var(--accent);
    color: #fff;
  }}
  .up {{ color: var(--up); }}
  .down {{ color: var(--down); }}
  .heatmap-box {{
    width: 100%;
    height: 520px;
  }}
  .heat-legend {{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 6px;
    font-size: 11px;
    color: var(--muted);
    margin-top: 8px;
  }}
  .heat-grad {{
    width: 180px;
    height: 10px;
    border-radius: 4px;
    background: linear-gradient(90deg, #1ad642 0%, #287e4c 30%, #484f5c 50%, #8c484c 70%, #ff1e22 100%);
  }}
  .chart-box {{
    width: 100%;
    height: 340px;
  }}
  .charts-2col {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
    margin-bottom: 18px;
  }}
  .charts-2col .card {{ margin-bottom: 0; }}
  .sector-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 18px;
    margin-top: 8px;
  }}
  .sector-grid > div {{ min-width: 0; }}
  .sector-col-title {{
    font-size: 13.5px;
    font-weight: 700;
    margin-bottom: 8px;
    padding: 6px 10px;
    border-radius: 7px;
  }}
  .sector-col-title.up-title {{ background: var(--up-bg); color: var(--up); }}
  .sector-col-title.down-title {{ background: var(--down-bg); color: var(--down); }}
  table.rank-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
  }}
  table.rank-table th, table.rank-table td {{
    padding: 7px 8px;
    border-bottom: 1px solid var(--border);
    text-align: left;
  }}
  table.rank-table th {{
    color: var(--muted);
    font-weight: 600;
    font-size: 11.5px;
  }}
  table.rank-table tr:hover {{
    background: rgba(139, 148, 158, 0.08);
  }}
  .num-right {{
    text-align: right !important;
    font-variant-numeric: tabular-nums;
    font-weight: 600;
  }}
  .idx-pills {{
    display: grid;
    grid-template-columns: repeat(8, 1fr);
    gap: 8px;
    margin-bottom: 14px;
  }}
  .idx-pill {{
    border: 1px solid var(--border);
    background: var(--card-inner);
    color: var(--text);
    border-radius: 9px;
    padding: 9px 10px;
    cursor: pointer;
    transition: all 0.15s;
    text-align: left;
  }}
  .idx-pill:hover {{ border-color: var(--accent); }}
  .idx-pill.active {{
    border-color: var(--accent);
    background: var(--accent-soft);
    box-shadow: inset 0 0 0 1px var(--accent);
  }}
  .idx-pill .idx-name {{ font-size: 12.5px; font-weight: 700; color: var(--text); }}
  .idx-pill .idx-code {{ font-size: 11px; color: var(--muted); }}
  .idx-pill .idx-price {{ font-size: 14.5px; font-weight: 700; margin-top: 3px; font-variant-numeric: tabular-nums; color: var(--text); }}
  .idx-pill .idx-chg {{ font-size: 11.5px; font-weight: 600; }}
  .kline-box {{ width: 100%; height: 440px; }}
  footer.disclaimer {{
    text-align: center;
    font-size: 12px;
    color: var(--muted);
    margin-top: 20px;
  }}
  @media (max-width: 1280px) {{
    .idx-pills {{ grid-template-columns: repeat(4, 1fr); }}
  }}
  @media (max-width: 1040px) {{
    .app-shell {{ flex-direction: column; }}
    aside.sidebar {{ width: 100%; height: auto; position: static; border-right: none; border-bottom: 1px solid var(--border); }}
    .side-idx-list {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px; }}
    .charts-2col, .sector-grid {{ grid-template-columns: 1fr; }}
  }}
  @media (max-width: 640px) {{
    .idx-pills {{ grid-template-columns: repeat(2, 1fr); }}
    main.workspace {{ padding: 12px 12px 36px; }}
    .heatmap-box {{ height: 420px; }}
  }}
</style>
</head>
<body>
{demo_banner}
<div class="app-shell">
  <!-- 左侧专业看盘侧边栏 -->
  <aside class="sidebar">
    <div class="side-brand">
      <h1>大A复盘终端 <span class="badge" id="tradeDateBadge">--</span></h1>
      <div class="side-meta" id="metaLine">生成时间：--</div>
    </div>

    <div class="side-box">
      <div class="side-box-title"><span>两市成交额</span><span>沪深合计</span></div>
      <div class="side-amt" id="kpiAmount">--</div>
      <div class="side-sub">
        <span id="kpiQoQ">较上日：--</span>
        <span id="kpiYoY">较去年同期：--</span>
      </div>
    </div>

    <div class="side-box">
      <div class="side-box-title"><span>全市场涨跌分布</span><span id="kpiTotalStocks">--</span></div>
      <div class="side-stat-row">
        <span class="up" id="sideUpText">涨 --</span>
        <span style="color:var(--muted);" id="sideFlatText">平 --</span>
        <span class="down" id="sideDownText">跌 --</span>
      </div>
      <div class="progress-bar" id="breadthBar"></div>
      <div class="side-box-title" style="margin-top:8px;margin-bottom:4px;"><span>涨跌停情绪</span><span id="kpiZbInfo">炸板 --</span></div>
      <div class="side-stat-row">
        <span class="up" id="sideZtText">涨停 --</span>
        <span class="down" id="sideDtText">跌停 --</span>
      </div>
      <div class="progress-bar" id="limitBar"></div>
    </div>

    <div class="side-box">
      <div class="side-box-title"><span>核心指数看盘</span><span>点击跳K线</span></div>
      <div class="side-idx-list" id="sideIdxList"></div>
    </div>

    <nav class="side-nav">
      <a href="#sec-heatmap">01. 市场热力云图（一二级）</a>
      <a href="#sec-resonance">02. 量价与情绪周期共振</a>
      <a href="#sec-l1">03. 一级行业前十榜单</a>
      <a href="#sec-l2">04. 二级行业前十榜单</a>
      <a href="#sec-kline">05. 核心指数近一年日K</a>
    </nav>
  </aside>

  <!-- 右侧主工作区 -->
  <main class="workspace">
    <div class="topbar">
      <div class="temp-pill">
        <span>盘面广度温度计：</span>
        <span class="temp-tag" id="tempTag">--</span>
        <span style="font-size:12px;color:var(--muted);font-weight:400;" id="tempNote">--</span>
      </div>
      <div class="actions">
        <button class="btn" id="themeBtn" onclick="toggleTheme()">☀️ 切换亮白模式</button>
        <button class="btn" onclick="window.print()">🖨️ 打印 / 导出PDF</button>
      </div>
    </div>

    <!-- 01. 一级套二级大盘热力云图 -->
    <section class="card" id="sec-heatmap">
      <div class="section-head">
        <div class="section-title">
          01. 大A行业热力云图（一级嵌套二级板块）
          <span class="section-note">方块面积=流通市值权重 · 点击一级大框可钻取下属二级行业</span>
        </div>
        <div class="tab-group" id="heatTabs">
          <button class="tab-btn active" onclick="switchHeatPeriod('1d', this)">当日</button>
          <button class="tab-btn" onclick="switchHeatPeriod('1w', this)">近一周 (5日)</button>
          <button class="tab-btn" onclick="switchHeatPeriod('1m', this)">近一个月 (20日)</button>
        </div>
      </div>
      <div id="chartHeatmap" class="heatmap-box"></div>
      <div class="heat-legend">
        <span id="heatMinLabel">-5%</span>
        <div class="heat-grad"></div>
        <span id="heatMaxLabel">+5%</span>
      </div>
    </section>

    <!-- 02. 量价与情绪双轴共振 -->
    <section class="card" id="sec-resonance">
      <div class="section-head">
        <div class="section-title">
          02A. 近一年沪深两市成交量能与上证指数共振
          <span class="section-note">左轴：两市成交额/量（带MA20均线） · 右轴虚线：上证指数走势</span>
        </div>
        <div class="tab-group">
          <button class="tab-btn active" onclick="switchTurnoverMode('amount', this)">成交额（亿元）</button>
          <button class="tab-btn" onclick="switchTurnoverMode('volume', this)">成交量（亿手）</button>
        </div>
      </div>
      <div id="chartTurnover" class="chart-box"></div>
    </section>

    <section class="charts-2col">
      <div class="card">
        <div class="section-head">
          <div class="section-title">
            02B. 市场广度：近一年上涨 / 下跌公司数量
            <span class="section-note" id="breadthDaysNote"></span>
          </div>
        </div>
        <div id="chartBreadth" class="chart-box"></div>
      </div>

      <div class="card">
        <div class="section-head">
          <div class="section-title">
            02C. 打板情绪：近一年涨停 / 跌停公司数量
            <span class="section-note" id="limitDaysNote"></span>
          </div>
        </div>
        <div id="chartLimit" class="chart-box"></div>
      </div>
    </section>

    <!-- 03. 一级行业前十独立榜单 -->
    <section class="card" id="sec-l1">
      <div class="section-head">
        <div class="section-title">
          03. 一级行业板块涨跌前十（申万一级）
          <span class="section-note" id="l1CountNote"></span>
        </div>
        <div class="tab-group" id="l1Tabs">
          <button class="tab-btn active" onclick="renderIndustrySection('L1', '1d', this)">当日</button>
          <button class="tab-btn" onclick="renderIndustrySection('L1', '1w', this)">近一周 (5日)</button>
          <button class="tab-btn" onclick="renderIndustrySection('L1', '1m', this)">近一个月 (20日)</button>
        </div>
      </div>
      <div class="sector-grid">
        <div>
          <div class="sector-col-title up-title">📈 一级行业 · 涨幅前十</div>
          <div id="chartL1Up" style="height:260px;"></div>
          <table class="rank-table" id="tableL1Up"></table>
        </div>
        <div>
          <div class="sector-col-title down-title">📉 一级行业 · 跌幅前十</div>
          <div id="chartL1Down" style="height:260px;"></div>
          <table class="rank-table" id="tableL1Down"></table>
        </div>
      </div>
    </section>

    <!-- 04. 二级行业前十独立榜单 -->
    <section class="card" id="sec-l2">
      <div class="section-head">
        <div class="section-title">
          04. 二级行业板块涨跌前十（申万二级）
          <span class="section-note" id="l2CountNote"></span>
        </div>
        <div class="tab-group" id="l2Tabs">
          <button class="tab-btn active" onclick="renderIndustrySection('L2', '1d', this)">当日</button>
          <button class="tab-btn" onclick="renderIndustrySection('L2', '1w', this)">近一周 (5日)</button>
          <button class="tab-btn" onclick="renderIndustrySection('L2', '1m', this)">近一个月 (20日)</button>
        </div>
      </div>
      <div class="sector-grid">
        <div>
          <div class="sector-col-title up-title">📈 二级行业 · 涨幅前十</div>
          <div id="chartL2Up" style="height:260px;"></div>
          <table class="rank-table" id="tableL2Up"></table>
        </div>
        <div>
          <div class="sector-col-title down-title">📉 二级行业 · 跌幅前十</div>
          <div id="chartL2Down" style="height:260px;"></div>
          <table class="rank-table" id="tableL2Down"></table>
        </div>
      </div>
    </section>

    <!-- 05. 8 大核心指数近一年日 K 线交易面板 -->
    <section class="card" id="sec-kline">
      <div class="section-head">
        <div class="section-title">
          05. 核心指数近一年日K线（8大宽基切换与风格对比）
        </div>
        <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
          <div class="tab-group" id="idxRangeTabs">
            <button class="tab-btn" onclick="setKlineRange(22, this)">近1月</button>
            <button class="tab-btn" onclick="setKlineRange(65, this)">近3月</button>
            <button class="tab-btn" onclick="setKlineRange(125, this)">近半年</button>
            <button class="tab-btn active" onclick="setKlineRange(999, this)">近1年</button>
          </div>
          <div class="tab-group" id="idxModeTabs">
            <button class="tab-btn active" onclick="switchIdxView('kline', this)">单指数日K</button>
            <button class="tab-btn" onclick="switchIdxView('compare', this)">8指数年度对比</button>
          </div>
        </div>
      </div>
      <div class="idx-pills" id="idxPills"></div>
      <div id="chartKline" class="kline-box"></div>
    </section>

    <footer class="disclaimer">
      免责声明：本页面数据来源于公开市场行情接口聚合整理，仅用于内部复盘与投研辅助参考，不构成任何证券买卖建议或收益承诺。
    </footer>
  </main>
</div>

<script>
const REPORT_DATA = {data_json};
let isDark = true;
let turnoverMode = 'amount';
let heatPeriod = '1d';
let currentIdxCode = REPORT_DATA.indices[0]?.code || '000001';
let klineRangeDays = 999;
let idxViewMode = 'kline';
let currentIndPeriod = {{ L1: '1d', L2: '1d' }};
const charts = {{}};

function getColors() {{
  return isDark
    ? {{ text: '#e6edf3', muted: '#8b949e', grid: '#222b3a', up: '#ef4444', down: '#22c55e', accent: '#3b82f6', idxLine: '#f59e0b', bg: '#161b22' }}
    : {{ text: '#0f172a', muted: '#64748b', grid: '#e2e8f0', up: '#dc2626', down: '#16a34a', accent: '#2563eb', idxLine: '#d97706', bg: '#ffffff' }};
}}

function ensureChart(id) {{
  if (!charts[id]) {{
    charts[id] = echarts.init(document.getElementById(id));
  }}
  return charts[id];
}}

function fmtSigned(val, unit = '') {{
  const n = Number(val || 0);
  const sign = n > 0 ? '+' : '';
  return `${{sign}}${{n.toLocaleString('zh-CN', {{ maximumFractionDigits: 2 }})}}${{unit}}`;
}}

function clsByVal(val) {{
  return Number(val) > 0 ? 'up' : (Number(val) < 0 ? 'down' : '');
}}

function toggleTheme() {{
  isDark = !isDark;
  document.body.classList.toggle('light', !isDark);
  document.getElementById('themeBtn').textContent = isDark ? '☀️ 切换亮白模式' : '🌙 切换暗夜模式';
  renderAllCharts();
}}

// 计算专业股市热力色（借鉴 a-share-heatmap 经典色阶插值）
function calcHeatColor(pct, maxAbs) {{
  const v = Number(pct || 0);
  const stops = isDark
    ? {{ flat: [72, 79, 92], posS: [140, 62, 66], posH: [240, 42, 46], negS: [38, 122, 74], negH: [24, 198, 72] }}
    : {{ flat: [120, 132, 148], posS: [195, 86, 88], posH: [235, 38, 44], negS: [52, 152, 102], negH: [22, 188, 78] }};
  const ratio = Math.min(1, Math.abs(v) / maxAbs);
  if (Math.abs(v) < 0.05) return `rgb(${{stops.flat.join(',')}})`;
  const a = v > 0 ? stops.posS : stops.negS;
  const b = v > 0 ? stops.posH : stops.negH;
  const lerp = (i) => Math.round(a[i] + (b[i] - a[i]) * ratio);
  return `rgb(${{lerp(0)}},${{lerp(1)}},${{lerp(2)}})`;
}}

function renderSidebarAndHeader() {{
  const {{ meta, turnover, breadth, industries, indices }} = REPORT_DATA;
  document.getElementById('tradeDateBadge').textContent = meta.trade_date;
  document.getElementById('metaLine').textContent = `生成：${{meta.generated_at}}`;

  document.getElementById('kpiAmount').textContent = `${{turnover.amount_yi.toLocaleString('zh-CN')}} 亿`;
  document.getElementById('kpiQoQ').innerHTML = `较上日(${{turnover.prev_date.slice(5)}})：<strong class="${{clsByVal(turnover.qoq_diff_yi)}}">${{fmtSigned(turnover.qoq_diff_yi, '亿')}} (${{fmtSigned(turnover.qoq_pct, '%')}} )</strong>`;
  document.getElementById('kpiYoY').innerHTML = `较去年(${{turnover.yoy_date.slice(2)}})：<strong class="${{clsByVal(turnover.yoy_diff_yi)}}">${{fmtSigned(turnover.yoy_diff_yi, '亿')}} (${{fmtSigned(turnover.yoy_pct, '%')}} )</strong>`;

  document.getElementById('kpiTotalStocks').textContent = `${{breadth.total_count}} 家`;
  document.getElementById('sideUpText').textContent = `涨 ${{breadth.up_count}} (${{breadth.up_pct}}%)`;
  document.getElementById('sideFlatText').textContent = `平 ${{breadth.flat_count}}`;
  document.getElementById('sideDownText').textContent = `跌 ${{breadth.down_count}} (${{breadth.down_pct}}%)`;
  document.getElementById('breadthBar').innerHTML = `
    <div style="width:${{breadth.up_pct}}%;background:var(--up);"></div>
    <div style="width:${{breadth.flat_pct}}%;background:var(--flat);"></div>
    <div style="width:${{breadth.down_pct}}%;background:var(--down);"></div>`;

  document.getElementById('kpiZbInfo').textContent = `炸板 ${{breadth.zb_count}} 家`;
  document.getElementById('sideZtText').textContent = `涨停 ${{breadth.zt_count}} (${{breadth.zt_pct}}%)`;
  document.getElementById('sideDtText').textContent = `跌停 ${{breadth.dt_count}} (${{breadth.dt_pct}}%)`;
  const ztBarW = (breadth.zt_count + breadth.dt_count) > 0 ? (breadth.zt_count / (breadth.zt_count + breadth.dt_count) * 100) : 50;
  document.getElementById('limitBar').innerHTML = `
    <div style="width:${{ztBarW}}%;background:var(--up);"></div>
    <div style="width:${{100 - ztBarW}}%;background:var(--down);"></div>`;

  // 左侧核心指数看盘报价列
  document.getElementById('sideIdxList').innerHTML = indices.map(ix => `
    <button class="side-idx-row" onclick="jumpToIndex('${{ix.code}}')">
      <div class="side-idx-left">
        <span><strong>${{ix.name}}</strong></span>
        <span>${{ix.code}}</span>
      </div>
      <div class="side-idx-right">
        <div class="pt">${{ix.latest_close}}</div>
        <div class="chg ${{clsByVal(ix.latest_pct)}}">${{fmtSigned(ix.latest_pct, '%')}}</div>
      </div>
    </button>`).join('');

  // 顶部客观市场温度计（基于红盘率）
  const red = Number(breadth.up_pct || 0);
  let tempLabel = '震荡均衡', tempBg = 'rgba(59,130,246,0.18)', tempCol = '#60a5fa';
  if (red < 20) {{ tempLabel = '极寒冰点'; tempBg = 'rgba(34,197,94,0.18)'; tempCol = '#4ade80'; }}
  else if (red < 40) {{ tempLabel = '偏弱分歧'; tempBg = 'rgba(34,197,94,0.14)'; tempCol = '#22c55e'; }}
  else if (red >= 80) {{ tempLabel = '亢奋普涨'; tempBg = 'rgba(239,68,68,0.22)'; tempCol = '#f87171'; }}
  else if (red >= 60) {{ tempLabel = '普涨修复'; tempBg = 'rgba(239,68,68,0.16)'; tempCol = '#ef4444'; }}
  const tagEl = document.getElementById('tempTag');
  tagEl.textContent = `${{tempLabel}}（红盘率 ${{red}}%）`;
  tagEl.style.background = tempBg;
  tagEl.style.color = tempCol;
  document.getElementById('tempNote').textContent = `历史累计：涨跌 ${{meta.breadth_days}} 天 ｜ 涨跌停 ${{meta.limit_days}} 天`;

  document.getElementById('breadthDaysNote').textContent = `近 ${{meta.breadth_days}} 天 · 虚线为上证指数`;
  document.getElementById('limitDaysNote').textContent = `近 ${{meta.limit_days}} 天 · 虚线为上证指数`;
  document.getElementById('l1CountNote').textContent = `覆盖 ${{industries.L1?.total_industries || 0}} 个一级行业`;
  document.getElementById('l2CountNote').textContent = `覆盖 ${{industries.L2?.total_industries || 0}} 个二级行业`;
}}

function jumpToIndex(code) {{
  selectIndex(code);
  document.getElementById('sec-kline').scrollIntoView({{ behavior: 'smooth' }});
}}

function switchHeatPeriod(period, btn) {{
  heatPeriod = period;
  btn.parentElement.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderHeatmap();
}}

function renderHeatmap() {{
  const c = getColors();
  const tree = REPORT_DATA.industries.treemap || [];
  const maxAbs = heatPeriod === '1d' ? 5.0 : (heatPeriod === '1w' ? 10.0 : 18.0);
  document.getElementById('heatMinLabel').textContent = `-${{maxAbs}}%`;
  document.getElementById('heatMaxLabel').textContent = `+${{maxAbs}}%`;

  const mapNode = (node) => {{
    const pct = Number(node[heatPeriod] || 0);
    const out = {{
      name: node.name,
      value: node.value,
      pct,
      code: node.code,
      close: node.close,
      itemStyle: {{ color: calcHeatColor(pct, maxAbs), borderColor: isDark ? '#0f1419' : '#f1f5f9', borderWidth: 1.5 }}
    }};
    if (node.children && node.children.length) {{
      out.children = node.children.map(mapNode);
    }}
    return out;
  }};
  const data = tree.map(mapNode);

  ensureChart('chartHeatmap').setOption({{
    backgroundColor: 'transparent',
    tooltip: {{
      formatter: (info) => {{
        const d = info.data;
        if (!d) return '';
        const pctStr = fmtSigned(d.pct, '%');
        const col = d.pct > 0 ? '#ef4444' : (d.pct < 0 ? '#22c55e' : '#94a3b8');
        return `<div style="font-size:12.5px;">
          <strong>${{d.name}} (${{d.code || ''}})</strong><br/>
          区间涨跌幅：<span style="color:${{col}};font-weight:700;">${{pctStr}}</span><br/>
          收盘点位：${{d.close || '-'}} ｜ 市值权重：${{Number(d.value || 0).toLocaleString('zh-CN')}}
        </div>`;
      }}
    }},
    series: [{{
      type: 'treemap',
      name: '全行业云图',
      roam: false,
      nodeClick: 'zoomToNode',
      breadcrumb: {{
        show: true,
        left: 6,
        top: 6,
        itemStyle: {{ color: isDark ? '#1e293b' : '#e2e8f0', borderColor: c.grid, textStyle: {{ color: c.text }} }}
      }},
      top: 32,
      left: 0,
      right: 0,
      bottom: 4,
      data,
      levels: [
        {{
          itemStyle: {{ borderColor: isDark ? '#0d1117' : '#cbd5e1', borderWidth: 3, gapWidth: 3 }},
          upperLabel: {{ show: false }}
        }},
        {{
          itemStyle: {{ borderColor: isDark ? '#1e293b' : '#cbd5e1', borderWidth: 2, gapWidth: 1 }},
          upperLabel: {{
            show: true,
            height: 22,
            color: '#fff',
            fontSize: 11.5,
            fontWeight: 'bold',
            backgroundColor: 'rgba(13,17,23,0.72)',
            padding: [2, 6],
            formatter: (p) => `${{p.data.name}} ${{fmtSigned(p.data.pct, '%')}}`
          }}
        }},
        {{
          label: {{
            show: true,
            color: '#fff',
            fontSize: 11,
            lineHeight: 15,
            formatter: (p) => `${{p.data.name}}\n${{fmtSigned(p.data.pct, '%')}}`
          }},
          itemStyle: {{ gapWidth: 1, borderWidth: 1 }}
        }}
      ]
    }}]
  }}, true);
}}

function switchTurnoverMode(mode, btn) {{
  turnoverMode = mode;
  btn.parentElement.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderTurnoverChart();
}}

function renderTurnoverChart() {{
  const c = getColors();
  const series = REPORT_DATA.turnover.series;
  const dates = series.map(x => x.date);
  const isAmt = turnoverMode === 'amount';
  const vals = series.map(x => isAmt ? x.amount_yi : x.volume_yishou);
  const shVals = series.map(x => x.sh_close || null);
  const label = isAmt ? '两市成交额(亿元)' : '两市成交量(亿手)';

  const ma20 = vals.map((_, i) => {{
    if (i < 19) return null;
    let s = 0;
    for (let j = 0; j < 20; j++) s += vals[i - j];
    return +(s / 20).toFixed(2);
  }});

  ensureChart('chartTurnover').setOption({{
    backgroundColor: 'transparent',
    tooltip: {{ trigger: 'axis' }},
    legend: {{ data: [label, 'MA20均量', '上证指数'], textStyle: {{ color: c.text }} }},
    grid: {{ left: 62, right: 62, top: 40, bottom: 56 }},
    xAxis: {{ type: 'category', data: dates, axisLabel: {{ color: c.muted }}, axisLine: {{ lineStyle: {{ color: c.grid }} }} }},
    yAxis: [
      {{ type: 'value', name: label, nameTextStyle: {{ color: c.muted }}, axisLabel: {{ color: c.muted }}, splitLine: {{ lineStyle: {{ color: c.grid }} }} }},
      {{ type: 'value', name: '上证指数', scale: true, nameTextStyle: {{ color: c.idxLine }}, axisLabel: {{ color: c.idxLine }}, splitLine: {{ show: false }} }}
    ],
    dataZoom: [{{ type: 'inside' }}, {{ type: 'slider', height: 20, bottom: 8 }}],
    series: [
      {{
        name: label,
        type: 'bar',
        data: vals,
        itemStyle: {{ color: isDark ? 'rgba(59,130,246,0.58)' : 'rgba(37,99,235,0.45)', borderRadius: [2, 2, 0, 0] }}
      }},
      {{
        name: 'MA20均量',
        type: 'line',
        data: ma20,
        smooth: true,
        symbol: 'none',
        lineStyle: {{ width: 1.8, color: '#a855f7' }}
      }},
      {{
        name: '上证指数',
        type: 'line',
        yAxisIndex: 1,
        data: shVals,
        smooth: true,
        symbol: 'none',
        lineStyle: {{ width: 1.8, type: 'dashed', color: c.idxLine }},
        itemStyle: {{ color: c.idxLine }}
      }}
    ]
  }}, true);
}}

function renderBreadthCharts() {{
  const c = getColors();
  const bs = REPORT_DATA.breadth.breadth_series;
  const ls = REPORT_DATA.breadth.limit_series;

  ensureChart('chartBreadth').setOption({{
    backgroundColor: 'transparent',
    tooltip: {{ trigger: 'axis' }},
    legend: {{ data: ['上涨家数', '下跌家数', '上证指数'], textStyle: {{ color: c.text }} }},
    grid: {{ left: 52, right: 54, top: 42, bottom: 54 }},
    xAxis: {{ type: 'category', data: bs.map(x => x.date), axisLabel: {{ color: c.muted }}, axisLine: {{ lineStyle: {{ color: c.grid }} }} }},
    yAxis: [
      {{ type: 'value', axisLabel: {{ color: c.muted }}, splitLine: {{ lineStyle: {{ color: c.grid }} }} }},
      {{ type: 'value', scale: true, axisLabel: {{ color: c.idxLine }}, splitLine: {{ show: false }} }}
    ],
    dataZoom: [{{ type: 'inside' }}, {{ type: 'slider', height: 20, bottom: 8 }}],
    series: [
      {{ name: '上涨家数', type: 'line', data: bs.map(x => x.up), smooth: true, symbol: bs.length < 5 ? 'circle' : 'none', symbolSize: 7, lineStyle: {{ width: 1.8, color: c.up }}, itemStyle: {{ color: c.up }} }},
      {{ name: '下跌家数', type: 'line', data: bs.map(x => x.down), smooth: true, symbol: bs.length < 5 ? 'circle' : 'none', symbolSize: 7, lineStyle: {{ width: 1.8, color: c.down }}, itemStyle: {{ color: c.down }} }},
      {{ name: '上证指数', type: 'line', yAxisIndex: 1, data: bs.map(x => x.sh_close || null), smooth: true, symbol: 'none', lineStyle: {{ width: 1.5, type: 'dashed', color: c.idxLine }}, itemStyle: {{ color: c.idxLine }} }}
    ]
  }}, true);

  ensureChart('chartLimit').setOption({{
    backgroundColor: 'transparent',
    tooltip: {{ trigger: 'axis' }},
    legend: {{ data: ['涨停家数', '跌停家数', '上证指数'], textStyle: {{ color: c.text }} }},
    grid: {{ left: 48, right: 54, top: 42, bottom: 54 }},
    xAxis: {{ type: 'category', data: ls.map(x => x.date), axisLabel: {{ color: c.muted }}, axisLine: {{ lineStyle: {{ color: c.grid }} }} }},
    yAxis: [
      {{ type: 'value', axisLabel: {{ color: c.muted }}, splitLine: {{ lineStyle: {{ color: c.grid }} }} }},
      {{ type: 'value', scale: true, axisLabel: {{ color: c.idxLine }}, splitLine: {{ show: false }} }}
    ],
    dataZoom: [{{ type: 'inside' }}, {{ type: 'slider', height: 20, bottom: 8 }}],
    series: [
      {{ name: '涨停家数', type: 'line', data: ls.map(x => x.zt), smooth: true, symbol: ls.length < 5 ? 'circle' : 'none', symbolSize: 7, lineStyle: {{ width: 1.8, color: c.up }}, itemStyle: {{ color: c.up }} }},
      {{ name: '跌停家数', type: 'line', data: ls.map(x => x.dt), smooth: true, symbol: ls.length < 5 ? 'circle' : 'none', symbolSize: 7, lineStyle: {{ width: 1.8, color: c.down }}, itemStyle: {{ color: c.down }} }},
      {{ name: '上证指数', type: 'line', yAxisIndex: 1, data: ls.map(x => x.sh_close || null), smooth: true, symbol: 'none', lineStyle: {{ width: 1.5, type: 'dashed', color: c.idxLine }}, itemStyle: {{ color: c.idxLine }} }}
    ]
  }}, true);
}}

function renderIndustryBarAndTable(chartId, tableId, list, isUp) {{
  const c = getColors();
  const rev = [...list].reverse();
  const color = isUp ? c.up : c.down;

  ensureChart(chartId).setOption({{
    backgroundColor: 'transparent',
    tooltip: {{ trigger: 'axis', axisPointer: {{ type: 'shadow' }} }},
    grid: {{ left: 122, right: 58, top: 10, bottom: 24 }},
    xAxis: {{
      type: 'value',
      min: isUp ? null : (v => Math.floor(v.min * 1.35)),
      max: isUp ? (v => Math.ceil(v.max * 1.28)) : null,
      axisLabel: {{ color: c.muted, formatter: '{{value}}%' }},
      splitLine: {{ lineStyle: {{ color: c.grid }} }}
    }},
    yAxis: {{
      type: 'category',
      data: rev.map(x => x.name),
      axisLabel: {{ color: c.text, fontSize: 12, width: 108, overflow: 'truncate' }},
      axisLine: {{ lineStyle: {{ color: c.grid }} }}
    }},
    series: [{{
      type: 'bar',
      data: rev.map(x => x.pct),
      barWidth: 13,
      itemStyle: {{ color, borderRadius: isUp ? [0, 4, 4, 0] : [4, 0, 0, 4] }},
      label: {{ show: true, position: isUp ? 'right' : 'left', color: c.text, fontSize: 11, formatter: p => fmtSigned(p.value, '%') }}
    }}]
  }}, true);

  const tbl = document.getElementById(tableId);
  tbl.innerHTML = `
    <thead><tr><th>#</th><th>行业名称</th><th>代码</th><th class="num-right">收盘点位</th><th class="num-right">涨跌幅</th></tr></thead>
    <tbody>
      ${{list.map((row, idx) => `
        <tr>
          <td>${{idx + 1}}</td>
          <td><strong>${{row.name}}</strong></td>
          <td style="color:var(--muted);">${{row.code}}</td>
          <td class="num-right">${{row.close}}</td>
          <td class="num-right ${{clsByVal(row.pct)}}">${{fmtSigned(row.pct, '%')}}</td>
        </tr>`).join('')}}
    </tbody>`;
}}

function renderIndustrySection(level, period, btn) {{
  currentIndPeriod[level] = period;
  if (btn) {{
    btn.parentElement.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
  }}
  const block = REPORT_DATA.industries[level]?.periods?.[period] || {{ top_up: [], top_down: [] }};
  renderIndustryBarAndTable(`chart${{level}}Up`, `table${{level}}Up`, block.top_up || [], true);
  renderIndustryBarAndTable(`chart${{level}}Down`, `table${{level}}Down`, block.top_down || [], false);
}}

function renderIndexPills() {{
  const container = document.getElementById('idxPills');
  container.innerHTML = REPORT_DATA.indices.map(ix => `
    <button class="idx-pill ${{ix.code === currentIdxCode && idxViewMode === 'kline' ? 'active' : ''}}" onclick="selectIndex('${{ix.code}}')">
      <div class="idx-name">${{ix.name}}</div>
      <div class="idx-code">${{ix.code}}</div>
      <div class="idx-price">${{ix.latest_close}}</div>
      <div class="idx-chg ${{clsByVal(ix.latest_pct)}}">${{fmtSigned(ix.latest_pct, '%')}} <span style="color:var(--muted);font-weight:400;">(年${{fmtSigned(ix.year_pct, '%')}})</span></div>
    </button>`).join('');
}}

function selectIndex(code) {{
  currentIdxCode = code;
  if (idxViewMode !== 'kline') {{
    idxViewMode = 'kline';
    const tabs = document.getElementById('idxModeTabs').querySelectorAll('.tab-btn');
    tabs[0].classList.add('active');
    tabs[1].classList.remove('active');
  }}
  renderIndexPills();
  renderIndexChart();
}}

function setKlineRange(days, btn) {{
  klineRangeDays = days;
  btn.parentElement.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderIndexChart();
}}

function switchIdxView(mode, btn) {{
  idxViewMode = mode;
  btn.parentElement.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderIndexPills();
  renderIndexChart();
}}

function calcMA(data, dayCount) {{
  const result = [];
  for (let i = 0; i < data.length; i++) {{
    if (i < dayCount - 1) {{ result.push('-'); continue; }}
    let sum = 0;
    for (let j = 0; j < dayCount; j++) sum += data[i - j].close;
    result.push(+(sum / dayCount).toFixed(2));
  }}
  return result;
}}

function renderIndexChart() {{
  const c = getColors();
  const chart = ensureChart('chartKline');

  if (idxViewMode === 'compare') {{
    const baseDates = REPORT_DATA.indices[0]?.klines.slice(-klineRangeDays).map(x => x.date) || [];
    const series = REPORT_DATA.indices.map(ix => {{
      const slice = ix.klines.slice(-klineRangeDays);
      const baseClose = slice[0]?.close || 1;
      const mapByDate = Object.fromEntries(slice.map(k => [k.date, +(((k.close / baseClose) - 1) * 100).toFixed(2)]));
      return {{
        name: ix.name,
        type: 'line',
        symbol: 'none',
        smooth: true,
        lineStyle: {{ width: 2 }},
        data: baseDates.map(d => mapByDate[d] ?? null)
      }};
    }});
    chart.setOption({{
      backgroundColor: 'transparent',
      tooltip: {{ trigger: 'axis', valueFormatter: v => v !== null ? `${{fmtSigned(v, '%')}}` : '-' }},
      legend: {{ top: 4, textStyle: {{ color: c.text }} }},
      grid: {{ left: 55, right: 24, top: 46, bottom: 52 }},
      xAxis: {{ type: 'category', data: baseDates, axisLabel: {{ color: c.muted }}, axisLine: {{ lineStyle: {{ color: c.grid }} }} }},
      yAxis: {{ type: 'value', axisLabel: {{ color: c.muted, formatter: '{{value}}%' }}, splitLine: {{ lineStyle: {{ color: c.grid }} }} }},
      dataZoom: [{{ type: 'inside' }}, {{ type: 'slider', height: 20, bottom: 8 }}],
      series
    }}, true);
    return;
  }}

  const idxObj = REPORT_DATA.indices.find(x => x.code === currentIdxCode) || REPORT_DATA.indices[0];
  const raw = idxObj.klines.slice(-klineRangeDays);
  const dates = raw.map(x => x.date);
  const ohlc = raw.map(x => [x.open, x.close, x.low, x.high]);
  const vols = raw.map(x => ({{ value: x.amount_yi, itemStyle: {{ color: x.close >= x.open ? c.up : c.down }} }}));

  chart.setOption({{
    backgroundColor: 'transparent',
    tooltip: {{
      trigger: 'axis',
      axisPointer: {{ type: 'cross' }},
      formatter: params => {{
        const k = params.find(p => p.seriesType === 'candlestick');
        if (!k) return '';
        const item = raw[k.dataIndex];
        return `
          <div style="font-size:12.5px;">
            <strong>${{idxObj.name}} (${{idxObj.code}}) · ${{item.date}}</strong><br/>
            开盘：${{item.open}} ｜ 收盘：${{item.close}}<br/>
            最高：${{item.high}} ｜ 最低：${{item.low}}<br/>
            涨跌幅：<span style="color:${{item.pct_chg >= 0 ? c.up : c.down}};font-weight:700;">${{fmtSigned(item.pct_chg, '%')}}</span><br/>
            成交额：${{item.amount_yi}} 亿元
          </div>`;
      }}
    }},
    legend: {{ data: ['日K', 'MA5', 'MA10', 'MA20'], top: 4, textStyle: {{ color: c.text }} }},
    axisPointer: {{ link: [{{ xAxisIndex: 'all' }}] }},
    grid: [
      {{ left: 60, right: 24, top: 42, height: '56%' }},
      {{ left: 60, right: 24, top: '72%', height: '16%' }}
    ],
    xAxis: [
      {{ type: 'category', data: dates, boundaryGap: true, axisLine: {{ lineStyle: {{ color: c.grid }} }}, axisLabel: {{ show: false }} }},
      {{ type: 'category', gridIndex: 1, data: dates, boundaryGap: true, axisLine: {{ lineStyle: {{ color: c.grid }} }}, axisLabel: {{ color: c.muted }} }}
    ],
    yAxis: [
      {{ scale: true, axisLabel: {{ color: c.muted }}, splitLine: {{ lineStyle: {{ color: c.grid }} }} }},
      {{ scale: true, gridIndex: 1, splitNumber: 2, axisLabel: {{ color: c.muted, formatter: '{{value}}亿' }}, splitLine: {{ show: false }} }}
    ],
    dataZoom: [
      {{ type: 'inside', xAxisIndex: [0, 1] }},
      {{ type: 'slider', xAxisIndex: [0, 1], height: 20, bottom: 6 }}
    ],
    series: [
      {{
        name: '日K',
        type: 'candlestick',
        data: ohlc,
        itemStyle: {{ color: c.up, color0: c.down, borderColor: c.up, borderColor0: c.down }}
      }},
      {{ name: 'MA5', type: 'line', data: calcMA(raw, 5), smooth: true, symbol: 'none', lineStyle: {{ width: 1.3 }} }},
      {{ name: 'MA10', type: 'line', data: calcMA(raw, 10), smooth: true, symbol: 'none', lineStyle: {{ width: 1.3 }} }},
      {{ name: 'MA20', type: 'line', data: calcMA(raw, 20), smooth: true, symbol: 'none', lineStyle: {{ width: 1.3 }} }},
      {{ name: '成交额(亿元)', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: vols }}
    ]
  }}, true);
}}

function renderAllCharts() {{
  renderHeatmap();
  renderTurnoverChart();
  renderBreadthCharts();
  renderIndustrySection('L1', currentIndPeriod.L1, null);
  renderIndustrySection('L2', currentIndPeriod.L2, null);
  renderIndexPills();
  renderIndexChart();
}}

window.addEventListener('resize', () => {{
  Object.values(charts).forEach(ch => ch && ch.resize());
}});

renderSidebarAndHeader();
renderAllCharts();
</script>
</body>
</html>
"""

    output_path.write_text(html, encoding="utf-8")
    return output_path
