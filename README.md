# US Options Data Fetcher

## Browser dashboard (optional)

The local dashboard uses the same Yahoo Finance fetcher and parser as the CLI.
It includes an expiration picker, quote and volume summaries, sortable call/put
tables, and filters for strikes, volume, open interest, IV and moneyness.

```bash
python -m pip install -e ".[dashboard]"
python -m dashboard
```

Open [http://127.0.0.1:5917](http://127.0.0.1:5917). Use
`python -m dashboard --port 5918` if the default port is occupied.
The server binds to localhost only; no server is required for CLI use.
Data is best-effort and may be delayed; missing Greeks are not reliable zeros.

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)

直接从 [Yahoo Finance](https://finance.yahoo.com/) 获取美股期权链数据，输出结构化 JSON 摘要的独立 CLI 工具。

无需启动 Flask 服务器，无需 API Key，可直接在自动化任务、日报脚本或命令行中调用。

## 功能

- 获取最近到期日（或指定到期日）的完整期权链
- 计算 Put/Call Ratio、总成交量/未平仓量、平均隐含波动率
- 识别成交量最大、未平仓量最大、IV 最高的 Call/Put 合约
- 检测异常高 IV 合约
- 单标的查询与批量查询（自动限速，避免被限流）
- 同时输出标的现价与当日涨跌幅

## 安装

```bash
git clone https://github.com/chenyuan99/us-options-data.git
cd us-options-data
```

依赖：Python 3.9+ 和 `requests`。推荐安装开发与测试依赖：

```bash
python -m pip install -e ".[test]"
```

### 使用 uv（推荐）

项目支持 [uv](https://docs.astral.sh/uv/) 管理依赖，`pyproject.toml` 用
`[dependency-groups]`（PEP 735）声明了 `dev` 组：

```bash
uv sync --all-groups   # 创建 .venv 并安装依赖（含 ruff/pytest）
uv run options_cli.py --symbol SPY
uv run pytest          # 运行测试
```

### 代码检查与格式化（ruff）

```bash
uv run ruff check .          # lint
uv run ruff check . --fix    # 自动修复
uv run ruff format .         # 格式化
```

CI（`.github/workflows/ci.yml`）会在 push/PR 时自动运行 ruff check、format
检查、跨 Python 版本（3.9 / 3.12）的测试和 Rust PyO3 wheel 构建及测试。

## 用法

### 单个标的

```bash
python options_cli.py --symbol SPY
```

### 批量查询

```bash
python options_cli.py --symbols SPY,QQQ,AAPL,NVDA,TSLA
```

安装可选的 Rust PyO3 扩展后，批量摘要自动并发抓取（默认最多 5 个请求）。
单标的和 `--raw` 保持 Python 路径；扩展缺失或整体失败时自动回退。
构建、安装及 chart API 说明见 [rust_fetch/README.md](rust_fetch/README.md)。

### VIX 与美股日报

```bash
python fetch_vix.py
python daily_report/fetch_indices_1d.py
python daily_report/fetch_yf_quotes_v3.py
python daily_report/build_yf_sector_heatmap.py
```

VIX 优先使用 Rust chart API，指数、行情及 ETF 热力图使用可选的并发 chart API；
旧版扩展或无扩展时依然可使用 Python。详见 [daily_report/README.md](daily_report/README.md)。

### 指定到期日（ISO 日期或 Unix 时间戳）

```bash
python options_cli.py --symbol SPY --expiry 2025-01-01
```

### 输出原始完整期权链

```bash
python options_cli.py --symbol SPY --raw
```

### 网络和批量控制

```bash
python options_cli.py --symbols SPY,QQQ,AAPL --timeout 30 --delay 1
```

`--timeout` 控制每次网络请求的超时秒数；`--delay` 控制 Python 串行路径的批量间隔。
如需调整原生并发数，可调用 Python API `get_options_batch(..., max_concurrency=5)`。

## 输出示例

```json
{
  "symbol": "SPY",
  "fetched_at_utc": "2026-08-25T14:30:00Z",
  "underlying_market_time_utc": "2026-08-25T20:00:00Z",
  "data_source": "Yahoo Finance",
  "underlying_price": 776.34,
  "underlying_change_pct": -0.2,
  "current_expiry": "2026-08-17",
  "num_calls": 111,
  "num_puts": 130,
  "total_call_volume": 515981,
  "total_put_volume": 637181,
  "total_volume": 1153162,
  "total_oi": 190293,
  "put_call_ratio": 1.235,
  "avg_iv": 31.1,
  "volume_leader_call": {
    "type": "call",
    "strike": 777.0,
    "expiry": "2026-08-17",
    "volume": 107271,
    "open_interest": 2098,
    "iv": 4.8,
    "last_price": 1.04
  },
  ...
}
```

完整字段说明见 [references/output-fields.md](./references/output-fields.md)。

## Put/Call Ratio 解读

| 范围 | 含义 |
|------|------|
| < 0.7 | 偏多情绪（看涨期权交易活跃） |
| 0.7 - 1.0 | 中性 |
| > 1.0 | 偏空情绪（看跌期权交易活跃） |
| > 1.5 | 可能过度恐慌，反向指标 |

## 项目结构

```
us-options-data/
├── options_cli.py      # 主 CLI 工具
├── fetch_vix.py        # VIX 行情
├── rust_fetch/         # 可选 PyO3 并发抓取扩展
├── daily_report/       # 日报行情、热力图和归档工具
├── dashboard/          # 可选期权浏览器看板
├── summarize_polars.py # polars 向量化对照实现（可选，学习用）
├── SKILL.md            # Codex Skill 定义
├── agents/openai.yaml  # Codex UI 元数据
├── pyproject.toml      # 依赖与测试配置
├── tests/              # 无网络单元测试
├── README.md           # 本文件
└── references/
    └── output-fields.md
```

## polars 对照实现（学习用）

`summarize_polars.py` 用 [polars](https://pola.rs/) 向量化重写了
`options_cli.summarize_options` 的聚合逻辑，输出字段与原版**完全一致**。
它作为可选模块存在，方便学习 polars 的表达式写法：

- `pl.DataFrame(list_of_dicts)` 直接从合约字典推断 schema；
- `group_by("type").agg(...)` 一条表达式同时算 call/put 两个方向的总量；
- `filter / sort / head / select` 链式替代手写 for 循环；
- 布尔掩码 `pl.col("iv") > 2 * avg` 天然向量化。

```python
from options_cli import parse_options
from summarize_polars import summarize_options_polars

parsed = parse_options(raw_yahoo_response)
summary = summarize_options_polars(parsed)  # 与 summarize_options 等价
```

安装 polars 依赖：

```bash
python -m pip install -e ".[polars]"
```

> 默认路径 `options_cli.py` 仅依赖 `requests`，保持轻量；polars 仅作为可选
> optional dependency，不影响主路径。

## 使用场景

- 美股日报自动化：获取 SPY/QQQ/AAPL/NVDA/TSLA 期权摘要
- 期权市场情绪监控：通过 P/C Ratio 和 IV 判断多空情绪
- 量化研究：获取标准化 JSON 数据用于后续分析

## 免责声明

数据来源于 Yahoo Finance 的非官方接口，可能延迟、缺失或临时不可用。请核对 `fetched_at_utc` 和到期日；数据仅供学习与参考，不构成投资建议，也不应作为唯一交易依据。

## 测试

```bash
python -m pytest
```

## License

MIT
