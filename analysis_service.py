# -*- coding: utf-8 -*-
"""
技术指标计算服务 - MACD / RSI / KDJ / 布林带 / 均线系统
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import ta


def calc_indicators(code: str) -> dict:
    """计算技术指标并返回信号判断"""

    from data_service import get_kline

    df = get_kline(code, count=250)
    if df.empty:
        return {"code": code, "error": "K线数据为空"}

    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    price = float(close.iloc[-1])

    # ---- MACD ----
    macd_ind = ta.trend.MACD(close)
    macd_dif = macd_ind.macd()
    macd_dea = macd_ind.macd_signal()
    macd_bar = macd_ind.macd_diff()

    dif_now = float(macd_dif.iloc[-1])
    dea_now = float(macd_dea.iloc[-1])
    bar_now = float(macd_bar.iloc[-1])
    dif_prev = float(macd_dif.iloc[-2])
    dea_prev = float(macd_dea.iloc[-2])

    if bar_now > 0:
        macd_signal = "多头"
    else:
        macd_signal = "空头"

    if dif_prev < dea_prev and dif_now > dea_now:
        macd_signal = "金叉"
    elif dif_prev > dea_prev and dif_now < dea_now:
        macd_signal = "死叉"

    # ---- RSI ----
    rsi6_val = float(ta.momentum.RSIIndicator(close, window=6).rsi().iloc[-1])
    rsi12_val = float(ta.momentum.RSIIndicator(close, window=12).rsi().iloc[-1])
    rsi24_val = float(ta.momentum.RSIIndicator(close, window=24).rsi().iloc[-1])

    if rsi6_val > 80:
        rsi_state = "超买"
    elif rsi6_val < 20:
        rsi_state = "超卖"
    else:
        rsi_state = "中性"

    # ---- KDJ ----
    stoch = ta.momentum.StochasticOscillator(high, low, close, window=9, smooth_window=3)
    k_val = float(stoch.stoch().iloc[-1])
    d_val = float(stoch.stoch_signal().iloc[-1])
    j_val = 3 * k_val - 2 * d_val

    if k_val > d_val and k_val < 20:
        kdj_signal = "超卖金叉"
    elif k_val < d_val and k_val > 80:
        kdj_signal = "超买死叉"
    elif k_val > d_val:
        kdj_signal = "多头"
    elif k_val < d_val:
        kdj_signal = "空头"
    else:
        kdj_signal = "均衡"

    # ---- 布林带 ----
    boll = ta.volatility.BollingerBands(close, window=20, window_dev=2)
    upper = float(boll.bollinger_hband().iloc[-1])
    mid = float(boll.bollinger_mavg().iloc[-1])
    lower = float(boll.bollinger_lband().iloc[-1])

    if price < lower:
        boll_pos = "下轨下方"
    elif price > upper:
        boll_pos = "上轨上方"
    elif price < mid:
        boll_pos = "中下"
    else:
        boll_pos = "中上"

    # ---- 均线系统 ----
    ma5 = float(df["MA5"].iloc[-1])
    ma10 = float(df["MA10"].iloc[-1])
    ma20 = float(df["MA20"].iloc[-1])
    ma60 = float(df["MA60"].iloc[-1])

    if pd.notna(ma5) and pd.notna(ma10) and pd.notna(ma20) and pd.notna(ma60):
        if ma5 > ma10 > ma20 > ma60:
            ma_trend = "多头排列"
        elif ma5 < ma10 < ma20 < ma60:
            ma_trend = "空头排列"
        else:
            ma_trend = "纠缠"
    else:
        ma_trend = "数据不足"

    price_vs_ma5 = f"{(price - ma5) / ma5 * 100:+.1f}%" if pd.notna(ma5) else "--"

    return {
        "code": code,
        "price": round(price, 2),
        "macd": {
            "dif": round(dif_now, 4),
            "dea": round(dea_now, 4),
            "macd_bar": round(bar_now, 4),
            "signal": macd_signal,
        },
        "rsi": {
            "rsi6": round(rsi6_val, 1),
            "rsi12": round(rsi12_val, 1),
            "rsi24": round(rsi24_val, 1),
            "state": rsi_state,
        },
        "kdj": {
            "k": round(k_val, 1),
            "d": round(d_val, 1),
            "j": round(j_val, 1),
            "signal": kdj_signal,
        },
        "boll": {
            "upper": round(upper, 2),
            "mid": round(mid, 2),
            "lower": round(lower, 2),
            "position": boll_pos,
        },
        "ma": {
            "trend": ma_trend,
            "price_vs_ma5": price_vs_ma5,
            "ma5": round(ma5, 2) if pd.notna(ma5) else None,
            "ma10": round(ma10, 2) if pd.notna(ma10) else None,
            "ma20": round(ma20, 2) if pd.notna(ma20) else None,
            "ma60": round(ma60, 2) if pd.notna(ma60) else None,
        },
    }


def calc_signal(code: str, cost: float = None) -> dict:
    """综合技术面+资金面打分，给出交易信号"""

    from data_service import get_money_flow, get_kline

    ind = calc_indicators(code)
    if "error" in ind:
        return {"code": code, "signal": "数据不足", "score": 0, "reason": ind["error"]}

    mf = get_money_flow(code, days=5)

    # ---- 技术面打分(满分60) ----
    score = 0
    breakdown = {}

    # MACD
    macd_sig = ind["macd"]["signal"]
    if macd_sig == "金叉":       v = 15
    elif macd_sig == "死叉":     v = -15
    elif macd_sig == "多头":     v = 8
    elif macd_sig == "空头":     v = -8
    else:                        v = 0
    score += v; breakdown["macd"] = v

    # RSI
    rsi_state = ind["rsi"]["state"]
    if rsi_state == "超卖":      v = 10
    elif rsi_state == "超买":    v = -10
    else:                        v = 0
    score += v; breakdown["rsi"] = v

    # KDJ
    kdj_sig = ind["kdj"]["signal"]
    if kdj_sig == "超卖金叉":    v = 10
    elif kdj_sig == "超买死叉":  v = -10
    elif kdj_sig == "多头":      v = 5
    elif kdj_sig == "空头":      v = -5
    else:                        v = 0
    score += v; breakdown["kdj"] = v

    # 均线排列
    ma_trend = ind["ma"]["trend"]
    if ma_trend == "多头排列":   v = 15
    elif ma_trend == "空头排列": v = -15
    else:                        v = 0
    score += v; breakdown["ma"] = v

    # 布林位置
    boll_pos = ind["boll"]["position"]
    if boll_pos == "下轨下方":   v = 10
    elif boll_pos == "上轨上方": v = -10
    elif boll_pos == "中下":     v = 3
    elif boll_pos == "中上":     v = -3
    else:                        v = 0
    score += v; breakdown["boll"] = v

    tech_score = score

    # ---- 资金面打分(满分40) ----
    money_score = 0

    mf_trend = mf.get("summary", {}).get("main_trend", "")
    if mf_trend == "持续流入":       v = 20
    elif mf_trend == "持续流出":     v = -20
    else:                            v = 0
    money_score += v

    mf_signal = mf.get("summary", {}).get("latest_signal", "")
    if mf_signal == "主力抢筹":      v = 20
    elif mf_signal == "主力出逃":    v = -20
    else:                            v = 0
    money_score += v

    breakdown["money"] = money_score

    total = tech_score + money_score  # 范围 -100 ~ +100

    # ---- 判定 ----
    if total >= 40:
        signal = "强烈买入"
    elif total >= 20:
        signal = "买入"
    elif total >= -19:
        signal = "观望"
    elif total >= -39:
        signal = "卖出"
    else:
        signal = "强烈卖出"

    # ---- 关键价位 ----
    price = ind["price"]
    kline_data = get_kline(code, count=20)
    low20 = float(kline_data["low"].min()) if not kline_data.empty else price
    high20 = float(kline_data["high"].max()) if not kline_data.empty else price

    support = min(
        ind["ma"]["ma5"] or price,
        ind["boll"]["lower"],
        low20,
    )
    pressure = max(
        ind["ma"]["ma5"] or price,
        ind["boll"]["upper"],
        high20,
    )
    stop_loss = round(support * 0.97, 2)

    # ---- 理由 ----
    reasons = []
    label_map = {"macd": "MACD", "rsi": "RSI", "kdj": "KDJ", "ma": "均线", "boll": "布林", "money": "资金"}
    for k, v in label_map.items():
        if breakdown.get(k, 0) < 0:
            reasons.append(v)

    # ---- 盈亏 ----
    profit_pct = None
    if cost is not None and cost > 0:
        profit_pct = round((price - cost) / cost * 100, 1)

    result = {
        "code": code,
        "signal": signal,
        "score": total,
        "breakdown": breakdown,
        "key_levels": {
            "support": round(support, 2),
            "pressure": round(pressure, 2),
            "stop_loss": round(stop_loss, 2),
        },
        "reason": " + ".join(reasons) + "偏空" if reasons else "多空均衡",
    }
    if profit_pct is not None:
        result["profit_pct"] = profit_pct

    return result


def calc_risk(code: str, cost: float = None) -> dict:
    """评估个股风险等级，每项1-10分（10=最高风险）"""

    from data_service import get_money_flow, get_kline

    # ---- 1. 技术风险 ----
    tech_risk = 1
    ind = calc_indicators(code)
    if "error" not in ind:
        if ind["ma"]["trend"] == "空头排列":
            tech_risk += 3
        ma20 = ind["ma"]["ma20"]
        if ma20 is not None and ind["price"] < ma20:
            tech_risk += 2
        if ind["macd"]["signal"] in ("死叉", "空头"):
            tech_risk += 2
        rsi_state = ind["rsi"]["state"]
        if rsi_state == "超卖":
            tech_risk += 1
        elif rsi_state == "超买":
            tech_risk += 2
    tech_risk = min(tech_risk, 10)

    # ---- 2. 资金风险 ----
    money_risk = 1
    mf = get_money_flow(code, days=5)
    if mf:
        summary = mf.get("summary", {})
        if summary.get("main_trend") == "持续流出":
            money_risk += 3
        if summary.get("latest_signal") == "主力出逃":
            money_risk += 3
        days = mf.get("days", [])
        if days:
            latest = days[-1]
            if latest.get("main_net", 0) < -10000:
                money_risk += 2
    money_risk = min(money_risk, 10)

    # ---- 3. 仓位风险 ----
    pos_risk = 1
    try:
        import yaml
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "stocks.yaml")
        if os.path.exists(config_path):
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f) or {}
            single_pct = 0
            for stock in config.get("stocks", []):
                if stock.get("code") == code:
                    single_pct = stock.get("position", 0)
                    break
            if single_pct > 50:
                pos_risk += 5
            elif single_pct > 30:
                pos_risk += 3
        else:
            pos_risk = 3
    except Exception:
        pos_risk = 3
    pos_risk = min(pos_risk, 10)

    # ---- 4. 亏损风险 ----
    loss_risk = 1
    if cost is not None and cost > 0:
        price = ind.get("price", 0)
        if price > 0:
            loss_pct = (price - cost) / cost * 100
            if loss_pct < -20:
                loss_risk += 6
            elif loss_pct < -10:
                loss_risk += 4
            elif loss_pct < -5:
                loss_risk += 2
    else:
        loss_risk = 3
    loss_risk = min(loss_risk, 10)

    # ---- 5. 波动风险 ----
    vol_risk = 1
    try:
        df = get_kline(code, count=5)
        if not df.empty:
            high = df["high"].astype(float)
            low = df["low"].astype(float)
            amplitudes = (high - low) / low * 100
            avg_amp = float(amplitudes.mean())
            if avg_amp > 8:
                vol_risk += 6
            elif avg_amp > 5:
                vol_risk += 4
            elif avg_amp > 3:
                vol_risk += 2
    except Exception:
        pass
    vol_risk = min(vol_risk, 10)

    # ---- 综合 ----
    composite = round(
        tech_risk * 0.30 + money_risk * 0.25 + pos_risk * 0.20 + loss_risk * 0.15 + vol_risk * 0.10,
        1,
    )

    if composite >= 7:
        risk_level = "高风险"
        advice = "建议尽快止损离场"
    elif composite >= 5:
        risk_level = "较高风险"
        advice = "建议减仓至20%以下"
    elif composite >= 3:
        risk_level = "中等风险"
        advice = "注意关注"
    else:
        risk_level = "低风险"
        advice = "可正常持有"

    return {
        "code": code,
        "risk_score": composite,
        "risk_level": risk_level,
        "dimensions": {"技术": tech_risk, "资金": money_risk, "仓位": pos_risk, "亏损": loss_risk, "波动": vol_risk},
        "advice": advice,
    }


if __name__ == "__main__":
    import json

    print("=== 技术指标 ===")
    result = calc_indicators("601016")
    print(json.dumps(result, ensure_ascii=False, indent=2))

    print("\n=== 综合信号 ===")
    result = calc_signal("601016", cost=5.186)
    print(json.dumps(result, ensure_ascii=False, indent=2))

    print("\n=== 风险评估 ===")
    result = calc_risk("601016", cost=5.186)
    print(json.dumps(result, ensure_ascii=False, indent=2))
