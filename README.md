# US Options Data Fetcher

[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)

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

依赖：

```bash
pip install requests
```

## 用法

### 单个标的

```bash
python options_cli.py --symbol SPY
```

### 批量查询

```bash
python options_cli.py --symbols SPY,QQQ,AAPL,NVDA,TSLA
```

### 指定到期日（Unix 时间戳）

```bash
python options_cli.py --symbol SPY --expiry 1735689600
```

### 输出原始完整期权链

```bash
python options_cli.py --symbol SPY --raw
```

## 输出示例

```json
{
  "symbol": "SPY",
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
├── SKILL.md            # WorkBuddy Skill 元数据
├── README.md           # 本文件
└── references/
    └── output-fields.md
```

## 使用场景

- 美股日报自动化：获取 SPY/QQQ/AAPL/NVDA/TSLA 期权摘要
- 期权市场情绪监控：通过 P/C Ratio 和 IV 判断多空情绪
- 量化研究：获取标准化 JSON 数据用于后续分析

## 免责声明

数据来源于 Yahoo Finance，仅供学习与参考，不构成投资建议。

## License

MIT
