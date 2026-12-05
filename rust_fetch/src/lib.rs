//! pyo3 扩展：并发抓取 Yahoo Finance 期权链和行情图表。
//!
//! `fetch_raw_options_batch` 用 tokio + reqwest 并发抓取
//! 多个标的的原始期权链 JSON，替换 `options_cli.get_options_batch` 的
//! 串行实现。
//!
//! 返回值是与 Python 端 `fetch_raw_options` 完全一致的 dict：
//!   - 成功：原始 Yahoo 期权链 JSON（含 optionChain 字段）
//!   - 失败：{"error": ..., "error_code": ..., "retryable": bool}
//! `fetch_chart` / `fetch_chart_batch` 同样支持 Yahoo chart API。

use std::collections::BTreeSet;
use std::time::Duration;

use futures::StreamExt;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use serde_json::Value;

const UA: &str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36";

const CONSENT_URL: &str = "https://fc.yahoo.com";
const CRUMB_URL: &str = "https://query2.finance.yahoo.com/v1/test/getcrumb";
const OPTIONS_URL: &str = "https://query2.finance.yahoo.com/v7/finance/options/";
const CHART_URL: &str = "https://query1.finance.yahoo.com/v8/finance/chart/";

fn build_client() -> Result<reqwest::Client, reqwest::Error> {
    reqwest::Client::builder()
        .user_agent(UA)
        .gzip(true)
        .brotli(true)
        .deflate(true)
        .cookie_store(true)
        .tcp_keepalive(Duration::from_secs(30))
        .build()
}

async fn fetch_chart_one(
    client: &reqwest::Client,
    symbol: &str,
    range: &str,
    interval: &str,
    timeout: Duration,
) -> Value {
    let mut url = reqwest::Url::parse(CHART_URL).expect("fixed chart URL");
    url.path_segments_mut()
        .expect("chart URL supports paths")
        .pop_if_empty()
        .push(symbol);
    // One retry for transient failures; do not automatically retry HTTP 429.
    for attempt in 0..2 {
        let value = match client
            .get(url.clone())
            .query(&[("range", range), ("interval", interval)])
            .timeout(timeout)
            .send()
            .await
        {
            Ok(resp) => {
                let status = resp.status();
                if !status.is_success() {
                    error_json(
                        if status.as_u16() == 429 {
                            "rate_limited"
                        } else {
                            "http_error"
                        },
                        &format!("Yahoo Finance returned HTTP {status}"),
                        status.as_u16() == 429 || status.is_server_error(),
                    )
                } else {
                    resp.json::<Value>().await.unwrap_or_else(|_| {
                        error_json(
                            "invalid_response",
                            "Yahoo Finance returned invalid JSON",
                            true,
                        )
                    })
                }
            }
            Err(_) => error_json("network_error", "Network request failed", true),
        };
        if attempt == 1 || value["retryable"] != true || value["error_code"] == "rate_limited" {
            return value;
        }
        tokio::time::sleep(Duration::from_millis(500)).await;
    }
    unreachable!()
}

fn chart_timeout(timeout: f64) -> PyResult<Duration> {
    if !timeout.is_finite() || timeout <= 0.0 {
        return Err(PyValueError::new_err("positive finite timeout required"));
    }
    Duration::try_from_secs_f64(timeout).map_err(|_| PyValueError::new_err("timeout out of range"))
}

/// Fetch chart data without the options endpoint's crumb handshake.
#[pyfunction]
#[pyo3(signature = (symbol, range="10d", interval="1d", timeout=20.0))]
fn fetch_chart(
    py: Python<'_>,
    symbol: &str,
    range: &str,
    interval: &str,
    timeout: f64,
) -> PyResult<PyObject> {
    let symbol = symbol.trim().to_uppercase();
    if symbol.is_empty() || range.trim().is_empty() || interval.trim().is_empty() {
        return Err(PyValueError::new_err(
            "symbol, range and interval must not be empty",
        ));
    }
    let timeout = chart_timeout(timeout)?;
    let result = py.allow_threads(|| {
        let rt = tokio::runtime::Runtime::new()
            .map_err(|e| PyValueError::new_err(format!("failed to start tokio runtime: {e}")))?;
        rt.block_on(async {
            let client = build_client()
                .map_err(|e| PyValueError::new_err(format!("failed to build client: {e}")))?;
            Ok::<Value, PyErr>(fetch_chart_one(&client, &symbol, range, interval, timeout).await)
        })
    })?;
    Ok(serde_json_to_py(py, &result))
}

/// Fetch each symbol/range pair using one client, bounded concurrency and no Python GIL.
/// Returns {symbol: {range: raw chart JSON or structured error}}.
#[pyfunction]
#[pyo3(signature = (symbols, ranges, interval="1d", timeout=20.0, max_concurrency=5))]
fn fetch_chart_batch(
    py: Python<'_>,
    symbols: Vec<String>,
    ranges: Vec<String>,
    interval: &str,
    timeout: f64,
    max_concurrency: usize,
) -> PyResult<PyObject> {
    let symbols: BTreeSet<_> = symbols.iter().map(|s| s.trim().to_uppercase()).collect();
    let ranges: BTreeSet<_> = ranges.iter().map(|r| r.trim().to_string()).collect();
    if symbols.is_empty()
        || symbols.contains("")
        || ranges.is_empty()
        || ranges.contains("")
        || interval.trim().is_empty()
        || max_concurrency == 0
    {
        return Err(PyValueError::new_err(
            "nonempty symbols, ranges, interval and positive concurrency required",
        ));
    }
    let timeout = chart_timeout(timeout)?;
    let result = py.allow_threads(|| {
        let rt = tokio::runtime::Runtime::new()
            .map_err(|e| PyValueError::new_err(format!("failed to start tokio runtime: {e}")))?;
        rt.block_on(async {
            let client = build_client()
                .map_err(|e| PyValueError::new_err(format!("failed to build client: {e}")))?;
            let pairs = symbols
                .iter()
                .flat_map(|s| ranges.iter().map(move |r| (s, r)));
            let results: Vec<_> = futures::stream::iter(pairs)
                .map(|(symbol, range)| {
                    let client = &client;
                    async move {
                        let value = fetch_chart_one(client, symbol, range, interval, timeout).await;
                        (symbol, range, value)
                    }
                })
                .buffer_unordered(max_concurrency)
                .collect()
                .await;
            let mut map = serde_json::Map::new();
            for (symbol, range, value) in results {
                let entry = map
                    .entry(symbol.clone())
                    .or_insert_with(|| serde_json::json!({}));
                entry[range] = value;
            }
            Ok::<Value, PyErr>(Value::Object(map))
        })
    })?;
    Ok(serde_json_to_py(py, &result))
}

/// 单个标的的抓取结果：原始 JSON 或错误。
async fn fetch_one(
    client: &reqwest::Client,
    crumb: &str,
    symbol: &str,
    expiry: Option<i64>,
    timeout: Duration,
) -> Value {
    let mut params: Vec<(&str, String)> = vec![("crumb", crumb.to_string())];
    if let Some(e) = expiry {
        params.push(("date", e.to_string()));
    }

    let resp = match client
        .get(format!("{OPTIONS_URL}{}", symbol.to_uppercase()))
        .query(&params)
        .timeout(timeout)
        .send()
        .await
    {
        Ok(r) => r,
        Err(_) => {
            return error_json("network_error", "Network request failed", true);
        }
    };

    let status = resp.status();
    match resp.json::<Value>().await {
        Ok(v) if status.is_success() => v,
        Ok(_) => error_json(
            "http_error",
            &format!("Yahoo Finance returned HTTP {status}"),
            false,
        ),
        Err(_) => error_json(
            "invalid_response",
            "Yahoo Finance returned invalid JSON",
            true,
        ),
    }
}

fn error_json(code: &str, message: &str, retryable: bool) -> Value {
    serde_json::json!({
        "error": message,
        "error_code": code,
        "retryable": retryable,
    })
}

/// 获取 crumb token（先访问 consent 页拿 cookie，再取 crumb）。
async fn get_crumb(client: &reqwest::Client, timeout: Duration) -> Option<String> {
    for _ in 0..3 {
        // Step 1: 访问 consent 页建立 cookie（失败不阻塞）
        let _ = client.get(CONSENT_URL).timeout(timeout).send().await;
        // Step 2: 取 crumb
        if let Ok(resp) = client.get(CRUMB_URL).timeout(timeout).send().await {
            if resp.status().is_success() {
                if let Ok(text) = resp.text().await {
                    let t = text.trim();
                    if !t.is_empty() && !t.contains('<') {
                        return Some(t.to_string());
                    }
                }
            }
        }
        tokio::time::sleep(Duration::from_millis(500)).await;
    }
    None
}

/// Python 入口：并发抓取一批标的的原始期权链。
#[pyfunction]
#[pyo3(signature = (symbols, expiry=None, timeout=15.0, max_concurrency=5))]
fn fetch_raw_options_batch(
    py: Python<'_>,
    symbols: Vec<String>,
    expiry: Option<i64>,
    timeout: f64,
    max_concurrency: usize,
) -> PyResult<Py<PyDict>> {
    if symbols.is_empty() {
        return Err(PyValueError::new_err("symbols must not be empty"));
    }
    if max_concurrency == 0 {
        return Err(PyValueError::new_err("max_concurrency must be > 0"));
    }
    let timeout = Duration::from_secs_f64(timeout.max(1.0));

    // 用独立的 tokio runtime 执行异步抓取，避免依赖 pyo3 的 async 桥接。
    let rt = tokio::runtime::Runtime::new()
        .map_err(|e| PyValueError::new_err(format!("failed to start tokio runtime: {e}")))?;

    rt.block_on(async move {
        let client = build_client()
            .map_err(|e| PyValueError::new_err(format!("failed to build client: {e}")))?;

        let crumb = get_crumb(&client, timeout).await;
        let crumb = match crumb {
            Some(c) => c,
            None => {
                let results: Vec<(String, Value)> = symbols
                    .iter()
                    .map(|s| {
                        (
                            s.to_uppercase(),
                            error_json(
                                "auth_failed",
                                "Failed to obtain Yahoo Finance crumb token",
                                true,
                            ),
                        )
                    })
                    .collect();
                return Ok(value_vec_to_pydict(py, results));
            }
        };

        let results: Vec<(String, Value)> = futures::stream::iter(symbols.iter().cloned())
            .map(|sym| {
                let client = &client;
                let crumb = &crumb;
                async move {
                    let v = fetch_one(client, crumb, &sym, expiry, timeout).await;
                    (sym.to_uppercase(), v)
                }
            })
            .buffer_unordered(max_concurrency)
            .collect()
            .await;

        Ok(value_vec_to_pydict(py, results))
    })
}

/// 把 Vec<(String, Value)> 转成 Python dict。
fn value_vec_to_pydict(py: Python<'_>, items: Vec<(String, Value)>) -> Py<PyDict> {
    let dict = PyDict::new(py);
    for (k, v) in items {
        let obj = serde_json_to_py(py, &v);
        dict.set_item(k, obj).ok();
    }
    dict.into()
}

/// 递归把 serde_json::Value 转成 Python 对象。
fn serde_json_to_py(py: Python<'_>, v: &Value) -> PyObject {
    match v {
        Value::Null => py.None(),
        Value::Bool(b) => b.into_py(py),
        Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                i.into_py(py)
            } else if let Some(f) = n.as_f64() {
                f.into_py(py)
            } else {
                py.None()
            }
        }
        Value::String(s) => s.into_py(py),
        Value::Array(arr) => {
            let list: Vec<PyObject> = arr.iter().map(|x| serde_json_to_py(py, x)).collect();
            list.into_py(py)
        }
        Value::Object(map) => {
            let d = PyDict::new(py);
            for (k, val) in map {
                d.set_item(k, serde_json_to_py(py, val)).ok();
            }
            d.into()
        }
    }
}

#[pymodule]
fn us_options_fetch(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(fetch_raw_options_batch, m)?)?;
    m.add_function(wrap_pyfunction!(fetch_chart, m)?)?;
    m.add_function(wrap_pyfunction!(fetch_chart_batch, m)?)?;
    Ok(())
}
