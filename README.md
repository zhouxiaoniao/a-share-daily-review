# A股每日收盘复盘可交互网页 Skill（WorkBuddy / DeepSeek 适配版）

本技能包专为 **Windows 桌面端 WorkBuddy（适配 DeepSeek 底座）** 设计，通过本地 Python 脚本从公开行情接口抓取真实 A 股交易数据，配合本地 SQLite 历史滚动缓存，在每个 A 股开盘日 **北京时间 16:00** 生成单文件可交互 HTML 复盘看板。

> **测试用户 3 步快速上手（3 分钟完成，支持今日 16:00 自动推送测试）**
>
> 1. **导入 WorkBuddy**：打开 WorkBuddy 左侧「技能中心」→ 选择「从 Git 仓库导入」直接粘贴本仓库 HTTPS 地址；或者点击本页右上角 `Code` → `Download ZIP`，在 WorkBuddy「导入技能 / 上传 ZIP」中上传解压即用。
> 2. **安装依赖（仅首次）**：进入本地技能目录（通常位于 `C:\Users\<用户名>\.workbuddy\skills\a-share-daily-review`），**双击运行 `setup_windows.bat`**，等待 `.venv` 创建和依赖安装完成（约 1~2 分钟）。
> 3. **配置每日 16:00 自动运行**：在 WorkBuddy 新建定时任务，时间设为 **每天 16:00（北京时间）**，指令可直接复制：
>    `运行 a-share-daily-review 技能脚本：在技能目录执行 .venv\Scripts\python.exe scripts\main.py --only-trading-day，若今日为A股开盘日则读取生成的 summary JSON 并按 SKILL.md 输出收盘复盘总结与 HTML 路径；若输出 SKIPPED_NON_TRADING_DAY 则说明非开盘日，直接跳过不推送。`
>
> *说明：仓库内已预置 `cache/` 近一年 A 股历史底座，导入即可直接画出 250 天成交额、涨跌家数与涨跌停趋势，无需苦等漫长全量补齐。*

## 功能清单

1. **沪深两市成交监测**：当天沪深两市成交额、较前一交易日（环比）与较去年同期（同比）增减额及比例、近一年每日成交额/成交量可切换折线图。
2. **市场宽度与涨跌分布**：当天上涨/下跌/平盘公司数量与比例、近一年每日上涨/下跌公司数量双折线图。
3. **涨跌停情绪监测**：当天涨停/跌停公司数量与比例、近一年每日涨停/跌停公司数量双折线图。
4. **行业板块风云榜（一级 & 二级分开展示）**：基于标准申万一级行业（31个）与申万二级行业，分别独立展示 **当日 / 近一周（5日）/ 近一个月（20日）** 涨幅前十与跌幅前十（图表+明细表交互），并支持申万一级套二级热力云图下钻。
5. **8 大核心指数近一年日 K 线**：上证指数 `000001`、深证成指 `399001`、上证50 `000016`、沪深300 `000300`、中证500 `000905`、中证1000 `000852`、创业板指 `399006`、科创50 `000688`，支持均线切换、区间滑块及 8 指数同屏对比视图。

---

## 目录结构

```text
a-share-daily-review/
├── SKILL.md                             # WorkBuddy 技能核心指令（已针对 DeepSeek 优化）
├── README.md                            # 安装与使用说明
├── requirements.txt                     # Python 依赖包
├── setup_windows.bat                    # Windows 一键初始化虚拟环境脚本
├── run_daily_review.bat                 # Windows 一键运行（可对接系统计划任务）
├── assets/
│   └── echarts.min.js                   # 离线 ECharts 5.5.1（保证生成纯离线单文件 HTML）
├── cache/                               # 预置近一年历史行情与行业映射 SQLite/JSON 缓存
├── scripts/
│   ├── fetch_market_data.py             # 公开行情抓取 + SQLite 滚动缓存引擎
│   ├── render_html.py                   # 单文件可交互 ECharts HTML 渲染器
│   └── main.py                          # CLI 主入口（支持 --only-trading-day）
└── references/
    └── workbuddy_schedule_guide.md      # WorkBuddy 每天 16:00 定时任务配置说明
```

---

## Windows 完整部署与说明

### 第一步：导入技能到 WorkBuddy
- **方式 A（Git 仓库导入，推荐）**：在 WorkBuddy 技能管理选择「从 Git 仓库导入」，直接粘贴本公开仓库 HTTPS 地址。
- **方式 B（ZIP 上传导入）**：点击本仓库右上角 **`Code` → `Download ZIP`** 下载压缩包，在 WorkBuddy 左侧「技能中心 → 导入技能 / 上传 ZIP」中上传即可（GitHub 导出的压缩包根目录内已直接包含 `SKILL.md`）。

### 第二步：在 Windows 安装运行环境（仅首次需要）
1. 确保电脑已安装 **Python 3.9+**（安装时请勾选 `Add Python to PATH`）。
2. 进入本地技能目录（例如 `C:\Users\<你的用户名>\.workbuddy\skills\a-share-daily-review`），双击运行 **`setup_windows.bat`**。
   脚本会自动创建 `.venv` 虚拟环境并安装 `akshare`、`pandas`、`requests`、`tzdata` 依赖。

### 第三步：历史缓存说明（已预置近一年底座）
仓库内 `cache/market_history.db` 已预置近一年（约 250 个交易日）A股成交额、涨跌家数、涨跌停与行业历史数据，**首次测试无需漫长等待**，每天下午 16:00 运行仅需抓取当日增量（约 10~25 秒）。
如后续清空了缓存需要重新全量补齐，可在技能目录执行：
```cmd
.venv\Scripts\python.exe scripts\main.py --backfill
```

### 第四步：在 WorkBuddy 对话或定时任务中使用
- 对话触发：在 WorkBuddy 对话框输入 `帮我生成今天的A股收盘复盘网页`；
- 自动触发：按 [references/workbuddy_schedule_guide.md](references/workbuddy_schedule_guide.md) 配置每天北京时间 **16:00** 自动运行（配合 `--only-trading-day` 参数自动跳过非开盘日）。
- 生成的 HTML 默认保存在技能目录下的 `output/` 文件夹中（如 `output/A股每日复盘_YYYY-MM-DD.html`），双击即可用 Chrome / Edge 浏览器打开交互。
