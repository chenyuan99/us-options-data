#!/usr/bin/env python
"""build_dashboard.py — 生成美股日报历史邮件数据看板（自包含静态 HTML）。

数据源: dashboard_data.json（由 parse_archive.py 从 email_archive/*.html 解析）
输出:   email_archive/index.html

看板模块:
  - 顶部 KPI 卡片（期数 / 区间 / 最新点位 / VIX / 上涨占比）
  - 四大指数累计走势（归一化 SVG 折线）
  - 每日涨跌分布（标普500 日涨跌柱）
  - VIX 恐慌指数走势（含 20/25 警戒线）
  - 行业轮动（累计平均涨跌 bar）
  - 月度胜率统计
  - 可检索 / 按月筛选的邮件归档列表
纯静态：内联数据 + 原生 SVG + 少量 vanilla JS，无任何外部依赖。
"""

import json
import os

_BASE = os.environ.get("REPORT_WS") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(_BASE, "dashboard_data.json")
OUT = os.path.join(_BASE, "email_archive", "index.html")

records = json.load(open(DATA_PATH, encoding="utf-8"))
N = len(records)
last = records[-1]
first = records[0]

# ---------- KPI ----------
spx = last["idx"]["spx"]
dji = last["idx"]["dji"]
ixic = last["idx"]["ixic"]
vix_series = [(r["date"], r["idx"]["vix"]["price"]) for r in records if "vix" in r["idx"]]
vix_last = vix_series[-1][1] if vix_series else None
up_days = sum(1 for r in records if r["idx"]["spx"]["pct"] > 0)
down_days = sum(1 for r in records if r["idx"]["spx"]["pct"] < 0)
win_rate = up_days / N * 100


def sgn(v):
    return "up" if v > 0 else ("down" if v < 0 else "flat")


def pct(v, plus=True):
    if v is None:
        return "—"
    return ("+" if (v > 0 and plus) else "") + f"{v:.2f}%"


# ---------- 指数累计走势（归一化到 100） ----------
IDX = {"spx": "标普500", "dji": "道琼斯", "ixic": "纳斯达克", "ndx": "纳指100"}
COLORS = {"spx": "#5B9BF3", "dji": "#F5A623", "ixic": "#A78BFA", "ndx": "#26C6A2"}


def build_index_chart():
    W, H, PL, PR, PT, PB = 1000, 300, 46, 16, 18, 34
    iw, ih = W - PL - PR, H - PT - PB
    series = {}
    for k in IDX:
        vals = [(r["date"], r["idx"][k]["price"]) for r in records if k in r["idx"]]
        if not vals:
            continue
        base = vals[0][1]
        series[k] = [(d, v / base * 100) for d, v in vals]
    allv = [v for s in series.values() for _, v in s]
    vmin, vmax = min(allv), max(allv)
    pad = (vmax - vmin) * 0.12 or 1
    vmin -= pad
    vmax += pad
    n = N

    def X(i):
        return PL + iw / 2 if n == 1 else PL + i / (n - 1) * iw

    def Y(v):
        return PT + (vmax - v) / (vmax - vmin) * ih

    # grid
    grid = ""
    for gv in [
        vmin,
        vmin + (vmax - vmin) / 4,
        vmin + (vmax - vmin) / 2,
        vmin + 3 * (vmax - vmin) / 4,
        vmax,
    ]:
        gy = Y(gv)
        grid += f'<line x1="{PL}" y1="{gy:.1f}" x2="{W - PR}" y2="{gy:.1f}" stroke="#2a3140" stroke-width="1"/>'
        grid += f'<text x="{PL - 8}" y="{gy + 4:.1f}" fill="#7c889e" font-size="12" text-anchor="end">{gv:.0f}</text>'
    # 100 baseline
    if vmin < 100 < vmax:
        grid += f'<line x1="{PL}" y1="{Y(100):.1f}" x2="{W - PR}" y2="{Y(100):.1f}" stroke="#4a5568" stroke-width="1" stroke-dasharray="4 4"/>'
    paths = ""
    for k, s in series.items():
        pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, (_, v) in enumerate(s))
        paths += f'<polyline points="{pts}" fill="none" stroke="{COLORS[k]}" stroke-width="2.2" stroke-linejoin="round"/>'
        # end dot + label
        li = n - 1
        paths += f'<circle cx="{X(li):.1f}" cy="{Y(s[-1][1]):.1f}" r="3.5" fill="{COLORS[k]}"/>'
        paths += f'<text x="{X(li) - 6:.1f}" y="{Y(s[-1][1]) - 9:.1f}" fill="{COLORS[k]}" font-size="12" font-weight="700" text-anchor="end">{s[-1][1]:.1f}</text>'
    # x labels (month starts)
    xlab = ""
    seen = set()
    for i, r in enumerate(records):
        ym = r["date"][:7]
        if ym not in seen:
            seen.add(ym)
            xlab += f'<text x="{X(i):.1f}" y="{H - 10}" fill="#7c889e" font-size="11" text-anchor="middle">{ym[5:]}月</text>'
    legend = "".join(
        f'<span class="lg" style="--c:{COLORS[k]}">{v} <b>{series[k][-1][1] - 100:+.1f}%</b></span>'
        for k, v in IDX.items()
        if k in series
    )
    return f"""<svg viewBox="0 0 {W} {H}" class="chart">{grid}{paths}{xlab}</svg>
<div class="legend">{legend}</div>"""


# ---------- 标普500 每日涨跌柱 ----------
def build_daily_chart():
    W, H, PL, PR, PT, PB = 1000, 220, 30, 12, 14, 30
    iw, ih = W - PL - PR, H - PT - PB
    vals = [r["idx"]["spx"]["pct"] for r in records]
    vmax = max(max(abs(v) for v in vals), 1) * 1.15

    def Y(v):
        return PT + (vmax - v) / (2 * vmax) * ih

    bw = iw / N * 0.72
    zero = Y(0)
    bars = f'<line x1="{PL}" y1="{zero:.1f}" x2="{W - PR}" y2="{zero:.1f}" stroke="#3a4252" stroke-width="1"/>'
    for i, v in enumerate(vals):
        x = PL + i / N * iw + (iw / N - bw) / 2
        y = Y(v) if v >= 0 else zero
        h = abs(Y(v) - zero)
        c = "#26C6A2" if v > 0 else ("#EF5B5B" if v < 0 else "#6b7280")
        bars += f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{h:.1f}" fill="{c}" rx="1"><title>{records[i]["date"]} 标普500 {pct(v)}</title></rect>'
    return f'<svg viewBox="0 0 {W} {H}" class="chart">{bars}</svg>'


# ---------- VIX 走势 ----------
def build_vix_chart():
    if not vix_series:
        return '<div class="empty">暂无 VIX 数据</div>'
    W, H, PL, PR, PT, PB = 1000, 200, 40, 12, 14, 28
    iw, ih = W - PL - PR, H - PT - PB
    ds = [d for d, _ in vix_series]
    vs = [v for _, v in vix_series]
    vmax = max(max(vs), 30) * 1.1
    vmin = 0
    n = len(vix_series)

    def X(i):
        return PL + iw / 2 if n == 1 else PL + i / (n - 1) * iw

    def Y(v):
        return PT + (vmax - v) / (vmax - vmin) * ih

    lines = ""
    for lv, c, lab in [(20, "#F5A623", "20 警戒"), (25, "#EF5B5B", "25 高压")]:
        if lv <= vmax:
            lines += f'<line x1="{PL}" y1="{Y(lv):.1f}" x2="{W - PR}" y2="{Y(lv):.1f}" stroke="{c}" stroke-width="1" stroke-dasharray="5 4" opacity=".7"/>'
            lines += f'<text x="{W - PR - 4}" y="{Y(lv) - 5:.1f}" fill="{c}" font-size="11" text-anchor="end">{lab}</text>'
    if n > 1:
        pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(vs))
        area = f"{PL},{Y(0):.1f} " + pts + f" {X(n - 1):.1f},{Y(0):.1f}"
        lines += f'<polygon points="{area}" fill="url(#vg)" opacity=".35"/>'
        lines += '<defs><linearGradient id="vg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5B9BF3"/><stop offset="1" stop-color="#5B9BF3" stop-opacity="0"/></linearGradient></defs>'
        lines += f'<polyline points="{pts}" fill="none" stroke="#5B9BF3" stroke-width="2.2"/>'
    for i, (d, v) in enumerate(vix_series):
        if i % max(1, n // 9) == 0 or i == n - 1:
            lines += f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="3" fill="#5B9BF3"><title>{d} VIX {v:.2f}</title></circle>'
    xlab = ""
    for i, d in enumerate(ds):
        if i % max(1, n // 8) == 0 or i == n - 1:
            xlab += f'<text x="{X(i):.1f}" y="{H - 8}" fill="#7c889e" font-size="10" text-anchor="middle">{d[5:]}</text>'
    return f'<svg viewBox="0 0 {W} {H}" class="chart">{lines}{xlab}</svg>'


# ---------- 行业轮动（每行业累计等权收益，取有数据的期） ----------
def build_sector_rotation():
    codes = ["XLY", "XLK", "XLC", "XLU", "XLRE", "XLI", "XLP", "XLB", "XLF", "XLV", "XLE", "SPY"]
    sname = {
        "XLK": "科技",
        "XLC": "通信服务",
        "XLV": "医疗保健",
        "XLU": "公用事业",
        "XLF": "金融",
        "XLRE": "房地产",
        "XLB": "基础材料",
        "XLI": "工业",
        "XLY": "非必需消费",
        "XLP": "必需消费",
        "XLE": "能源",
        "SPY": "基准",
    }
    cum = {c: 100.0 for c in codes}
    for r in records:
        etf = r.get("etf", {})
        for c in codes:
            if c in etf:
                cum[c] *= 1 + etf[c] / 100
    ranked = sorted(codes, key=lambda c: cum[c], reverse=True)
    mx = max(abs(cum[c] - 100) for c in codes) or 1
    rows = ""
    for c in ranked:
        ret = cum[c] - 100
        w = abs(ret) / mx * 100
        cls = "pos" if ret > 0 else "neg"
        bar = (
            f'<div class="rbar {cls}" style="width:{w:.1f}%"></div>'
            if ret > 0
            else f'<div class="rbar {cls}" style="width:{w:.1f}%;margin-left:auto"></div>'
        )
        sp = ' style="opacity:.6"' if c == "SPY" else ""
        rows += (
            f'<div class="rrow"{sp}><span class="rlabel">{sname[c]} <em>{c}</em></span>'
            f'<span class="rtrack">{bar}</span><span class="rval {sgn(ret)}">{ret:+.1f}%</span></div>'
        )
    return rows


# ---------- 月度统计 ----------
def build_monthly():
    months = {}
    for r in records:
        ym = r["date"][:7]
        months.setdefault(ym, []).append(r["idx"]["spx"]["pct"])
    rows = ""
    for ym, vals in sorted(months.items(), reverse=True):
        up = sum(1 for v in vals if v > 0)
        avg = sum(vals) / len(vals)
        wr = up / len(vals) * 100
        bc = "#26C6A2" if wr >= 50 else "#EF5B5B"
        rows += (
            f'<div class="mrow"><span class="mm">{ym}</span>'
            f'<span class="mc">{len(vals)} 个交易日</span>'
            f'<span class="mwin" style="color:{bc}">胜率 {wr:.0f}%</span>'
            f'<span class="mavg {sgn(avg)}">日均 {pct(avg)}</span></div>'
        )
    return rows


# ---------- 邮件列表（按 JS 渲染，数据内联） ----------
mail_data = [
    {
        "d": r["date"],
        "n": r["date_num"],
        "f": r["file"],
        "h": r["headline"],
        "sp": r["idx"]["spx"]["pct"],
        "dj": r["idx"]["dji"]["pct"],
        "ix": r["idx"]["ixic"]["pct"],
        "vx": r["idx"]["vix"]["price"] if "vix" in r["idx"] else None,
    }
    for r in records
]

# latest tech snapshot
tech_order = [
    ("TSLA", "特斯拉"),
    ("META", "Meta"),
    ("AAPL", "苹果"),
    ("MSFT", "微软"),
    ("GOOGL", "谷歌"),
    ("NVDA", "英伟达"),
    ("AMZN", "亚马逊"),
]
tech_html = ""
for tk, cn in tech_order:
    if tk in last["tech"]:
        t = last["tech"][tk]
        tech_html += (
            f'<div class="tcard"><div class="tn">{cn} <em>{tk}</em></div>'
            f'<div class="tp {sgn(t["pct"])}">{pct(t["pct"])}</div>'
            f'<div class="tprice">${t["price"]:,.2f} · YTD <span class="{sgn(t["ytd"])}">{pct(t["ytd"])}</span></div></div>'
        )

kpi_cards = f"""
<div class="kpi"><div class="kl">归档期数</div><div class="kv">{N} <small>期</small></div><div class="ks">{first["date"]} 起</div></div>
<div class="kpi"><div class="kl">标普500 最新</div><div class="kv {sgn(spx["pct"])}">{spx["price"]:,.0f}</div><div class="ks {sgn(spx["pct"])}">{pct(spx["pct"])} 当日</div></div>
<div class="kpi"><div class="kl">纳斯达克 最新</div><div class="kv {sgn(ixic["pct"])}">{ixic["price"]:,.0f}</div><div class="ks {sgn(ixic["pct"])}">{pct(ixic["pct"])} 当日</div></div>
<div class="kpi"><div class="kl">VIX 恐慌指数</div><div class="kv {"flat" if vix_last is None else ("down" if vix_last < 20 else "up")}" >{vix_last if vix_last is not None else "—"}</div><div class="ks">{"暂无数据" if vix_last is None else ("低位平稳" if vix_last < 20 else ("警戒区" if vix_last < 25 else "高压区"))}</div></div>
<div class="kpi"><div class="kl">标普上涨占比</div><div class="kv">{win_rate:.0f}<small>%</small></div><div class="ks">{up_days} 涨 / {down_days} 跌</div></div>
"""

html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>美股日报归档 · 数据看板</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',sans-serif;background:#0d1117;color:#e6edf3;margin:0;padding:0;line-height:1.5}}
.wrap{{max-width:1160px;margin:0 auto;padding:28px 24px 60px}}
header{{display:flex;align-items:flex-end;justify-content:space-between;flex-wrap:wrap;gap:14px;border-bottom:1px solid #21262d;padding-bottom:20px;margin-bottom:22px}}
h1{{font-size:26px;margin:0;font-weight:750;letter-spacing:.3px}}
h1 .dot{{color:#26C6A2}}
.sub{{color:#8b98a9;font-size:13px;margin:6px 0 0}}
.stamp{{font-size:12px;color:#6e7b8f;text-align:right}}
.stamp b{{color:#c9d4e2}}
.kpis{{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:22px}}
.kpi{{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:15px 16px}}
.kl{{font-size:12px;color:#8b98a9;margin-bottom:7px}}
.kv{{font-size:24px;font-weight:750;letter-spacing:.3px}}
.kv small{{font-size:13px;font-weight:500;color:#8b98a9}}
.ks{{font-size:11px;color:#6e7b8f;margin-top:4px}}
.up{{color:#26C6A2}}.down{{color:#EF5B5B}}.flat{{color:#8b98a9}}
.panel{{background:#161b22;border:1px solid #21262d;border-radius:12px;padding:18px 20px;margin-bottom:18px}}
.ph{{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}}
.ph h2{{font-size:15px;margin:0;font-weight:700}}
.ph h2::before{{content:'';display:inline-block;width:4px;height:15px;background:#26C6A2;border-radius:2px;margin-right:9px;vertical-align:-2px}}
.ph .note{{font-size:11px;color:#6e7b8f}}
.chart{{width:100%;height:auto;display:block;overflow:visible}}
.legend{{display:flex;gap:18px;flex-wrap:wrap;margin-top:10px;font-size:12px;color:#8b98a9}}
.lg{{display:inline-flex;align-items:center;gap:6px}}
.lg::before{{content:'';width:9px;height:9px;border-radius:2px;background:var(--c)}}
.lg b{{font-weight:700}}
.grid2{{display:grid;grid-template-columns:1.35fr 1fr;gap:18px}}
.rota{{display:flex;flex-direction:column;gap:7px}}
.rrow{{display:grid;grid-template-columns:110px 1fr 58px;align-items:center;gap:10px;font-size:12px}}
.rlabel{{color:#c9d4e2;white-space:nowrap}}
.rlabel em{{color:#6e7b8f;font-style:normal;font-size:10px}}
.rtrack{{height:14px;background:#1c2330;border-radius:3px;display:flex;overflow:hidden}}
.rbar{{height:100%;border-radius:2px}}
.rbar.pos{{background:linear-gradient(90deg,#1a7a63,#26C6A2)}}
.rbar.neg{{background:linear-gradient(270deg,#a83b3b,#EF5B5B)}}
.rval{{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}}
.mrow{{display:grid;grid-template-columns:74px 1fr 74px 96px;align-items:center;gap:8px;font-size:12px;padding:8px 0;border-bottom:1px solid #1c2330}}
.mrow:last-child{{border-bottom:none}}
.mm{{color:#c9d4e2;font-weight:600}}.mc{{color:#6e7b8f}}
.mwin{{text-align:center;font-weight:600}}.mavg{{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}}
.tgrid{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}}
.tcard{{background:#1c2330;border-radius:8px;padding:12px}}
.tn{{font-size:12px;color:#c9d4e2;font-weight:600}}
.tn em{{font-style:normal;color:#6e7b8f;font-size:10px}}
.tp{{font-size:19px;font-weight:750;margin:6px 0 3px}}
.tprice{{font-size:10px;color:#6e7b8f}}
.tprice span{{font-weight:600}}
.toolbar{{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-bottom:14px}}
.search{{flex:1;min-width:200px;background:#0d1117;border:1px solid #30384a;border-radius:8px;padding:10px 13px;color:#e6edf3;font-size:13px;outline:none}}
.search:focus{{border-color:#26C6A2}}
.filters{{display:flex;gap:6px;flex-wrap:wrap}}
.fbtn{{background:#1c2330;border:1px solid #2a3242;color:#8b98a9;border-radius:16px;padding:7px 13px;font-size:12px;cursor:pointer;transition:.15s}}
.fbtn:hover{{border-color:#3d4759;color:#c9d4e2}}
.fbtn.on{{background:#26C6A2;color:#06251d;border-color:#26C6A2;font-weight:700}}
.mlist{{display:flex;flex-direction:column;gap:7px}}
.mcard{{display:grid;grid-template-columns:88px 1fr auto;gap:14px;align-items:center;background:#1c2330;border:1px solid #242c3b;border-radius:8px;padding:12px 14px;text-decoration:none;color:inherit;transition:.15s}}
.mcard:hover{{border-color:#26C6A2;background:#1f2836;transform:translateX(2px)}}
.mdate{{font-size:13px;font-weight:700;color:#c9d4e2}}
.mdate small{{display:block;font-size:10px;color:#6e7b8f;font-weight:400}}
.mhead{{font-size:12px;color:#8b98a9;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.mtags{{display:flex;gap:8px;font-size:11px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}}
.mtags span{{opacity:.9}}
.empty{{color:#6e7b8f;text-align:center;padding:30px;font-size:13px}}
.count-bar{{font-size:11px;color:#6e7b8f;margin-top:12px}}
footer{{text-align:center;color:#5c6879;font-size:11px;margin-top:28px;line-height:1.8}}
@media(max-width:900px){{.kpis{{grid-template-columns:repeat(2,1fr)}}.grid2{{grid-template-columns:1fr}}.tgrid{{grid-template-columns:repeat(2,1fr)}}.mcard{{grid-template-columns:74px 1fr}}.mtags{{grid-column:2}}}}
</style></head>
<body><div class="wrap">
<header>
 <div><h1>美股日报归档 <span class="dot">·</span> 数据看板</h1>
 <p class="sub">US Market Daily Dashboard — 每日收盘总结邮件存档与历史行情回溯</p></div>
 <div class="stamp">覆盖 <b>{first["date"]}</b> 至 <b>{last["date"]}</b><br>共 <b>{N}</b> 期 · 数据来源 腾讯自选股 / Yahoo Finance</div>
</header>

<div class="kpis">{kpi_cards}</div>

<div class="panel">
 <div class="ph"><h2>四大指数累计走势</h2><span class="note">首期归一化 = 100 · 悬停查看数值</span></div>
 {build_index_chart()}
</div>

<div class="panel">
 <div class="ph"><h2>标普500 每日涨跌分布</h2><span class="note">{up_days} 涨 / {down_days} 跌 · 绿涨红跌</span></div>
 {build_daily_chart()}
</div>

<div class="grid2">
 <div class="panel">
  <div class="ph"><h2>VIX 恐慌指数走势</h2><span class="note">最新 {vix_last if vix_last else "—"} · {len(vix_series)} 期有数据</span></div>
  {build_vix_chart()}
 </div>
 <div class="panel">
  <div class="ph"><h2>行业轮动（区间累计）</h2><span class="note">等权累计 · {sum(1 for r in records if r.get("etf"))} 期</span></div>
  <div class="rota">{build_sector_rotation()}</div>
 </div>
</div>

<div class="grid2">
 <div class="panel">
  <div class="ph"><h2>月度胜率统计</h2><span class="note">标普500 日涨跌</span></div>
  {build_monthly()}
 </div>
 <div class="panel">
  <div class="ph"><h2>最新一期 · 科技巨头</h2><span class="note">{last["date"]}</span></div>
  <div class="tgrid">{tech_html}</div>
 </div>
</div>

<div class="panel">
 <div class="ph"><h2>历史邮件归档</h2><span class="note">点击打开原始日报</span></div>
 <div class="toolbar">
  <input id="search" class="search" placeholder="搜索日期或标题关键词…" oninput="renderList()">
  <div class="filters" id="filters"></div>
 </div>
 <div class="mlist" id="mlist"></div>
 <div class="count-bar" id="countbar"></div>
</div>

<footer>美股日报归档看板 · 由 WorkBuddy 自动生成与维护<br>数据来源：腾讯自选股 &amp; Yahoo Finance · 仅供参考，不构成投资建议</footer>
</div>

<script>
const DATA = {json.dumps(mail_data, ensure_ascii=False)};
const MONTHS = [...new Set(DATA.map(d => d.d.slice(0,7)))].sort().reverse();
let curMonth = 'ALL';
function chip(m, label){{
  return `<button class="fbtn ${{curMonth===m?'on':''}}" onclick="sel('${{m}}')">${{label}}</button>`;
}}
function initFilters(){{
  const el = document.getElementById('filters');
  el.innerHTML = chip('ALL','全部') + MONTHS.map(m=>chip(m, m.slice(5)+'月')).join('');
}}
function sel(m){{ curMonth=m; initFilters(); renderList(); }}
function fmt(v){{ if(v==null) return '—'; return (v>0?'+':'')+v.toFixed(2)+'%'; }}
function cls(v){{ return v>0?'up':(v<0?'down':'flat'); }}
function renderList(){{
  const q = (document.getElementById('search').value||'').trim().toLowerCase();
  const rows = DATA.filter(d=>{{
    const okM = curMonth==='ALL' || d.d.startsWith(curMonth);
    const okQ = !q || d.d.includes(q) || (d.h||'').toLowerCase().includes(q);
    return okM && okQ;
  }});
  const box = document.getElementById('mlist');
  if(!rows.length){{ box.innerHTML='<div class="empty">没有匹配的归档</div>'; }}
  else {{
    box.innerHTML = rows.map(d=>`
      <a class="mcard" href="./${{d.f}}" target="_blank">
        <div class="mdate">${{d.d}}<small>#${{d.n}}</small></div>
        <div class="mhead">${{d.h || ('美股日报 '+d.d)}}</div>
        <div class="mtags">
          <span class="${{cls(d.dj)}}">道 ${{fmt(d.dj)}}</span>
          <span class="${{cls(d.sp)}}">标 ${{fmt(d.sp)}}</span>
          <span class="${{cls(d.ix)}}">纳 ${{fmt(d.ix)}}</span>
          ${{d.vx!=null?`<span style="color:#5B9BF3">VIX ${{d.vx.toFixed(1)}}</span>`:''}}
        </div>
      </a>`).join('');
  }}
  document.getElementById('countbar').textContent = `显示 ${{rows.length}} / ${{DATA.length}} 期`;
}}
initFilters(); renderList();
</script>
</body></html>"""

with open(OUT, "w", encoding="utf-8") as f:
    f.write(html)
print(f"[dashboard] wrote {OUT} ({len(html)} bytes, {N} issues)")
