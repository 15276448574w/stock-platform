# -*- coding: utf-8 -*-
"""
报告生成服务 - 盘中快讯 / 个股深度分析 / 报告保存
"""
import sys
import os
import json
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _read_config():
    """读取持仓配置，返回 {code: {cost, position, name}}"""
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "stocks.yaml")
    if not os.path.exists(config_path):
        return {}
    try:
        import yaml
    except ImportError:
        return {}
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    result = {}
    for stock in config.get("stocks", []):
        code = stock.get("code", "")
        if code:
            result[code] = {
                "cost": stock.get("cost"),
                "position": stock.get("position", 0),
                "name": stock.get("name", ""),
            }
    return result


def generate_brief(codes=None):
    """生成盘中快讯报告（Markdown格式）"""

    from data_service import get_index, get_realtime

    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    # ---- 大盘 ----
    idx_data = get_index()
    sh = idx_data.get("sh000001", {})
    sz = idx_data.get("sz399001", {})
    cy = idx_data.get("sz399006", {})

    lines = []
    lines.append(f"📊 **盘中快讯 {now}**")
    lines.append(
        f"📈 大盘：上证{sh.get('price','--')}({sh.get('change_pct',0):+.2f}%)  "
        f"深成{sz.get('price','--')}({sz.get('change_pct',0):+.2f}%)  "
        f"创业板{cy.get('price','--')}({cy.get('change_pct',0):+.2f}%)"
    )
    lines.append("")

    # ---- 持仓 ----
    if codes is None:
        config = _read_config()
        codes = list(config.keys())

    if not codes:
        lines.append("⚠️ 无持仓数据")
        return "\n".join(lines)

    rt = get_realtime(codes)
    config = _read_config()

    lines.append("📌 **持仓动态**：")
    lines.append("| 股票 | 现价 | 涨跌 | 盈亏 | 仓位 |")
    lines.append("|------|------|------|------|------|")

    advices = []

    for code in codes:
        stock = rt.get(code, {})
        cfg = config.get(code, {})
        name = stock.get("name") or cfg.get("name", code)
        price = stock.get("price")
        change_pct = stock.get("change_pct")
        cost = cfg.get("cost")
        position = cfg.get("position")

        price_str = f"{price:.2f}" if price else "--"
        change_str = f"{change_pct:+.2f}%" if change_pct is not None else "--"

        if cost and price and cost > 0:
            profit_pct = (price - cost) / cost * 100
            profit_str = f"{profit_pct:+.1f}%"
        else:
            profit_str = "--"

        pos_str = f"{position:.1f}%" if position else "--"

        lines.append(f"| {name} | {price_str} | {change_str} | {profit_str} | {pos_str} |")

        # 逐只建议
        if change_pct is not None:
            if change_pct > 5:
                advices.append(f"{name}强势上涨，持有为主")
            elif change_pct > 2:
                advices.append(f"{name}温和上涨，可继续持有")
            elif change_pct > 0:
                advices.append(f"{name}小幅波动，观望为主")
            elif change_pct > -2:
                advices.append(f"{name}小幅回调，暂持观望")
            elif change_pct > -5:
                advices.append(f"{name}明显下跌，注意风险")
            else:
                advices.append(f"{name}大幅下跌，建议减仓")
        else:
            advices.append(f"{name}数据缺失，暂无法判断")

    lines.append("")
    lines.append("💡 **操作建议**：")
    for a in advices:
        lines.append(f"  • {a}")

    return "\n".join(lines)


def generate_daily(code: str) -> str:
    """生成个股深度分析报告"""

    from data_service import get_realtime, get_money_flow
    from analysis_service import calc_indicators, calc_signal, calc_risk

    config = _read_config()
    cfg = config.get(code, {})
    cost = cfg.get("cost")

    rt = get_realtime([code])
    stock = rt.get(code, {})
    name = stock.get("name") or cfg.get("name", "")

    ind = calc_indicators(code)
    sig = calc_signal(code, cost)
    risk = calc_risk(code, cost)
    mf = get_money_flow(code, days=5)

    price = ind.get("price", stock.get("price", 0))
    profit_pct = sig.get("profit_pct")

    lines = []
    title_name = f"{name}({code})" if name else code
    lines.append(f"📋 **{title_name} 深度分析**")

    profit_str = f"{profit_pct:+.1f}%" if profit_pct is not None else "--"
    lines.append(f"💰 现价：{price} | 盈亏：{profit_str}")
    lines.append(f"📊 信号：{sig.get('signal','--')}（{sig.get('score','--')}分） | 风险：{risk.get('risk_level','--')}（{risk.get('risk_score','--')}/10）")
    lines.append("")

    # 技术指标
    macd = ind.get("macd", {})
    rsi = ind.get("rsi", {})
    kdj = ind.get("kdj", {})
    boll = ind.get("boll", {})
    ma = ind.get("ma", {})

    lines.append("**技术指标**：")
    lines.append(f"- MACD：{macd.get('signal','--')}（DIF:{macd.get('dif','--')} DEA:{macd.get('dea','--')}）")
    lines.append(f"- RSI：{rsi.get('rsi6','--')}/{rsi.get('rsi12','--')}/{rsi.get('rsi24','--')}（{rsi.get('state','--')}）")
    lines.append(f"- KDJ：K:{kdj.get('k','--')} D:{kdj.get('d','--')} J:{kdj.get('j','--')}（{kdj.get('signal','--')}）")
    lines.append(f"- 布林：{boll.get('position','--')}（上{boll.get('upper','--')}/中{boll.get('mid','--')}/下{boll.get('lower','--')}）")
    lines.append(f"- 均线：{ma.get('trend','--')}（MA5:{ma.get('ma5','--')} MA20:{ma.get('ma20','--')}）")
    lines.append("")

    # 资金面
    mf_summary = mf.get("summary", {})
    lines.append(f"**资金面**：{mf_summary.get('main_trend','--')} | 最新：{mf_summary.get('latest_signal','--')}")
    lines.append("")

    # 关键价位
    kl = sig.get("key_levels", {})
    lines.append(f"**关键价位**：支撑{kl.get('support','--')} | 压力{kl.get('pressure','--')} | 止损{kl.get('stop_loss','--')}")
    lines.append("")

    # 建议
    lines.append(f"💡 **建议**：{risk.get('advice','--')}")

    return "\n".join(lines)


def save_report(content: str, filename: str) -> str:
    """保存报告到 report/output/ 目录，返回保存路径"""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(base_dir, "report", "output")
    os.makedirs(out_dir, exist_ok=True)
    filepath = os.path.join(out_dir, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    return filepath


if __name__ == "__main__":
    print("=== 盘中快讯 ===")
    brief = generate_brief(["601016", "601778", "002067"])
    print(brief)
    path1 = save_report(brief, "brief_test.md")
    print(f"\n已保存: {path1}")

    print("\n" + "=" * 40 + "\n")

    print("=== 个股深度分析 ===")
    daily = generate_daily("601016")
    print(daily)
    path2 = save_report(daily, "601016_daily_test.md")
    print(f"\n已保存: {path2}")
