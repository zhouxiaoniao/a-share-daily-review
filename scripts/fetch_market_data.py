#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A股每日收盘复盘数据抓取与 SQLite 本地增量缓存模块（大A专业看板增强版）。

数据源与容错设计（兼容 Windows / macOS）：
1. 8 大核心指数 & 沪深两市成交额/成交量：优先腾讯财经（ak.index_zh_daily_tx，带精确成交额），新浪/东财兜底；
   （中证1000官方最新有效代码为 000852，已自动从误写代码 000850 纠偏）；
2. 全市场当日涨跌与涨跌停统计：乐咕市场活跃度 + 东财实时涨跌停/炸板池，新浪全A快照兜底；
3. 近一年每日涨跌与涨跌停历史序列：近 20 天优先东财真实涨跌停池，更早历史采用腾讯财经全市场
   5000+ 只 A 股历史日K精准计算（自动区分主板 10%、创业/科创 20%、ST 5%）补齐完整 250 天波动；
4. 行业板块一/二级分开统计 & 嵌套热力云图：申万日频分析接口（page_size=200 分批缓存）+ 申万一二级
   从属映射 + 流通市值权重，支持生成一级套二级 Treemap 云图及日/周/月前十排行榜；同花顺行业作为兜底。
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import random
import sqlite3
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
warnings.filterwarnings("ignore", category=UserWarning)

# 8 大核心指数配置（中证1000现行官方代码为 000852）
CORE_INDICES: list[dict[str, str]] = [
    {"code": "000001", "name": "上证指数", "tx_symbol": "sh000001", "secid": "1.000001"},
    {"code": "399001", "name": "深证成指", "tx_symbol": "sz399001", "secid": "0.399001"},
    {"code": "000016", "name": "上证50", "tx_symbol": "sh000016", "secid": "1.000016"},
    {"code": "000300", "name": "沪深300", "tx_symbol": "sh000300", "secid": "1.000300"},
    {"code": "000905", "name": "中证500", "tx_symbol": "sh000905", "secid": "1.000905"},
    {"code": "000852", "name": "中证1000", "tx_symbol": "sh000852", "secid": "1.000852"},
    {"code": "399006", "name": "创业板指", "tx_symbol": "sz399006", "secid": "0.399006"},
    {"code": "000688", "name": "科创50", "tx_symbol": "sh000688", "secid": "1.000688"},
]

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Referer": "https://gu.qq.com/",
}


def _safe_float(val: Any, default: float = 0.0) -> float:
    """安全将数值转为 float，遇到 NaN/Inf/None 返回默认值。"""
    try:
        num = float(val)
        return default if (math.isnan(num) or math.isinf(num)) else num
    except (TypeError, ValueError):
        return default


def _call_ak_compat(ak_mod: Any, func_names: list[str], **kwargs: Any) -> pd.DataFrame:
    """按候选函数名顺序调用 AKShare 接口，兼容不同版本的函数名差异。"""
    last_err: Exception | None = None
    for name in func_names:
        fn: Callable[..., pd.DataFrame] | None = getattr(ak_mod, name, None)
        if fn is None:
            continue
        try:
            df = fn(**kwargs)
            if isinstance(df, pd.DataFrame):
                return df
        except Exception as exc:  # noqa: BLE001
            last_err = exc
    if last_err is not None:
        raise last_err
    raise AttributeError(f"AKShare 中未找到可用接口: {func_names}")


def _ensure_best_network_route() -> None:
    """清理不兼容国内财经接口的环境变量或系统代理，确保稳定直连。"""
    probe_url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,day,,,5,qfq"

    def _can_reach(trust_env: bool) -> bool:
        try:
            sess = requests.Session()
            sess.trust_env = trust_env
            resp = sess.get(probe_url, headers=DEFAULT_HEADERS, timeout=5)
            return resp.status_code == 200 and "sh000001" in resp.text
        except Exception:  # noqa: BLE001
            return False

    has_env_proxy = any(
        os.environ.get(k) for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
    )
    sys_proxies = requests.utils.get_environ_proxies(probe_url)

    if has_env_proxy or sys_proxies or not _can_reach(trust_env=True):
        if _can_reach(trust_env=False):
            for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
                os.environ.pop(k, None)
            os.environ["NO_PROXY"] = "*"
            os.environ["no_proxy"] = "*"
            orig_init = requests.Session.__init__

            def _direct_session_init(self: requests.Session, *args: Any, **kwargs: Any) -> None:
                orig_init(self, *args, **kwargs)
                self.trust_env = False

            requests.Session.__init__ = _direct_session_init  # type: ignore[method-assign]


def _init_db(db_path: Path) -> sqlite3.Connection:
    """初始化本地 SQLite 历史滚动缓存数据库，并兼容迁移新字段。"""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_breadth (
            trade_date TEXT PRIMARY KEY,
            up_count INTEGER,
            down_count INTEGER,
            flat_count INTEGER,
            total_count INTEGER,
            zt_count INTEGER,
            dt_count INTEGER,
            zb_count INTEGER,
            source TEXT,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS industry_daily (
            level TEXT NOT NULL,
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            trade_date TEXT NOT NULL,
            close REAL,
            pct_chg REAL,
            float_mv REAL DEFAULT 0,
            PRIMARY KEY (level, code, trade_date)
        )
        """
    )
    # 兼容已有旧表增加 float_mv 字段
    cols = {row[1] for row in conn.execute("PRAGMA table_info(industry_daily)").fetchall()}
    if "float_mv" not in cols:
        conn.execute("ALTER TABLE industry_daily ADD COLUMN float_mv REAL DEFAULT 0")
    conn.commit()
    return conn


def _fetch_index_kline_em_http(secid: str, start_date: str, end_date: str) -> pd.DataFrame:
    """直接请求东方财富 push2his 接口拉取指数日K（备用兜底）。"""
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
        "klt": "101",
        "fqt": "0",
        "beg": start_date.replace("-", ""),
        "end": end_date.replace("-", ""),
    }
    resp = requests.get(url, params=params, headers={"User-Agent": DEFAULT_HEADERS["User-Agent"]}, timeout=12)
    resp.raise_for_status()
    klines = ((resp.json().get("data") or {}).get("klines")) or []
    rows = []
    for line in klines:
        parts = line.split(",")
        if len(parts) < 7:
            continue
        rows.append(
            {
                "date": parts[0],
                "open": _safe_float(parts[1]),
                "close": _safe_float(parts[2]),
                "high": _safe_float(parts[3]),
                "low": _safe_float(parts[4]),
                "volume": _safe_float(parts[5]) * 100.0,
                "amount": _safe_float(parts[6]),
                "pct_chg": _safe_float(parts[8]) if len(parts) > 8 else 0.0,
            }
        )
    df = pd.DataFrame(rows)
    if not df.empty and df["pct_chg"].abs().sum() == 0:
        df["pct_chg"] = df["close"].pct_change().fillna(0.0) * 100.0
    return df


def fetch_single_index_kline(
    ak_mod: Any, index_cfg: dict[str, str], start_date: str, end_date: str
) -> pd.DataFrame:
    """抓取单个核心指数日K线（腾讯3次重试 -> 新浪备援 -> 东财直连兜底）。"""
    start_ymd = start_date.replace("-", "")
    end_ymd = end_date.replace("-", "")

    for attempt in range(3):
        try:
            df_tx = ak_mod.index_zh_daily_tx(
                symbol=index_cfg["tx_symbol"],
                start_date=start_ymd,
                end_date=end_ymd,
            )
            if not df_tx.empty:
                df_tx = df_tx.copy()
                df_tx["date"] = pd.to_datetime(df_tx["date"]).dt.strftime("%Y-%m-%d")
                for num_col in ("open", "close", "high", "low", "volume", "amount"):
                    df_tx[num_col] = pd.to_numeric(df_tx[num_col], errors="coerce").fillna(0.0)
                df_tx = df_tx.sort_values("date").reset_index(drop=True)
                df_tx["pct_chg"] = df_tx["close"].pct_change().fillna(0.0) * 100.0
                return df_tx[["date", "open", "close", "high", "low", "volume", "amount", "pct_chg"]]
        except Exception:  # noqa: BLE001
            time.sleep(0.5 * (attempt + 1))

    try:
        df_sina = _call_ak_compat(
            ak_mod,
            ["index_zh_daily_sina", "stock_zh_index_daily"],
            symbol=index_cfg["tx_symbol"],
        )
        if not df_sina.empty:
            df_sina = df_sina.copy()
            df_sina["date"] = pd.to_datetime(df_sina["date"]).dt.strftime("%Y-%m-%d")
            df_sina = df_sina[(df_sina["date"] >= start_date) & (df_sina["date"] <= end_date)].sort_values("date")
            for num_col in ("open", "close", "high", "low", "volume"):
                df_sina[num_col] = pd.to_numeric(df_sina[num_col], errors="coerce").fillna(0.0)
            if "amount" not in df_sina.columns:
                df_sina["amount"] = 0.0
            df_sina["pct_chg"] = df_sina["close"].pct_change().fillna(0.0) * 100.0
            if not df_sina.empty:
                return df_sina[["date", "open", "close", "high", "low", "volume", "amount", "pct_chg"]]
    except Exception:  # noqa: BLE001
        pass

    return _fetch_index_kline_em_http(index_cfg["secid"], start_date, end_date)


def _fetch_today_breadth_and_limits(ak_mod: Any, target_date: str) -> dict[str, Any]:
    """获取指定交易日的涨跌公司数量及涨停/跌停/炸板数量。"""
    ymd = target_date.replace("-", "")
    up = down = flat = total = 0
    zt_count = dt_count = zb_count = 0
    source_tags: list[str] = []

    try:
        df_legu = ak_mod.stock_market_activity_legu()
        if not df_legu.empty and "item" in df_legu.columns and "value" in df_legu.columns:
            kv = dict(zip(df_legu["item"].astype(str), df_legu["value"]))
            stat_date = str(kv.get("统计日期", ""))[:10]
            if stat_date == target_date or not stat_date:
                up = int(_safe_float(kv.get("上涨"), 0))
                down = int(_safe_float(kv.get("下跌"), 0))
                flat = int(_safe_float(kv.get("平盘"), 0))
                zt_count = int(_safe_float(kv.get("涨停"), 0))
                dt_count = int(_safe_float(kv.get("跌停"), 0))
                total = up + down + flat
                if total > 1000:
                    source_tags.append("乐咕市场活跃度")
    except Exception:  # noqa: BLE001
        pass

    if total < 1000:
        try:
            df_sina = _call_ak_compat(ak_mod, ["stock_zh_a_spot_sina", "stock_zh_a_spot"])
            if not df_sina.empty:
                valid = df_sina[pd.to_numeric(df_sina["成交额"], errors="coerce").fillna(0) > 0]
                pct_s = pd.to_numeric(valid["涨跌幅"], errors="coerce").dropna()
                up = int((pct_s > 0).sum())
                down = int((pct_s < 0).sum())
                flat = int((pct_s == 0).sum())
                total = up + down + flat
                source_tags.append("新浪全A快照")
        except Exception:  # noqa: BLE001
            pass

    try:
        df_zt = _call_ak_compat(ak_mod, ["stock_zt_pool_em", "stock_em_zt_pool"], date=ymd)
        if not df_zt.empty:
            zt_count = len(df_zt)
            source_tags.append("涨停池")
    except Exception:  # noqa: BLE001
        pass

    try:
        df_dt = _call_ak_compat(ak_mod, ["stock_zt_pool_dtgc_em", "stock_dt_pool_em"], date=ymd)
        if not df_dt.empty:
            dt_count = len(df_dt)
            source_tags.append("跌停池")
    except Exception:  # noqa: BLE001
        pass

    try:
        df_zb = _call_ak_compat(ak_mod, ["stock_zt_pool_zbgc_em", "stock_em_zbg_pool"], date=ymd)
        zb_count = len(df_zb)
    except Exception:  # noqa: BLE001
        zb_count = 0

    return {
        "trade_date": target_date,
        "up_count": up,
        "down_count": down,
        "flat_count": flat,
        "total_count": total,
        "zt_count": zt_count,
        "dt_count": dt_count,
        "zb_count": zb_count,
        "source": "+".join(source_tags) if source_tags else "fallback",
    }


def _backfill_recent_limit_pools(conn: sqlite3.Connection, ak_mod: Any, trade_dates: list[str]) -> int:
    """仅向东财涨跌停池接口查询最近 20 个交易日（东财服务端只保留近三周精确池）。"""
    recent_20 = trade_dates[-20:]
    existing = {
        row[0]: (row[1] or 0, row[2] or 0, row[3] or "")
        for row in conn.execute("SELECT trade_date, zt_count, dt_count, source FROM daily_breadth").fetchall()
    }
    missing = [
        d for d in recent_20
        if (d not in existing) or (existing[d][0] == 0 and existing[d][1] == 0)
    ]
    if not missing:
        return 0

    print(f"[近三周情绪池] 正在查询最近 {len(missing)} 个交易日的精确涨跌停池...")

    def _fetch_one_day(d_str: str) -> tuple[str, int, int, int]:
        ymd = d_str.replace("-", "")
        zt_c = dt_c = zb_c = 0
        try:
            zt_c = len(_call_ak_compat(ak_mod, ["stock_zt_pool_em", "stock_em_zt_pool"], date=ymd))
        except Exception:  # noqa: BLE001
            pass
        try:
            dt_c = len(_call_ak_compat(ak_mod, ["stock_zt_pool_dtgc_em", "stock_dt_pool_em"], date=ymd))
        except Exception:  # noqa: BLE001
            pass
        try:
            zb_c = len(_call_ak_compat(ak_mod, ["stock_zt_pool_zbgc_em", "stock_em_zbg_pool"], date=ymd))
        except Exception:  # noqa: BLE001
            pass
        return d_str, zt_c, dt_c, zb_c

    now_iso = dt.datetime.now().isoformat(timespec="seconds")
    updated = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(_fetch_one_day, d): d for d in missing}
        for fut in as_completed(futs):
            try:
                d_str, zt_c, dt_c, zb_c = fut.result()
                if zt_c == 0 and dt_c == 0:
                    continue
                conn.execute(
                    """
                    INSERT INTO daily_breadth (trade_date, zt_count, dt_count, zb_count, source, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(trade_date) DO UPDATE SET
                        zt_count=excluded.zt_count,
                        dt_count=excluded.dt_count,
                        zb_count=excluded.zb_count,
                        source='zt_dt_pool',
                        updated_at=excluded.updated_at
                    """,
                    (d_str, zt_c, dt_c, zb_c, "zt_dt_pool", now_iso),
                )
                updated += 1
            except Exception:  # noqa: BLE001
                continue
    conn.commit()
    return updated


def _collect_a_share_symbols(cache_dir: Path, ak_mod: Any) -> list[tuple[str, bool]]:
    """收集全市场沪深 A 股代码及是否为 ST 股标志，并缓存至本地 7 天复用。"""
    sym_cache = cache_dir / "a_share_symbols.json"
    if sym_cache.exists():
        age_days = (time.time() - sym_cache.stat().st_mtime) / 86400.0
        if age_days <= 7.0:
            try:
                cached = json.loads(sym_cache.read_text(encoding="utf-8"))
                if isinstance(cached, list) and len(cached) > 3000:
                    return [(str(x[0]), bool(x[1])) for x in cached]
            except Exception:  # noqa: BLE001
                pass

    items: list[tuple[str, bool]] = []
    # 1. 首选新浪全A快照（不依赖上交所 query.sse.com.cn，带完整名称可识别 ST）
    try:
        df_sina = _call_ak_compat(ak_mod, ["stock_zh_a_spot_sina", "stock_zh_a_spot"])
        if not df_sina.empty:
            for _, row in df_sina.iterrows():
                code_raw = str(row["代码"]).strip().lower()
                nm = str(row.get("名称", "")).upper()
                if code_raw.startswith(("sh60", "sh68", "sz00", "sz30")):
                    items.append((code_raw, "ST" in nm))
    except Exception:  # noqa: BLE001
        items = []

    # 2. 备选：分别尝试深交所/上交所官方列表或通用全A列表
    if len(items) < 3000:
        try:
            df_codes = ak_mod.stock_info_a_code_name()
            for _, row in df_codes.iterrows():
                c_str = str(row["code"]).strip().zfill(6)
                nm = str(row.get("name", "")).upper()
                if c_str.startswith(("60", "68")):
                    items.append((f"sh{c_str}", "ST" in nm))
                elif c_str.startswith(("00", "30")):
                    items.append((f"sz{c_str}", "ST" in nm))
        except Exception:  # noqa: BLE001
            pass

    dedup: dict[str, bool] = {}
    for sym, is_st in items:
        dedup[sym] = is_st
    out = list(dedup.items())
    if len(out) > 3000:
        sym_cache.parent.mkdir(parents=True, exist_ok=True)
        sym_cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def _backfill_breadth_and_limits_via_tx(
    conn: sqlite3.Connection, cache_dir: Path, ak_mod: Any, trade_dates: list[str]
) -> int:
    """用腾讯全市场个股日K 24 线程并发补齐近一年每天的上涨/下跌家数，以及缺失的涨停/跌停历史曲线。"""
    rows = conn.execute(
        "SELECT trade_date, up_count, total_count, zt_count, dt_count, source FROM daily_breadth"
    ).fetchall()
    row_map = {r[0]: r for r in rows}

    need_breadth = [d for d in trade_dates if d not in row_map or (row_map[d][2] or 0) <= 1000]
    # 若存在较早历史日涨停且跌停皆为 0（东财15天截断导致的假0），也通过日线精准补全
    zero_limits = [
        d for d in trade_dates[:-5]
        if d in row_map and (row_map[d][3] or 0) == 0 and (row_map[d][4] or 0) == 0
    ]

    if len(need_breadth) <= 2 and len(zero_limits) <= 10:
        return 0

    target_set = set(need_breadth) | set(zero_limits)
    print(
        f"[历史补齐] 正在回溯全市场近一年序列（待补涨跌家数 {len(need_breadth)} 天 / 涨跌停历史 {len(zero_limits)} 天）..."
    )
    stock_items = _collect_a_share_symbols(cache_dir, ak_mod)
    if not stock_items:
        print("[警告] 获取 A 股代码列表失败，跳过本次回溯。")
        return 0

    from requests.adapters import HTTPAdapter

    sess = requests.Session()
    sess.trust_env = False
    adapter = HTTPAdapter(pool_connections=32, pool_maxsize=32)
    sess.mount("https://", adapter)

    need_days = min(len(trade_dates) + 15, 280)
    up_map: dict[str, int] = {d: 0 for d in target_set}
    down_map: dict[str, int] = {d: 0 for d in target_set}
    flat_map: dict[str, int] = {d: 0 for d in target_set}
    zt_map: dict[str, int] = {d: 0 for d in target_set}
    dt_map: dict[str, int] = {d: 0 for d in target_set}

    def _fetch_stock(item: tuple[str, bool]) -> list[tuple[str, int, int]]:
        sym, is_st = item
        code_num = sym[2:]
        if code_num.startswith(("300", "301", "688", "689")):
            limit_th = 19.75
        elif is_st:
            limit_th = 4.85
        else:
            limit_th = 9.85

        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{need_days},qfq"
        for _ in range(2):
            try:
                resp = sess.get(url, headers=DEFAULT_HEADERS, timeout=6)
                if resp.status_code != 200:
                    continue
                node = (resp.json().get("data") or {}).get(sym) or {}
                krows = node.get("qfqday") or node.get("day") or []
                if len(krows) < 2:
                    return []
                out_list: list[tuple[str, int, int]] = []
                prev_c = _safe_float(krows[0][2], 0.0)
                for row in krows[1:]:
                    d_str = str(row[0])
                    cur_c = _safe_float(row[2], 0.0)
                    cur_h = _safe_float(row[3], cur_c)
                    cur_l = _safe_float(row[4], cur_c)
                    if prev_c > 0 and cur_c > 0 and d_str in target_set:
                        pct = ((cur_c / prev_c) - 1.0) * 100.0
                        dir_flag = 1 if cur_c > prev_c else (-1 if cur_c < prev_c else 0)
                        lim_flag = 0
                        if pct >= limit_th and cur_c >= cur_h * 0.998:
                            lim_flag = 1
                        elif pct <= -limit_th and cur_c <= cur_l * 1.002:
                            lim_flag = -1
                        out_list.append((d_str, dir_flag, lim_flag))
                    if cur_c > 0:
                        prev_c = cur_c
                return out_list
            except Exception:  # noqa: BLE001
                continue
        return []

    print(f"  - 共 {len(stock_items)} 只沪深 A 股，24 线程并发统计中（约需 35~50 秒）...")
    done_cnt = 0
    with ThreadPoolExecutor(max_workers=24) as pool:
        futs = {pool.submit(_fetch_stock, it): it for it in stock_items}
        for fut in as_completed(futs):
            done_cnt += 1
            for d_str, dir_flag, lim_flag in fut.result():
                if dir_flag > 0:
                    up_map[d_str] += 1
                elif dir_flag < 0:
                    down_map[d_str] += 1
                else:
                    flat_map[d_str] += 1
                if lim_flag > 0:
                    zt_map[d_str] += 1
                elif lim_flag < 0:
                    dt_map[d_str] += 1
            if done_cnt % 1200 == 0:
                print(f"  - 全市场历史统计进度: {done_cnt}/{len(stock_items)} 只")

    now_str = dt.datetime.now().isoformat(timespec="seconds")
    need_b_set = set(need_breadth)
    zero_l_set = set(zero_limits)
    saved = 0

    for d_str in sorted(target_set):
        tot = up_map[d_str] + down_map[d_str] + flat_map[d_str]
        if tot < 500:
            continue
        old = row_map.get(d_str)
        # 保留已有的高精度涨跌停池（如最近20天），仅对原本缺省或双0的历史日写入计算出的涨跌停数
        keep_existing_limits = old is not None and d_str not in zero_l_set and ((old[3] or 0) > 0 or (old[4] or 0) > 0)
        final_zt = old[3] if keep_existing_limits else zt_map[d_str]
        final_dt = old[4] if keep_existing_limits else dt_map[d_str]

        if old is not None and d_str not in need_b_set:
            conn.execute(
                """
                UPDATE daily_breadth
                SET zt_count=?, dt_count=?, source=?, updated_at=?
                WHERE trade_date=?
                """,
                (final_zt, final_dt, "tx_kline_calc", now_str, d_str),
            )
        else:
            conn.execute(
                """
                INSERT INTO daily_breadth (
                    trade_date, up_count, down_count, flat_count, total_count, zt_count, dt_count, source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    up_count=excluded.up_count,
                    down_count=excluded.down_count,
                    flat_count=excluded.flat_count,
                    total_count=excluded.total_count,
                    zt_count=CASE WHEN daily_breadth.zt_count > 0 THEN daily_breadth.zt_count ELSE excluded.zt_count END,
                    dt_count=CASE WHEN daily_breadth.dt_count > 0 THEN daily_breadth.dt_count ELSE excluded.dt_count END,
                    updated_at=excluded.updated_at
                """,
                (
                    d_str,
                    up_map[d_str],
                    down_map[d_str],
                    flat_map[d_str],
                    tot,
                    final_zt,
                    final_dt,
                    "tx_kline_calc",
                    now_str,
                ),
            )
        saved += 1
    conn.commit()
    return saved


def _load_sw_l2_parent_map(cache_dir: Path, ak_mod: Any) -> dict[str, dict[str, Any]]:
    """获取并缓存申万二级行业到一级行业的从属关系与成分个数。"""
    map_file = cache_dir / "sw_l2_parent.json"
    if map_file.exists():
        try:
            data = json.loads(map_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and len(data) > 50:
                return data
        except Exception:  # noqa: BLE001
            pass

    mapping: dict[str, dict[str, Any]] = {}
    try:
        df_l2 = _call_ak_compat(ak_mod, ["index_second_info_sw", "sw_index_second_info"])
        c_col = next((c for c in df_l2.columns if "代码" in c), df_l2.columns[0])
        n_col = next((c for c in df_l2.columns if "名称" in c), df_l2.columns[1])
        p_col = next((c for c in df_l2.columns if "上级" in c), df_l2.columns[2])
        cnt_col = next((c for c in df_l2.columns if "成份" in c or "成分" in c), None)
        for _, row in df_l2.iterrows():
            code_clean = str(row[c_col]).split(".")[0].strip()
            mapping[code_clean] = {
                "name": str(row[n_col]).strip(),
                "parent": str(row[p_col]).strip(),
                "count": int(_safe_float(row[cnt_col], 10)) if cnt_col else 10,
            }
        if mapping:
            map_file.parent.mkdir(parents=True, exist_ok=True)
            map_file.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    return mapping


def _fetch_sw_daily_fast(level_name: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
    """直连申万分析接口（page_size=200 + 重试），相比 AKShare 默认 50 分页提速 4 倍。"""
    url = "https://www.swsresearch.com/institute-sw/api/index_analysis/index_analysis_report/"
    sess = requests.Session()
    sess.trust_env = False
    headers = {
        "User-Agent": DEFAULT_HEADERS["User-Agent"],
        "Referer": "https://www.swsresearch.com/institute_sw/allIndex/analysisIndex",
    }

    all_items: list[dict[str, Any]] = []
    page = 1
    total_pages = 1
    while page <= total_pages:
        params = {
            "page": str(page),
            "page_size": "200",
            "index_type": level_name,
            "start_date": start_date,
            "end_date": end_date,
            "type": "DAY",
            "swindexcode": "all",
        }
        data_json = None
        for attempt in range(3):
            try:
                resp = sess.get(url, params=params, headers=headers, timeout=20, verify=False)
                resp.raise_for_status()
                data_json = resp.json()
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.8 * (attempt + 1))
        if not data_json:
            raise RuntimeError(f"申万接口第 {page} 页请求超时")
        data_node = data_json.get("data") or {}
        total_cnt = int(data_node.get("count") or 0)
        total_pages = max(1, math.ceil(total_cnt / 200))
        results = data_node.get("results") or []
        all_items.extend(results)
        if not results:
            break
        page += 1
    return all_items


def _fetch_sw_industry_rankings(
    conn: sqlite3.Connection,
    cache_dir: Path,
    ak_mod: Any,
    target_date: str,
    recent_dates: list[str],
) -> dict[str, Any]:
    """抓取申万一级/二级行业板块日频数据，输出排行与嵌套云图树结构。"""
    levels_cfg = [
        ("L1", "一级行业", "一级行业（申万）"),
        ("L2", "二级行业", "二级行业（申万）"),
    ]

    min_keep_date = recent_dates[0] if recent_dates else target_date
    result: dict[str, Any] = {}
    stats_by_level: dict[str, list[dict[str, Any]]] = {}

    for level_key, sw_symbol, display_label in levels_cfg:
        cached_dates = {
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT trade_date FROM industry_daily WHERE level=? AND trade_date>=? AND trade_date<=?",
                (level_key, min_keep_date, target_date),
            ).fetchall()
        }
        # 也确保最新一天有流通市值 float_mv（老缓存兼容补拉最近1天）
        latest_mv_ok = conn.execute(
            "SELECT COUNT(*) FROM industry_daily WHERE level=? AND trade_date=? AND float_mv > 0",
            (level_key, target_date),
        ).fetchone()[0]

        missing_dates = [d for d in recent_dates if d not in cached_dates]
        if latest_mv_ok == 0 and target_date not in missing_dates:
            missing_dates.append(target_date)
        missing_dates = sorted(set(missing_dates))

        if missing_dates:
            print(f"[行业抓数] 正在增量拉取申万{sw_symbol}（待更新 {len(missing_dates)} 个交易日）...")
            chunk_size = 5
            for i in range(0, len(missing_dates), chunk_size):
                chunk = missing_dates[i : i + chunk_size]
                c_start, c_end = chunk[0], chunk[-1]
                try:
                    raw_rows = _fetch_sw_daily_fast(sw_symbol, c_start, c_end)
                    records = []
                    for r in raw_rows:
                        d_val = str(r.get("bargaindate") or "")[:10]
                        if not d_val:
                            continue
                        mv_val = _safe_float(
                            r.get("circulatingmv") or r.get("circulation_mv") or r.get("total_mv") or 0.0
                        )
                        records.append(
                            (
                                level_key,
                                str(r.get("swindexcode", "")).strip(),
                                str(r.get("swindexname", "")).strip(),
                                d_val,
                                _safe_float(r.get("closeindex")),
                                round(_safe_float(r.get("markup")), 2),
                                round(mv_val, 2),
                            )
                        )
                    if records:
                        conn.executemany(
                            """
                            INSERT OR REPLACE INTO industry_daily (level, code, name, trade_date, close, pct_chg, float_mv)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            records,
                        )
                        conn.commit()
                except Exception as exc:  # noqa: BLE001
                    print(f"[警告] 拉取申万{sw_symbol}批次({c_start}~{c_end})失败: {exc}")

        rows = conn.execute(
            """
            SELECT code, name, trade_date, close, pct_chg, COALESCE(float_mv, 0)
            FROM industry_daily
            WHERE level=? AND trade_date>=? AND trade_date<=?
            ORDER BY code, trade_date
            """,
            (level_key, min_keep_date, target_date),
        ).fetchall()

        df_all = pd.DataFrame(rows, columns=["code", "name", "trade_date", "close", "pct_chg", "float_mv"])
        stats_list: list[dict[str, Any]] = []
        if not df_all.empty:
            for (c_val, n_val), grp in df_all.groupby(["code", "name"]):
                grp = grp.sort_values("trade_date")
                closes = grp["close"].tolist()
                pcts = grp["pct_chg"].tolist()
                mvs = grp["float_mv"].tolist()
                if not closes:
                    continue
                latest = closes[-1]
                mv_latest = next((v for v in reversed(mvs) if v > 0), 100.0)
                pct_1d = pcts[-1] if pcts[-1] != 0 or len(closes) < 2 else (((latest / closes[-2]) - 1) * 100)
                idx_1w = max(0, len(closes) - 6)
                pct_1w = ((latest / closes[idx_1w]) - 1) * 100 if len(closes) >= 2 and closes[idx_1w] > 0 else pct_1d
                idx_1m = max(0, len(closes) - 21)
                pct_1m = ((latest / closes[idx_1m]) - 1) * 100 if len(closes) >= 2 and closes[idx_1m] > 0 else pct_1w
                stats_list.append(
                    {
                        "code": c_val,
                        "name": n_val,
                        "close": round(latest, 2),
                        "mv": round(mv_latest, 2),
                        "1d": round(pct_1d, 2),
                        "1w": round(pct_1w, 2),
                        "1m": round(pct_1m, 2),
                    }
                )

        # 若一级行业意外完全为空，启用同花顺行业一览表当日兜底
        if not stats_list and level_key == "L1":
            try:
                df_ths = ak_mod.stock_board_industry_summary_ths()
                if not df_ths.empty:
                    for idx_r, r in df_ths.iterrows():
                        stats_list.append(
                            {
                                "code": f"THS{idx_r}",
                                "name": str(r["板块"]).strip(),
                                "close": round(_safe_float(r.get("最新价", 0)), 2),
                                "mv": max(10.0, _safe_float(r.get("总成交额", 50.0))),
                                "1d": round(_safe_float(r["涨跌幅"]), 2),
                                "1w": round(_safe_float(r["涨跌幅"]), 2),
                                "1m": round(_safe_float(r["涨跌幅"]), 2),
                            }
                        )
                    display_label = "行业板块（同花顺当日兜底）"
            except Exception:  # noqa: BLE001
                pass

        stats_by_level[level_key] = stats_list
        periods_out: dict[str, dict[str, list[dict[str, Any]]]] = {}
        for p_key in ("1d", "1w", "1m"):
            sorted_desc = sorted(stats_list, key=lambda x: x[p_key], reverse=True)
            sorted_asc = sorted(stats_list, key=lambda x: x[p_key])
            periods_out[p_key] = {
                "top_up": [
                    {"name": x["name"], "code": x["code"], "pct": x[p_key], "close": x["close"]}
                    for x in sorted_desc[:10]
                ],
                "top_down": [
                    {"name": x["name"], "code": x["code"], "pct": x[p_key], "close": x["close"]}
                    for x in sorted_asc[:10]
                ],
            }

        result[level_key] = {
            "label": display_label,
            "total_industries": len(stats_list),
            "periods": periods_out,
        }

    # 构建大A市场热力云图嵌套树（一级行业 -> 下属二级行业）
    l2_parent_map = _load_sw_l2_parent_map(cache_dir, ak_mod)
    l1_by_name = {x["name"]: x for x in stats_by_level.get("L1", [])}
    l2_list = stats_by_level.get("L2", [])

    children_by_l1: dict[str, list[dict[str, Any]]] = {}
    for l2 in l2_list:
        meta_p = l2_parent_map.get(l2["code"]) or {}
        parent_name = meta_p.get("parent") or "其他细分"
        if parent_name not in l1_by_name and l1_by_name:
            # 简单兜底匹配名称前缀或归入其他
            matched = next((k for k in l1_by_name if k in parent_name or parent_name in k), None)
            if matched:
                parent_name = matched
        weight_val = l2["mv"] if l2["mv"] > 1 else max(10.0, float(meta_p.get("count", 10)) * 50.0)
        children_by_l1.setdefault(parent_name, []).append(
            {
                "name": l2["name"],
                "code": l2["code"],
                "value": round(weight_val, 2),
                "1d": l2["1d"],
                "1w": l2["1w"],
                "1m": l2["1m"],
                "close": l2["close"],
            }
        )

    treemap_tree: list[dict[str, Any]] = []
    for l1_name, l1_info in l1_by_name.items():
        kids = children_by_l1.get(l1_name, [])
        total_w = sum(k["value"] for k in kids) if kids else max(100.0, l1_info["mv"])
        node: dict[str, Any] = {
            "name": l1_name,
            "code": l1_info["code"],
            "value": round(total_w, 2),
            "1d": l1_info["1d"],
            "1w": l1_info["1w"],
            "1m": l1_info["1m"],
            "close": l1_info["close"],
        }
        if kids:
            node["children"] = sorted(kids, key=lambda x: x["value"], reverse=True)
        treemap_tree.append(node)

    result["treemap"] = sorted(treemap_tree, key=lambda x: x["value"], reverse=True)
    return result


def get_beijing_today() -> dt.date:
    """获取精确的北京时间当日日期，兼容任何时区下的定时执行。"""
    return dt.datetime.now(ZoneInfo("Asia/Shanghai")).date()


def collect_market_payload(
    cache_dir: Path,
    target_date_arg: str | None = None,
    backfill: bool = False,
    only_trading_day: bool = False,
) -> dict[str, Any]:
    """采集并组装完整 A 股复盘结构化 JSON 数据。"""
    today_bj_dt = get_beijing_today()
    today_bj_str = today_bj_dt.strftime("%Y-%m-%d")

    if only_trading_day and target_date_arg is None and today_bj_dt.weekday() >= 5:
        return {"skipped": True, "reason": f"北京时间今日({today_bj_str})为周末休市，非A股开盘日"}

    _ensure_best_network_route()
    import akshare as ak  # 延迟导入

    start_fetch = (today_bj_dt - dt.timedelta(days=430)).strftime("%Y-%m-%d")
    end_fetch = (today_bj_dt + dt.timedelta(days=1)).strftime("%Y-%m-%d")

    # 1. 抓取 8 大核心指数
    print("[1/4] 正在抓取 8 大核心指数近一年日K与成交额...")
    indices_data: list[dict[str, Any]] = []
    sh_dates: list[str] = []
    sh_df = pd.DataFrame()
    sz_df = pd.DataFrame()

    for idx_cfg in CORE_INDICES:
        df_idx = fetch_single_index_kline(ak, idx_cfg, start_fetch, end_fetch)
        if df_idx.empty:
            raise RuntimeError(f"未能获取到指数 {idx_cfg['name']}({idx_cfg['code']}) 行情数据，请检查网络连通性。")
        if idx_cfg["code"] == "000001":
            sh_df = df_idx.copy()
            sh_dates = df_idx["date"].tolist()
            if only_trading_day and target_date_arg is None and sh_dates and sh_dates[-1] != today_bj_str:
                return {
                    "skipped": True,
                    "reason": f"北京时间今日({today_bj_str})非A股开盘日（最新交易日为 {sh_dates[-1]}），已跳过推送",
                }
        elif idx_cfg["code"] == "399001":
            sz_df = df_idx.copy()
        indices_data.append({"code": idx_cfg["code"], "name": idx_cfg["name"], "raw_df": df_idx})

    if not sh_dates:
        raise RuntimeError("上证指数日线为空，无法确定交易日历。")

    target_date = target_date_arg if (target_date_arg and target_date_arg in sh_dates) else sh_dates[-1]
    target_pos = sh_dates.index(target_date)
    one_year_dates = sh_dates[max(0, target_pos - 249) : target_pos + 1]
    recent_35_dates = sh_dates[max(0, target_pos - 34) : target_pos + 1]

    # 2. 沪深两市成交额 / 成交量 & 同比 / 环比计算（同步带上证收盘便于双轴共振）
    sh_close_map = dict(zip(sh_df["date"], sh_df["close"]))
    merged_vol = pd.merge(
        sh_df[["date", "amount", "volume"]],
        sz_df[["date", "amount", "volume"]],
        on="date",
        suffixes=("_sh", "_sz"),
    )
    merged_vol = merged_vol[merged_vol["date"] <= target_date].sort_values("date").reset_index(drop=True)
    merged_vol["amount_yi"] = (merged_vol["amount_sh"] + merged_vol["amount_sz"]) / 1e8
    merged_vol["volume_yishou"] = (merged_vol["volume_sh"] + merged_vol["volume_sz"]) / 1e10

    today_row = merged_vol.iloc[-1]
    prev_row = merged_vol.iloc[-2] if len(merged_vol) >= 2 else today_row

    target_dt_obj = dt.date.fromisoformat(target_date)
    yoy_target_str = (target_dt_obj - dt.timedelta(days=365)).strftime("%Y-%m-%d")
    yoy_candidates = merged_vol[merged_vol["date"] <= yoy_target_str]
    yoy_row = yoy_candidates.iloc[-1] if not yoy_candidates.empty else merged_vol.iloc[0]

    today_amount = round(_safe_float(today_row["amount_yi"]), 2)
    prev_amount = round(_safe_float(prev_row["amount_yi"]), 2)
    yoy_amount = round(_safe_float(yoy_row["amount_yi"]), 2)

    qoq_diff = round(today_amount - prev_amount, 2)
    qoq_pct = round((qoq_diff / prev_amount) * 100, 2) if prev_amount > 0 else 0.0
    yoy_diff = round(today_amount - yoy_amount, 2)
    yoy_pct = round((yoy_diff / yoy_amount) * 100, 2) if yoy_amount > 0 else 0.0

    vol_1y_df = merged_vol[merged_vol["date"].isin(one_year_dates)]
    turnover_series = [
        {
            "date": r["date"],
            "amount_yi": round(_safe_float(r["amount_yi"]), 2),
            "volume_yishou": round(_safe_float(r["volume_yishou"]), 2),
            "sh_close": round(_safe_float(sh_close_map.get(r["date"], 0)), 2),
        }
        for _, r in vol_1y_df.iterrows()
    ]

    # 3. 整理 8 大指数最近一年 K 线
    indices_out: list[dict[str, Any]] = []
    for item in indices_data:
        df_cut = item["raw_df"][item["raw_df"]["date"].isin(one_year_dates)].sort_values("date")
        last_r = df_cut.iloc[-1]
        first_r = df_cut.iloc[0]
        yr_pct = (
            ((_safe_float(last_r["close"]) / _safe_float(first_r["close"])) - 1) * 100
            if _safe_float(first_r["close"]) > 0
            else 0.0
        )
        klines = [
            {
                "date": r["date"],
                "open": round(_safe_float(r["open"]), 2),
                "close": round(_safe_float(r["close"]), 2),
                "low": round(_safe_float(r["low"]), 2),
                "high": round(_safe_float(r["high"]), 2),
                "volume": round(_safe_float(r["volume"]), 2),
                "amount_yi": round(_safe_float(r["amount"]) / 1e8, 2),
                "pct_chg": round(_safe_float(r["pct_chg"]), 2),
            }
            for _, r in df_cut.iterrows()
        ]
        indices_out.append(
            {
                "code": item["code"],
                "name": item["name"],
                "latest_close": round(_safe_float(last_r["close"]), 2),
                "latest_pct": round(_safe_float(last_r["pct_chg"]), 2),
                "latest_amount_yi": round(_safe_float(last_r["amount"]) / 1e8, 2),
                "year_pct": round(yr_pct, 2),
                "klines": klines,
            }
        )

    # 4. SQLite 缓存与近一年全市场历史补全
    print(f"[2/4] 正在采集 {target_date} 全市场涨跌家数与涨跌停板统计...")
    conn = _init_db(cache_dir / "market_history.db")
    try:
        today_stat = _fetch_today_breadth_and_limits(ak, target_date)
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO daily_breadth (
                trade_date, up_count, down_count, flat_count, total_count, zt_count, dt_count, zb_count, source, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(trade_date) DO UPDATE SET
                up_count=CASE WHEN excluded.total_count > 0 THEN excluded.up_count ELSE daily_breadth.up_count END,
                down_count=CASE WHEN excluded.total_count > 0 THEN excluded.down_count ELSE daily_breadth.down_count END,
                flat_count=CASE WHEN excluded.total_count > 0 THEN excluded.flat_count ELSE daily_breadth.flat_count END,
                total_count=CASE WHEN excluded.total_count > 0 THEN excluded.total_count ELSE daily_breadth.total_count END,
                zt_count=CASE WHEN excluded.zt_count > 0 THEN excluded.zt_count ELSE daily_breadth.zt_count END,
                dt_count=CASE WHEN excluded.dt_count > 0 THEN excluded.dt_count ELSE daily_breadth.dt_count END,
                zb_count=excluded.zb_count,
                source=excluded.source,
                updated_at=excluded.updated_at
            """,
            (
                target_date,
                today_stat["up_count"],
                today_stat["down_count"],
                today_stat["flat_count"],
                today_stat["total_count"],
                today_stat["zt_count"],
                today_stat["dt_count"],
                today_stat["zb_count"],
                today_stat["source"],
                now_iso,
            ),
        )
        conn.commit()

        if backfill:
            _backfill_recent_limit_pools(conn, ak, one_year_dates)
            _backfill_breadth_and_limits_via_tx(conn, cache_dir, ak, one_year_dates)

        hist_rows = conn.execute(
            """
            SELECT trade_date, up_count, down_count, flat_count, total_count, zt_count, dt_count, zb_count
            FROM daily_breadth
            WHERE trade_date >= ? AND trade_date <= ?
            ORDER BY trade_date
            """,
            (one_year_dates[0], target_date),
        ).fetchall()

        breadth_series = []
        limit_series = []
        for r_d, u_c, d_c, f_c, t_c, z_c, dt_c, zb_c in hist_rows:
            sh_cls = round(_safe_float(sh_close_map.get(r_d, 0)), 2)
            if u_c is not None and d_c is not None and (t_c or 0) > 0:
                red_rate = round((u_c / t_c) * 100, 1)
                breadth_series.append(
                    {"date": r_d, "up": u_c, "down": d_c, "flat": f_c or 0, "total": t_c, "red_rate": red_rate, "sh_close": sh_cls}
                )
            if z_c is not None and dt_c is not None:
                limit_series.append({"date": r_d, "zt": z_c, "dt": dt_c, "zb": zb_c or 0, "sh_close": sh_cls})

        t_cnt = today_stat["total_count"] or max(
            today_stat["up_count"] + today_stat["down_count"] + today_stat["flat_count"], 1
        )
        up_pct = round((today_stat["up_count"] / t_cnt) * 100, 2)
        down_pct = round((today_stat["down_count"] / t_cnt) * 100, 2)
        flat_pct = round((today_stat["flat_count"] / t_cnt) * 100, 2)
        zt_pct = round((today_stat["zt_count"] / t_cnt) * 100, 2)
        dt_pct = round((today_stat["dt_count"] / t_cnt) * 100, 2)

        # 5. 申万一、二级行业排名与热力云图
        print("[3/4] 正在采集申万一级与二级行业板块日频数据...")
        industries = _fetch_sw_industry_rankings(conn, cache_dir, ak, target_date, recent_35_dates)
    finally:
        conn.close()

    print("[4/4] 数据采集与聚合完成，正在生成大A专业交互复盘终端...")
    return {
        "meta": {
            "trade_date": target_date,
            "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "is_demo": False,
            "breadth_days": len(breadth_series),
            "limit_days": len(limit_series),
        },
        "turnover": {
            "amount_yi": today_amount,
            "prev_date": str(prev_row["date"]),
            "prev_amount_yi": prev_amount,
            "qoq_diff_yi": qoq_diff,
            "qoq_pct": qoq_pct,
            "yoy_date": str(yoy_row["date"]),
            "yoy_amount_yi": yoy_amount,
            "yoy_diff_yi": yoy_diff,
            "yoy_pct": yoy_pct,
            "series": turnover_series,
        },
        "breadth": {
            "up_count": today_stat["up_count"],
            "down_count": today_stat["down_count"],
            "flat_count": today_stat["flat_count"],
            "total_count": today_stat["total_count"],
            "up_pct": up_pct,
            "down_pct": down_pct,
            "flat_pct": flat_pct,
            "zt_count": today_stat["zt_count"],
            "dt_count": today_stat["dt_count"],
            "zb_count": today_stat["zb_count"],
            "zt_pct": zt_pct,
            "dt_pct": dt_pct,
            "breadth_series": breadth_series,
            "limit_series": limit_series,
        },
        "industries": industries,
        "indices": indices_out,
    }


def build_demo_payload(target_date_arg: str | None = None) -> dict[str, Any]:
    """生成前端联调专用演示数据包（仅用于无外网下检验前端交互，顶部会强制提示模拟标识）。"""
    rng = random.Random(20261125)
    end_dt = dt.date.fromisoformat(target_date_arg) if target_date_arg else dt.date.today()
    dates: list[str] = []
    cur = end_dt - dt.timedelta(days=365)
    while cur <= end_dt:
        if cur.weekday() < 5:
            dates.append(cur.strftime("%Y-%m-%d"))
        cur += dt.timedelta(days=1)
    dates = dates[-245:]

    turnover_series = []
    breadth_series = []
    limit_series = []
    base_amt = 14500.0
    sh_p = 3320.0
    for d in dates:
        sh_p = sh_p * (1 + rng.uniform(-0.018, 0.019))
        base_amt = max(7500.0, min(26000.0, base_amt + rng.uniform(-1200, 1250)))
        vol = base_amt * rng.uniform(0.068, 0.082)
        turnover_series.append(
            {"date": d, "amount_yi": round(base_amt, 2), "volume_yishou": round(vol, 2), "sh_close": round(sh_p, 2)}
        )
        up = rng.randint(1200, 4100)
        flat = rng.randint(60, 180)
        tot = 5320
        down = tot - up - flat
        breadth_series.append(
            {
                "date": d,
                "up": up,
                "down": down,
                "flat": flat,
                "total": tot,
                "red_rate": round(up / tot * 100, 1),
                "sh_close": round(sh_p, 2),
            }
        )
        zt = rng.randint(25, 130)
        dt_cnt = rng.randint(2, 45)
        limit_series.append({"date": d, "zt": zt, "dt": dt_cnt, "zb": rng.randint(10, 45), "sh_close": round(sh_p, 2)})

    last_t = turnover_series[-1]
    prev_t = turnover_series[-2]
    yoy_t = turnover_series[0]
    last_b = breadth_series[-1]
    last_l = limit_series[-1]

    l1_names = [
        "电子", "计算机", "通信", "医药生物", "机械设备", "汽车", "电力设备", "食品饮料",
        "银行", "非银金融", "煤炭", "石油石化", "有色金属", "国防军工", "家用电器", "传媒",
        "农林牧渔", "建筑装饰", "房地产", "基础化工", "公用事业", "交通运输",
    ]
    l2_names = [
        "半导体", "消费电子", "软件开发", "IT服务", "通信设备", "化学制药", "医疗器械",
        "自动化设备", "汽车零部件", "电池", "光伏设备", "白酒", "证券", "国有大型银行",
        "煤炭开采", "工业金属", "贵金属", "航空装备", "游戏", "影视院线", "电网设备", "算力服务",
    ]

    def _mock_ind(names: list[str]) -> dict[str, Any]:
        periods = {}
        for pk, scale in (("1d", 1.0), ("1w", 2.8), ("1m", 6.5)):
            items = [
                {
                    "name": nm,
                    "code": f"801{i:03d}",
                    "pct": round(rng.uniform(-4.5, 5.2) * scale, 2),
                    "close": round(rng.uniform(1200, 6800), 2),
                }
                for i, nm in enumerate(names)
            ]
            periods[pk] = {
                "top_up": sorted(items, key=lambda x: x["pct"], reverse=True)[:10],
                "top_down": sorted(items, key=lambda x: x["pct"])[:10],
            }
        return {"label": "演示行业", "total_industries": len(names), "periods": periods}

    treemap = [
        {
            "name": nm,
            "code": f"801{i:03d}",
            "value": round(rng.uniform(3000, 25000), 2),
            "1d": round(rng.uniform(-5, 5), 2),
            "1w": round(rng.uniform(-10, 10), 2),
            "1m": round(rng.uniform(-20, 20), 2),
            "close": round(rng.uniform(1500, 8000), 2),
            "children": [
                {
                    "name": f"{nm}细分A",
                    "code": f"801{i:02d}1",
                    "value": round(rng.uniform(1200, 12000), 2),
                    "1d": round(rng.uniform(-6, 6), 2),
                    "1w": round(rng.uniform(-12, 12), 2),
                    "1m": round(rng.uniform(-22, 22), 2),
                    "close": 3000.0,
                }
            ],
        }
        for i, nm in enumerate(l1_names[:12])
    ]

    indices_out = []
    base_prices = {
        "000001": 3320.0, "399001": 10680.0, "000016": 2650.0, "000300": 3920.0,
        "000905": 5840.0, "000852": 6120.0, "399006": 2210.0, "000688": 985.0,
    }
    for cfg in CORE_INDICES:
        p = base_prices[cfg["code"]]
        klines = []
        for d in dates:
            chg = rng.uniform(-0.025, 0.026)
            op = p * (1 + rng.uniform(-0.008, 0.008))
            cl = p * (1 + chg)
            hi = max(op, cl) * (1 + rng.uniform(0.001, 0.012))
            lo = min(op, cl) * (1 - rng.uniform(0.001, 0.012))
            klines.append(
                {
                    "date": d,
                    "open": round(op, 2),
                    "close": round(cl, 2),
                    "low": round(lo, 2),
                    "high": round(hi, 2),
                    "volume": round(rng.uniform(1.2e8, 5.5e8), 2),
                    "amount_yi": round(rng.uniform(650, 4800), 2),
                    "pct_chg": round(((cl / p) - 1) * 100, 2),
                }
            )
            p = cl
        yr_pct = round(((klines[-1]["close"] / klines[0]["close"]) - 1) * 100, 2)
        indices_out.append(
            {
                "code": cfg["code"],
                "name": cfg["name"],
                "latest_close": klines[-1]["close"],
                "latest_pct": klines[-1]["pct_chg"],
                "latest_amount_yi": klines[-1]["amount_yi"],
                "year_pct": yr_pct,
                "klines": klines,
            }
        )

    return {
        "meta": {
            "trade_date": dates[-1],
            "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "is_demo": True,
            "breadth_days": len(breadth_series),
            "limit_days": len(limit_series),
        },
        "turnover": {
            "amount_yi": last_t["amount_yi"],
            "prev_date": prev_t["date"],
            "prev_amount_yi": prev_t["amount_yi"],
            "qoq_diff_yi": round(last_t["amount_yi"] - prev_t["amount_yi"], 2),
            "qoq_pct": round(((last_t["amount_yi"] / prev_t["amount_yi"]) - 1) * 100, 2),
            "yoy_date": yoy_t["date"],
            "yoy_amount_yi": yoy_t["amount_yi"],
            "yoy_diff_yi": round(last_t["amount_yi"] - yoy_t["amount_yi"], 2),
            "yoy_pct": round(((last_t["amount_yi"] / yoy_t["amount_yi"]) - 1) * 100, 2),
            "series": turnover_series,
        },
        "breadth": {
            "up_count": last_b["up"],
            "down_count": last_b["down"],
            "flat_count": last_b["flat"],
            "total_count": last_b["total"],
            "up_pct": round(last_b["up"] / last_b["total"] * 100, 2),
            "down_pct": round(last_b["down"] / last_b["total"] * 100, 2),
            "flat_pct": round(last_b["flat"] / last_b["total"] * 100, 2),
            "zt_count": last_l["zt"],
            "dt_count": last_l["dt"],
            "zb_count": last_l["zb"],
            "zt_pct": round(last_l["zt"] / last_b["total"] * 100, 2),
            "dt_pct": round(last_l["dt"] / last_b["total"] * 100, 2),
            "breadth_series": breadth_series,
            "limit_series": limit_series,
        },
        "industries": {
            "L1": {**_mock_ind(l1_names), "label": "一级行业（申万）"},
            "L2": {**_mock_ind(l2_names), "label": "二级行业（申万）"},
            "treemap": treemap,
        },
        "indices": indices_out,
    }
