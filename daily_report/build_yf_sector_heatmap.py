#!/usr/bin/env python3
"""
build_yf_sector_heatmap.py — 用 Yahoo Finance 复刻 SPDR 11 大行业 ETF 热力图

用法：
    python build_yf_sector_heatmap.py [output_html]

- 默认批量抓取 chart 行情，也可 --options-cli 或 --from-json 复用期权行情
- 完全沿用邮件版色阶规则（3×4 网格、SPY 基准块白底虚线）
- 同时叠加腾讯自选股官方版 (daily_us_market_email_*.html) 数据做一致性对比
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

if __package__:
    from .chart_data import chart_result, fetch_chart_batch
else:
    from chart_data import chart_result, fetch_chart_batch

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OPTIONS_CLI = os.path.join(os.path.dirname(SCRIPT_DIR), "options_cli.py")
PYTHON_BIN = sys.executable  # 使用当前解释器，避免硬编码本地路径

# ETF 列表（中文名 / 代码）
ETF_LIST = [
    ("科技", "XLK"),
    ("通信服务", "XLC"),
    ("医疗保健", "XLV"),
    ("公用事业", "XLU"),
    ("金融", "XLF"),
    ("房地产", "XLRE"),
    ("基础材料", "XLB"),
    ("工业", "XLI"),
    ("非必需消费", "XLY"),
    ("必需消费", "XLP"),
    ("能源", "XLE"),
    ("基准", "SPY"),
]


# ─── 色阶规则 ──────────────────────────────────────────────────────────────


def color_for_pct(pct: float) -> dict:
    """根据涨跌幅选择配色（与邮件模板完全一致）"""
    if pct >= 0.70:
        return {"bg": "#1D9E75", "fg": "#ffffff"}  # 深绿
    if pct >= 0.30:
        return {"bg": "#3BAF7E", "fg": "#ffffff"}  # 中绿
    if pct >= 0.05:
        return {"bg": "#C9EBDD", "fg": "#116A4F"}  # 浅绿
    if pct >= 0.005:
        return {"bg": "#D5F0E4", "fg": "#116A4F"}  # 极浅绿
    if pct >= -0.005:
        return {"bg": "#f0f0f0", "fg": "#666666"}  # 灰（持平）
    if pct >= -0.50:
        return {"bg": "#FADBD8", "fg": "#A03A39"}  # 浅红
    if pct >= -1.10:
        return {"bg": "#F2A29F", "fg": "#7C2322"}  # 中红
    return {"bg": "#E24B4A", "fg": "#ffffff"}  # 深红


def color_for_spy() -> dict:
    """SPY 基准块（白底虚线）"""
    return {"bg": "#ffffff", "fg": "#1a1a1a", "border": "1px dashed #bbb"}


# ─── 数据获取 ──────────────────────────────────────────────────────────────


def fetch_via_options_cli(delay: float = 0.6) -> dict:
    """调用 options_cli.py 获取 12 个 ETF 的底层行情"""
    symbols = ",".join(code for _, code in ETF_LIST)
    cmd = [PYTHON_BIN, OPTIONS_CLI, "--symbols", symbols, "--delay", str(delay), "--indent", "0"]
    print(f"[fetch] {symbols}", file=sys.stderr)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"options_cli failed: {result.stderr[:500]}")
    return json.loads(result.stdout)


def fetch_via_chart(delay: float = 0.6) -> dict:
    """Get only quote metadata, not full option chains; keep the legacy quote schema."""
    symbols = [code for _, code in ETF_LIST]
    batch = fetch_chart_batch(symbols, ["1d"], delay=delay)
    out = {}
    for code in symbols:
        try:
            meta = chart_result(batch, code, "1d")["meta"]
            price = meta.get("regularMarketPrice")
            previous = meta.get("previousClose") or meta.get("chartPreviousClose")
            if not price or not previous:
                raise ValueError("missing market price or previous close")
            stamp = meta.get("regularMarketTime")
            out[code] = {
                "underlying_price": price,
                "underlying_change_pct": round((price - previous) / previous * 100, 2),
                "underlying_market_time_utc": datetime.fromtimestamp(
                    stamp, tz=timezone.utc
                ).isoformat()
                if stamp
                else None,
            }
        except (KeyError, TypeError, ValueError, RuntimeError, OSError) as exc:
            out[code] = {"error": str(exc)}
    return out


def extract_quotes(raw: dict) -> dict:
    """从 options_cli 输出中提取每个 ETF 的价格/涨跌幅"""
    out = {}
    unavailable = []
    for name, code in ETF_LIST:
        sym = raw.get(code, {})
        if not isinstance(sym, dict):
            unavailable.append(code)
            continue
        price = sym.get("underlying_price")
        change_pct = sym.get("underlying_change_pct")
        if (
            sym.get("error")
            or not isinstance(price, (int, float))
            or not math.isfinite(price)
            or price <= 0
            or not isinstance(change_pct, (int, float))
            or not math.isfinite(change_pct)
        ):
            unavailable.append(code)
            continue
        out[code] = {
            "code": code,
            "name": name,
            "price": price,
            "change_pct": change_pct,
            "market_time_utc": sym.get("underlying_market_time_utc", ""),
        }
    if unavailable:
        raise ValueError("Missing or invalid ETF quotes: " + ", ".join(unavailable))
    return out


def parse_tencent_email(path: str) -> dict:
    """从腾讯自选股版邮件 HTML 中提取行业 ETF 涨跌幅，做一致性对比"""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        html = f.read()
    # 抓所有 "<div...>中文名 CODE</div><div...>±X.XX%</div>" 配对
    found: dict = {}
    # 同一 td 内的两个相邻 div
    cell_pat = re.compile(
        r'<td[^>]*>\s*<div style="font-size:12px;color:(?P<fg>#[0-9A-Fa-f]+);">'
        r"(?P<line1>[^<]+)</div>\s*"
        r'<div style="font-size:15px;color:(?P<fg2>#[0-9A-Fa-f]+);font-weight:700;">'
        r"(?P<line2>[+\-][\d.]+%)</div>\s*</td>"
    )
    for m in cell_pat.finditer(html):
        line1 = m.group("line1").strip()
        line2 = m.group("line2").strip()
        # 提取末尾 ETF 代码（如 "科技 XLK"、"基准 SPY"）
        m_name = re.match(r"(.+?)\s+(\S+)$", line1)
        if not m_name:
            continue
        code = m_name.group(2).strip()
        if code == "SPY" or len(code) <= 4:
            try:
                pct = float(line2.rstrip("%"))
                found[code] = pct
            except ValueError:
                continue
    return found


# ─── HTML 生成 ──────────────────────────────────────────────────────────────


def render_cell(name: str, code: str, pct: float, *, is_spy: bool = False) -> str:
    """渲染单个热力图色块"""
    if is_spy:
        c = color_for_spy()
        sign = "+" if pct >= 0 else ""
        return (
            f'<td style="background-color:#ffffff;text-align:center;padding:12px 4px;'
            f'border:1px dashed #bbb;border-radius:4px;">'
            f'<div style="font-size:12px;color:#666;">基准 SPY</div>'
            f'<div style="font-size:15px;color:#1a1a1a;font-weight:700;">{sign}{pct:.2f}%</div>'
            f"</td>"
        )
    c = color_for_pct(pct)
    sign = "+" if pct >= 0 else ""
    return (
        f'<td style="background-color:{c["bg"]};text-align:center;padding:12px 4px;'
        f'border-radius:4px;">'
        f'<div style="font-size:12px;color:{c["fg"]};">{name} {code}</div>'
        f'<div style="font-size:15px;color:{c["fg"]};font-weight:700;">{sign}{pct:.2f}%</div>'
        f"</td>"
    )


def render_heatmap_table(quotes: list, sort_desc: bool = True) -> str:
    """渲染 3×4 网格热力图"""
    sorted_quotes = sorted(quotes, key=lambda q: q["change_pct"], reverse=sort_desc)
    rows = []
    for r in range(4):
        row_cells = []
        for c in range(3):
            idx = r * 3 + c
            if idx >= len(sorted_quotes):
                row_cells.append("<td></td>")
                continue
            q = sorted_quotes[idx]
            row_cells.append(
                render_cell(q["name"], q["code"], q["change_pct"], is_spy=(q["code"] == "SPY"))
            )
        rows.append("<tr>" + "".join(row_cells) + "</tr>")
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="4" '
        'style="border-collapse:separate;width:100%;table-layout:fixed;">'
        + "".join(rows)
        + "</table>"
    )


def render_comparison_table(quotes: list, tencent: dict) -> str:
    """渲染 Yahoo Finance vs 腾讯自选股 数据一致性对比"""
    rows = []
    rows.append(
        '<tr style="background:#f5f5f5;">'
        '<th style="text-align:left;padding:6px 10px;border-bottom:1px solid #eee;font-weight:600;">行业</th>'
        '<th style="text-align:left;padding:6px 10px;border-bottom:1px solid #eee;font-weight:600;">代码</th>'
        '<th style="text-align:right;padding:6px 10px;border-bottom:1px solid #eee;font-weight:600;">Yahoo Finance</th>'
        '<th style="text-align:right;padding:6px 10px;border-bottom:1px solid #eee;font-weight:600;">腾讯自选股</th>'
        '<th style="text-align:right;padding:6px 10px;border-bottom:1px solid #eee;font-weight:600;">误差</th>'
        '<th style="text-align:center;padding:6px 10px;border-bottom:1px solid #eee;font-weight:600;">是否一致</th>'
        "</tr>"
    )
    match_count = 0
    for q in quotes:
        yf = q["change_pct"]
        ten = tencent.get(q["code"])
        if ten is None:
            ten_str = "<span style='color:#999;'>—</span>"
            diff_str = "—"
            ok_cell = "<span style='color:#999;'>—</span>"
        else:
            diff = round(yf - ten, 2)
            mark = "✅" if abs(diff) < 0.02 else "⚠️"
            ten_str = f"{ten:+.2f}%"
            diff_str = f"{diff:+.2f}%"
            ok_cell = f"<span style='color:{'#1D9E75' if abs(diff) < 0.02 else '#E24B4A'};font-weight:600;'>{mark}</span>"
            if abs(diff) < 0.02:
                match_count += 1
        rows.append(
            f"<tr>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;'>{q['name']}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;color:#666;'>{q['code']}</td>"
            f"<td style='text-align:right;padding:6px 10px;border-bottom:1px solid #eee;'>{yf:+.2f}%</td>"
            f"<td style='text-align:right;padding:6px 10px;border-bottom:1px solid #eee;'>{ten_str}</td>"
            f"<td style='text-align:right;padding:6px 10px;border-bottom:1px solid #eee;color:#666;'>{diff_str}</td>"
            f"<td style='text-align:center;padding:6px 10px;border-bottom:1px solid #eee;'>{ok_cell}</td>"
            f"</tr>"
        )
    rows_str = "".join(rows)
    return (
        (
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            'style="border-collapse:collapse;font-size:13px;">'
            f"<thead>{rows_str.split('</tr>')[0]}</tr></thead>"
            "<tbody>" + "</tr>".join(rows_str.split("</tr>")[1:]) + "</tbody></table>"
        )
        if False
        # 简化：直接拼
        else (
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            'style="border-collapse:collapse;font-size:13px;">'
            f"{rows_str}"
            "</table>"
        ),
        match_count,
    )


def build_html(quotes: list, tencent: dict, *, market_time_utc: str, source_note: str) -> str:
    table_html, match_count = render_comparison_table(quotes, tencent)
    n = len(quotes)
    tencent_n = sum(1 for q in quotes if q["code"] in tencent)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>SPDR 行业热力图 - Yahoo Finance 版</title>
</head>
<body style="margin:0;padding:0;background-color:#f5f7fa;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#1a1a1a;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f5f7fa;padding:20px 0;">
<tr>
<td align="center">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="background-color:#ffffff;max-width:640px;width:100%;border-radius:6px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,0.06);">
  <tr>
    <td style="background:linear-gradient(90deg,#2196F3 0%,#42A5F5 100%);padding:24px 20px;">
      <h1 style="margin:0;font-size:20px;color:#ffffff;font-weight:700;">SPDR 行业热力图 · Yahoo Finance 复刻版</h1>
      <p style="margin:6px 0 0;font-size:12px;color:#E3F2FD;opacity:0.95;">数据源：{source_note} ｜ 市场时间：{market_time_utc}</p>
    </td>
  </tr>

  <!-- 数据来源说明 -->
  <tr>
    <td style="padding:24px 20px 0;">
      <h2 style="margin:0 0 8px;font-size:15px;color:#1565C0;font-weight:700;">📥 数据来源</h2>
      <p style="margin:0;font-size:13px;line-height:1.7;color:#333;">
        <strong>原始 API</strong>：Yahoo Finance chart API；也支持已有 options_cli JSON。<br>
        <strong>底层字段</strong>：每个 ETF 的价格和前收计算涨跌幅；缺失行情时明确报错。<br>
        <strong>抓取方式</strong>：可选 Rust 并发抓取，未安装扩展时使用 Python 顺序请求。
      </p>
    </td>
  </tr>

  <!-- 热力图本体 -->
  <tr>
    <td style="padding:24px 20px 0;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a1a1a;border-left:4px solid #2196F3;padding-left:10px;">① 热力图（按涨跌幅降序）</h2>
      {render_heatmap_table(quotes)}
      <p style="margin:10px 0 0;font-size:11px;color:#999;line-height:1.6;">按当日涨跌幅排序；颜色越深涨幅/跌幅越大。SPY 基准块为白底虚线。</p>
    </td>
  </tr>

  <!-- 一致性对比 -->
  <tr>
    <td style="padding:24px 20px 0;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a1a1a;border-left:4px solid #2196F3;padding-left:10px;">② 与腾讯自选股官方版一致性对比</h2>
      {table_html}
      <p style="margin:10px 0 0;font-size:11px;color:#999;line-height:1.6;">
        对比样本：<strong>{tencent_n}/{n}</strong> 个标的（手动选取最近一份日报邮件的「行业热力图」章节）。<br>
        一致：<strong>{match_count}/{tencent_n}</strong>（误差 &lt; 0.02% 视为一致）。Yahoo Finance 与腾讯自选股数据均来源于交易所实时行情，差异主要由报价刷新时间和数据精度造成。
      </p>
    </td>
  </tr>

  <!-- 复现步骤 -->
  <tr>
    <td style="padding:24px 20px 0;">
      <h2 style="margin:0 0 12px;font-size:16px;color:#1a1a1a;border-left:4px solid #2196F3;padding-left:10px;">③ 一键复刻命令</h2>
      <pre style="margin:0;padding:12px;background:#1e1e1e;color:#d4d4d4;border-radius:4px;font-family:'Consolas','Courier New',monospace;font-size:12px;line-height:1.6;overflow-x:auto;">python daily_report/build_yf_sector_heatmap.py</pre>
      <p style="margin:10px 0 0;font-size:11px;color:#999;line-height:1.6;">
        输出 JSON 中每个 ETF 的 <code>underlying_price</code> + <code>underlying_change_pct</code> 即为热力图所需字段。
        本脚本 <code>{os.path.basename(__file__)}</code> 负责调用 + 解析 + 生成 HTML 终稿。
      </p>
    </td>
  </tr>

  <tr>
    <td style="padding:24px 20px;">
      <hr style="border:none;border-top:1px solid #eee;margin:0 0 16px;">
      <p style="margin:0;font-size:11px;color:#999;line-height:1.6;text-align:center;">
        本演示由 <strong style="color:#2196F3;">Yahoo Finance</strong> 生成 ｜ 仅供数据源验证，不构成投资建议
      </p>
    </td>
  </tr>
</table>
</td>
</tr>
</table>
</body>
</html>
"""


# ─── 主流程 ────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="用 Yahoo Finance 复刻 SPDR 行业热力图")
    parser.add_argument(
        "output", nargs="?", default="sector_heatmap_yf.html", help="输出 HTML 路径"
    )
    parser.add_argument("--from-json", default=None, help="从已有 JSON 文件加载 options_cli 输出")
    parser.add_argument("--options-cli", action="store_true", help="使用旧版期权链行情来源")
    parser.add_argument(
        "--tencent-html", default=None, help="用于对比的腾讯自选股邮件 HTML（最近一份日报）"
    )
    parser.add_argument("--delay", type=float, default=0.6, help="Python 回退请求间隔秒数")
    args = parser.parse_args()

    if args.from_json:
        with open(args.from_json, encoding="utf-8") as f:
            raw = json.load(f)
        print(f"[load] from {args.from_json}", file=sys.stderr)
        source_note = "Yahoo Finance (saved JSON)"
    elif args.options_cli:
        raw = fetch_via_options_cli(args.delay)
        source_note = "Yahoo Finance (options_cli)"
    else:
        raw = fetch_via_chart(args.delay)
        source_note = "Yahoo Finance (chart API)"

    try:
        quotes = extract_quotes(raw)
    except ValueError as exc:
        parser.error(str(exc))
    quotes_list = list(quotes.values())
    market_time_utc = next(
        (q["market_time_utc"] for q in quotes_list if q["market_time_utc"]), "n/a"
    )

    # 默认对比最近一天的腾讯自选股邮件
    tencent_html = args.tencent_html
    if not tencent_html:
        candidates = sorted(
            [
                os.path.join(SCRIPT_DIR, f)
                for f in os.listdir(SCRIPT_DIR)
                if re.match(r"daily_us_market_email_\d{8}\.html$", f)
            ],
            reverse=True,
        )
        tencent_html = candidates[0] if candidates else None

    tencent = parse_tencent_email(tencent_html) if tencent_html else {}
    if tencent_html and tencent:
        print(
            f"[compare] tencent html: {os.path.basename(tencent_html)} ({len(tencent)} etfs)",
            file=sys.stderr,
        )

    out_path = args.output
    if not os.path.isabs(out_path):
        out_path = os.path.join(SCRIPT_DIR, out_path)

    html = build_html(
        quotes_list,
        tencent,
        market_time_utc=market_time_utc,
        source_note=source_note,
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"[done] {out_path}")
    print(
        "[summary] 12 ETFs: "
        + ", ".join(f"{q['code']}={q['change_pct']:+.2f}%" for q in quotes_list)
    )


if __name__ == "__main__":
    main()
