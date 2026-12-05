# rust_fetch — pyo3 并发抓取扩展

用 pyo3 把 tokio + reqwest 并发抓取封装成 Python 模块 `us_options_fetch`，
替换 `options_cli.get_options_batch` 的串行实现。

## 为什么

`get_options_batch` 原本用 for 循环逐标的抓取 + `time.sleep(delay)` 限流，
5 个标的约 3.8s。改成 Rust 异步并发后约 0.6s，约 6x 提速。

## 构建

```bash
cd rust_fetch
maturin build --release --interpreter <python路径>
pip install target/wheels/us_options_fetch-*.whl
```

或开发模式直接安装进当前环境：

```bash
maturin develop --release
```

## 用法

VIX / historical chart data can also use the same native HTTP client:

```python
import us_options_fetch

chart = us_options_fetch.fetch_chart("^VIX", range="10d", interval="1d", timeout=20.0)
```

`python fetch_vix.py` prefers this function when available and falls back to
Python Requests with standard TLS verification otherwise. Older native wheels
without `fetch_chart` continue to work with the fallback.

For the daily market report, rebuild the extension to use the chart batch API:

```python
batch = us_options_fetch.fetch_chart_batch(
    ["^DJI", "^GSPC", "SPY", "XLK"],
    ["5d", "ytd"],
    max_concurrency=5,
)
quote_chart = batch["SPY"]["5d"]
```

Each symbol/range pair independently returns a raw Yahoo chart response or an
error dictionary. A single Reqwest client shares connections across the batch;
Tokio limits in-flight requests and PyO3 releases the GIL during network I/O.
Transient failures are retried once, but HTTP 429 is returned without an
immediate retry. Older wheels fall back to Python.

```python
import us_options_fetch

# 返回 {symbol: 原始期权链 JSON 或 {"error": ...}}
raw = us_options_fetch.fetch_raw_options_batch(
    ["SPY", "QQQ", "AAPL", "NVDA", "TSLA"],
    expiry=None,  # 可选，Unix 时间戳
    timeout=20.0,  # 每请求超时（秒）
    max_concurrency=5,  # 并发上限（限流）
)
```

`options_cli.get_options_batch` 会在扩展可用时自动走这条并发路径，
扩展缺失或整体失败时回退到串行实现，保持向后兼容。

## 实现要点

- `reqwest::Client` 开启 `cookie_store`，复用同一 session 拿 crumb：
  先访问 `fc.yahoo.com` 建立 cookie，再请求 crumb token
- 并发用 `futures::stream::iter(...).buffer_unordered(n)` 限制在飞请求数
- 用独立 `tokio::runtime::Runtime` + `block_on` 执行，避免依赖 pyo3 的
  async 桥接（后者需要额外 feature）
- `serde_json::Value` 递归转 Python 对象，失败标的独立返回 error dict
