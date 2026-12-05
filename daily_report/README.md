# daily_report — 美股日报辅助脚本集

从本地美股日报自动化工作流中抽取的、**无需任何密钥/凭证**即可运行的辅助脚本。
所有脚本均不包含硬编码的 token、密码、邮箱、收件人或本地路径。

## 脚本清单

| 脚本 | 用途 | 数据源 |
|------|------|--------|
| `fetch_vix.py` | 抓取新鲜 VIX 恐慌指数（价格/涨跌/近 6 日收盘） | Yahoo Finance chart API |
| `fetch_indices_1d.py` | 抓取指数权威前收与当日涨跌 | Yahoo Finance chart API |
| `fetch_yf_quotes_v3.py` | 抓取多标的行情（5d + ytd） | Yahoo Finance chart API |
| `build_yf_sector_heatmap.py` | 渲染 SPDR 11 大行业 ETF 热力图（涨绿跌红） | Yahoo Finance chart API |
| `parse_archive.py` | 解析归档日报 HTML → 结构化 JSON | 本地文件 |
| `build_dashboard.py` | 由 JSON 生成归档数据看板（自包含静态 HTML） | 本地文件 |

## 安全说明

- 脚本**不包含**任何密钥、Bearer token、sessionId、alias ID、收件人邮箱或本地绝对路径。
- 运行时的路径通过环境变量 `REPORT_WS`（工作区根目录）或脚本所在目录推断。
- 涉及凭证的发送/归档脚本（agent-mail、云数据库直连等）**不在本目录**，因其依赖 WorkBuddy 会话级临时凭证，不适合开源。

## 运行

在仓库根目录先执行 `python -m pip install -e .` 安装依赖（Windows 环境包含时区数据）。
行情新鲜度以运行时的纽约市场日期为准。指数、多标的行情和 ETF 热力图会自动使用
可选的 Rust PyO3 `fetch_chart_batch()`（默认最多 5 个并发请求）；未安装或旧版扩展
则回退到 Python Requests。VIX 复用仓库根目录的 Rust-enabled `fetch_vix.py`。
构建方法见 [rust_fetch/README.md](../rust_fetch/README.md)。

热力图默认只抓取 12 个 ETF 行情，无需下载期权链。`--options-cli` 保留旧数据源，
`--from-json` 可继续复用已获取的 JSON。任一 ETF 行情缺失或请求失败时明确报错，
不将缺失数据当作零涨跌幅。数据可能延迟。

```bash
# 单个脚本直接运行
python fetch_vix.py

# 如需指定工作区根目录（默认用脚本目录的上一级）
REPORT_WS=/path/to/workspace python build_dashboard.py
```

> 说明：这些脚本提取自一个本地自动化项目，作为可复用工具公开；
> 数据源为 Yahoo Finance 非官方接口，仅供学习参考，不构成投资建议。
