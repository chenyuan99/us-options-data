# Options CLI Output Fields Reference

## 完整输出示例

### 单标的摘要

```json
{
  "symbol": "SPY",
  "fetched_at_utc": "2026-08-25T14:30:00Z",
  "underlying_market_time_utc": "2026-08-25T20:00:00Z",
  "data_source": "Yahoo Finance",
  "underlying_price": 776.34,
  "underlying_change_pct": -0.2,
  "current_expiry": "2026-08-17",
  "num_expiries": 29,
  "num_calls": 111,
  "num_puts": 130,
  "total_call_volume": 515981,
  "total_put_volume": 637181,
  "total_call_oi": 90437,
  "total_put_oi": 99856,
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
  "volume_leader_put": {
    "type": "put",
    "strike": 776.0,
    "expiry": "2026-08-17",
    "volume": 102027,
    "open_interest": 4498,
    "iv": 6.2,
    "last_price": 1.55
  },
  "oi_leader_call": {
    "type": "call",
    "strike": 780.0,
    "expiry": "2026-08-17",
    "volume": 61398,
    "open_interest": 7568,
    "iv": 5.1,
    "last_price": 0.29
  },
  "oi_leader_put": {
    "type": "put",
    "strike": 775.0,
    "expiry": "2026-08-17",
    "volume": 77088,
    "open_interest": 5676,
    "iv": 6.2,
    "last_price": 1.15
  },
  "highest_iv_call": {
    "type": "call",
    "strike": 645.0,
    "expiry": "2026-08-17",
    "volume": 0,
    "open_interest": 4,
    "iv": 112.4,
    "last_price": 124.1
  },
  "highest_iv_put": {
    "type": "put",
    "strike": 500.0,
    "expiry": "2026-08-17",
    "volume": 2,
    "open_interest": 12,
    "iv": 137.5,
    "last_price": 0.01
  },
  "abnormal_high_iv": [
    {
      "type": "put",
      "strike": 500.0,
      "iv": 137.5,
      "volume": 2,
      "open_interest": 12,
      "expiry": "2026-08-17"
    }
  ]
}
```

## 字段详细说明

### underlying (标的信息)

| 字段 | 说明 |
|------|------|
| `symbol` | 标的代码，如 SPY、AAPL |
| `underlying_price` | 标的最新价格 |
| `underlying_change_pct` | 标的当日涨跌幅(%) |
| `fetched_at_utc` | 工具完成摘要计算的 UTC 时间；不是行情时间 |
| `underlying_market_time_utc` | Yahoo 返回的标的行情时间；缺失时为 `null` |
| `data_source` | 当前固定为 `Yahoo Finance` |

### expiry (到期日)

| 字段 | 说明 |
|------|------|
| `current_expiry` | 当前返回数据的到期日 |
| `num_expiries` | 可用到期日总数 |

### volume & OI (成交量与未平仓量)

| 字段 | 说明 |
|------|------|
| `total_call_volume` | 所有看涨合约成交量之和 |
| `total_put_volume` | 所有看跌合约成交量之和 |
| `total_volume` | 总成交量(call + put) |
| `total_call_oi` | 所有看涨合约未平仓量之和 |
| `total_put_oi` | 所有看跌合约未平仓量之和 |
| `total_oi` | 总未平仓量(call + put) |

### Put/Call Ratio

- `put_call_ratio` = `total_put_volume` / `total_call_volume`
- `null` 当 `total_call_volume` 为 0 时
- **> 1.0**：看跌情绪偏重
- **< 0.7**：看涨情绪偏重

### avg_iv (平均隐含波动率)

- 所有 IV > 0 的合约的简单平均值
- 单位：百分比(%)
- 深度虚值合约的极端 IV 会拉高平均值
- 该值不是 ATM IV、期限结构指标或 VIX 类指标

## 错误对象

失败时会返回 `error`；部分错误还包含 `error_code`、`retryable` 或截断后的 `detail`。批量模式中每个标的独立返回成功结果或错误对象；部分标的失败时 CLI 仍可能以 0 退出。必须逐项检查，不应把错误视为零成交量、零价格或持平。

### Leader 合约

- `volume_leader_call/put`：成交量最大的合约
- `oi_leader_call/put`：未平仓量最大的合约
- `highest_iv_call/put`：IV最高的合约(排除IV=0)

### abnormal_high_iv (异常高IV)

- 筛选条件：IV > 2 × avg_iv 且 IV > 0
- 按 IV 降序排列，最多返回 5 条
- 深度虚值合约通常 IV 极高，这是正常现象
- 真正值得关注的是**有成交量且IV异常高**的合约
