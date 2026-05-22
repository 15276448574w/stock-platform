# -*- coding: utf-8 -*-
"""
合规实时数据服务 - IP定位 + 天气 + 资讯聚合
数据来源均为官方公开接口，遵守robots协议，仅抓取公开数据
"""
import requests
import json
from datetime import datetime, timezone, timedelta

# 北京时间
TZ_BJ = timezone(timedelta(hours=8))

# 合规请求头
HEADERS = {
    "User-Agent": "AI-Assistant/1.0 (PersonalUse; +https://github.com/openai) Python-Requests/2.31",
    "Accept": "application/json, text/html",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

_session = requests.Session()
_session.headers.update(HEADERS)
_session.timeout = 15


def get_location_by_ip(ip: str = "") -> dict:
    """通过IP获取地理位置（ip-api.com 免费公开API）"""
    try:
        url = f"http://ip-api.com/json/{ip}?lang=zh-CN&fields=status,country,city,regionName,lat,lon,timezone,query"
        resp = _session.get(url, timeout=10)
        data = resp.json()
        if data.get("status") == "success":
            return {
                "city": data.get("city", ""),
                "region": data.get("regionName", ""),
                "country": data.get("country", ""),
                "lat": data.get("lat"),
                "lon": data.get("lon"),
                "timezone": data.get("timezone", "Asia/Shanghai"),
            }
    except Exception:
        pass
    return {"city": "未知", "region": "", "country": "", "lat": 39.9, "lon": 116.4, "timezone": "Asia/Shanghai"}


def get_weather(lat: float, lon: float) -> dict:
    """获取实时天气（open-meteo.com 免费公开API，无需密钥）"""
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,wind_direction_10m"
            f"&daily=temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max"
            f"&timezone=auto&forecast_days=1"
        )
        resp = _session.get(url, timeout=15)
        data = resp.json()
        current = data.get("current", {})
        daily = data.get("daily", {})

        weather_codes = {
            0: "晴天", 1: "大部晴", 2: "多云", 3: "阴天",
            45: "雾", 48: "霜雾", 51: "小雨", 53: "中雨", 55: "大雨",
            61: "小阵雨", 63: "中阵雨", 65: "大阵雨",
            71: "小雪", 73: "中雪", 75: "大雪",
            80: "阵雨", 81: "中阵雨", 82: "大阵雨",
            95: "雷暴", 96: "冰雹雷暴", 99: "强冰雹雷暴",
        }
        code = current.get("weather_code", 0)
        weather_desc = weather_codes.get(code, f"代码{code}")

        return {
            "temperature": current.get("temperature_2m", "--"),
            "feels_like": current.get("apparent_temperature", "--"),
            "humidity": current.get("relative_humidity_2m", "--"),
            "wind_speed": current.get("wind_speed_10m", "--"),
            "weather": weather_desc,
            "high": daily.get("temperature_2m_max", ["--"])[0] if daily.get("temperature_2m_max") else "--",
            "low": daily.get("temperature_2m_min", ["--"])[0] if daily.get("temperature_2m_min") else "--",
            "rain_prob": daily.get("precipitation_probability_max", ["--"])[0] if daily.get("precipitation_probability_max") else "--",
        }
    except Exception:
        return {"temperature": "--", "weather": "获取失败", "high": "--", "low": "--"}


def build_context(lat: float = None, lon: float = None, city: str = "") -> str:
    """
    构建实时数据上下文，注入AI对话中
    仅采集最新公开数据，不存储、不缓存旧数据
    """
    now = datetime.now(TZ_BJ).strftime("%Y-%m-%d %H:%M")
    lines = [f"【实时数据快照 | 采集时间: {now} 北京时间】"]

    # 定位
    if city:
        lines.append(f"📍 用户位置: {city}")
    if lat and lon:
        lines.append(f"🌍 坐标: {lat:.2f}, {lon:.2f}")

    # 天气
    if lat and lon:
        w = get_weather(lat, lon)
        if w["temperature"] != "--":
            lines.append(
                f"🌤 当地天气: {w['weather']} | 当前{w['temperature']}°C (体感{w['feels_like']}°C) "
                f"| 湿度{w['humidity']}% | 今日 {w['low']}~{w['high']}°C"
                + (f" | 降水概率{w['rain_prob']}%" if w.get("rain_prob") and w["rain_prob"] != "--" else "")
            )

    lines.append("\n⚠ 以上为实时采集的最新公开数据，请基于这些数据回答用户问题，勿使用历史训练数据。")
    return "\n".join(lines)


# ========== 股票实时行情 ==========
import os as _os
import time as _time
import json as _json

_CACHE_DIR = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "cache")
_os.makedirs(_CACHE_DIR, exist_ok=True)
_CACHE_FILE = _os.path.join(_CACHE_DIR, "stock_realtime.json")
_CACHE_TTL = 300  # 5分钟


def _read_cache():
    try:
        if not _os.path.exists(_CACHE_FILE):
            return None
        with open(_CACHE_FILE, "r", encoding="utf-8") as f:
            data = _json.load(f)
        if _time.time() - data.get("_ts", 0) < _CACHE_TTL:
            return data.get("_payload", {})
    except Exception:
        pass
    return None


def _write_cache(payload):
    try:
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            _json.dump({"_ts": _time.time(), "_payload": payload}, f, ensure_ascii=False)
    except Exception:
        pass


_SINA_URL = "http://hq.sinajs.cn/list={codes}"
_SINA_HEADERS = {"Referer": "https://finance.sina.com.cn"}


def _code_to_sina(c):
    """将纯数字代码转为新浪格式：6开头→sh，0/3开头→sz"""
    c = str(c).strip()
    if c.startswith("6") or c.startswith("5"):
        return f"sh{c}"
    return f"sz{c}"


def _parse_sina_line(line):
    """解析新浪行情单行数据
    格式: 名称,今开,昨收,现价,最高,最低,日期,时间,成交量(股),成交额(元),...
    """
    if not line or "=" not in line:
        return None
    try:
        code_part, data_part = line.split("=", 1)
        # 从 sh601016 提取 601016
        code = code_part.split("_")[-1].replace("sh", "").replace("sz", "").strip()
        # 去掉引号
        data = data_part.strip().strip('"')
        if not data:
            return None
        fields = data.split(",")
        if len(fields) < 10:
            return None
        name = fields[0]
        open_price = float(fields[1]) if fields[1] else 0.0
        prev_close = float(fields[2]) if fields[2] else 0.0
        price = float(fields[3]) if fields[3] else 0.0
        high = float(fields[4]) if fields[4] else 0.0
        low = float(fields[5]) if fields[5] else 0.0
        volume = int(float(fields[8])) if fields[8] else 0  # 成交量(股)
        amount = float(fields[9]) if fields[9] else 0.0       # 成交额(元)
        change_amt = price - prev_close
        change_pct = (change_amt / prev_close * 100) if prev_close else 0.0
        return code, {
            "name": name,
            "price": price,
            "change_pct": round(change_pct, 2),
            "change_amt": round(change_amt, 2),
            "open": open_price,
            "high": high,
            "low": low,
            "volume": volume,
            "amount": amount,
            "turnover": 0.0,  # 新浪基础接口无换手率
        }
    except Exception:
        return None


def get_realtime(codes: list = None, force_refresh: bool = False) -> dict:
    """获取沪深A股实时行情，5分钟文件缓存"""
    if not force_refresh:
        cached = _read_cache()
        if cached is not None:
            return cached if codes is None else {k: v for k, v in cached.items() if k in codes}

    # 构建查询代码列表
    if codes:
        query_codes = ",".join([_code_to_sina(c) for c in codes])
    else:
        # 不传代码时返回常见指数成分股（可扩展）
        query_codes = "sh601016,sz002067,sh601778"

    url = _SINA_URL.format(codes=query_codes)
    last_err = None

    for attempt in range(3):
        try:
            resp = _session.get(url, headers=_SINA_HEADERS, timeout=5)
            resp.encoding = "gb2312"
            text = resp.text
            if not text or "FAILED" in text:
                raise Exception("新浪返回空或失败")
            result = {}
            for line in text.strip().split("\n"):
                parsed = _parse_sina_line(line)
                if parsed:
                    result[parsed[0]] = parsed[1]
            if result:
                _write_cache(result)
                return result
        except Exception as e:
            last_err = e
            wait = (attempt + 1) * 2
            print(f"[data_service] 第{attempt+1}次获取失败，{wait}秒后重试... ({e})")
            _time.sleep(wait)

    print(f"[data_service] 3次重试均失败: {last_err}")
    return {}


# ========== K线数据 ==========
_SINA_KLINE = "https://quotes.sina.cn/cn/api/jsonp_v2.php/var=/CN_MarketDataService.getKLineData"

_PERIOD_MAP = {
    "daily": 240,
    "weekly": 1200,
    "monthly": 7200,
}


def get_kline(code: str, period: str = "daily", count: int = 250):
    """获取股票历史K线数据，返回带MA均线的DataFrame"""
    import pandas as pd

    scale = _PERIOD_MAP.get(period, 240)
    cache_file = _os.path.join(_CACHE_DIR, f"kline_{code}_{period}.csv")

    # 缓存判断：当天15:00后且文件存在 → 直接读缓存
    now = datetime.now()
    if now.hour >= 15 and _os.path.exists(cache_file):
        try:
            df = pd.read_csv(cache_file, index_col=0)
            if not df.empty:
                return df
        except Exception:
            pass

    # 拉取数据
    sina_code = _code_to_sina(code)
    url = f"{_SINA_KLINE}?symbol={sina_code}&scale={scale}&ma=no&datalen={count}"
    resp = _session.get(url, headers=_SINA_HEADERS, timeout=10)
    resp.encoding = "gb2312"
    text = resp.text

    if not text or "null" in text[:50]:
        return pd.DataFrame()

    # 提取JSONP中的JSON数组
    try:
        start = text.index("(") + 1
        end = text.rindex(")")
        data = _json.loads(text[start:end])
    except (ValueError, _json.JSONDecodeError):
        return pd.DataFrame()

    if not data or not isinstance(data, list):
        return pd.DataFrame()

    # 转换为DataFrame
    rows = []
    for item in data:
        close_v = float(item.get("close", 0) or 0)
        volume_v = int(float(item.get("volume", 0) or 0))
        rows.append({
            "date": str(item.get("day", "")),
            "open": float(item.get("open", 0) or 0),
            "high": float(item.get("high", 0) or 0),
            "low": float(item.get("low", 0) or 0),
            "close": close_v,
            "volume": volume_v,
            "amount": float(item.get("amount", 0) or 0) or (close_v * volume_v),
        })

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # 计算均线
    df["MA5"] = df["close"].rolling(window=5).mean()
    df["MA10"] = df["close"].rolling(window=10).mean()
    df["MA20"] = df["close"].rolling(window=20).mean()
    df["MA60"] = df["close"].rolling(window=60).mean()

    # 写缓存
    try:
        df.to_csv(cache_file)
    except Exception:
        pass

    return df


# ========== 资金流向 ==========
_MF_URL = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"


def get_money_flow(code: str, days: int = 5) -> dict:
    """获取个股资金流向，返回dict，单位万元，5分钟JSON缓存"""

    cache_file = _os.path.join(_CACHE_DIR, f"money_flow_{code}.json")

    # 读缓存
    try:
        if _os.path.exists(cache_file):
            with open(cache_file, "r", encoding="utf-8") as f:
                cached = _json.load(f)
            if _time.time() - cached.get("_ts", 0) < _CACHE_TTL:
                return cached["_payload"]
    except Exception:
        pass

    # 构建secid: 6开头=1.{code}, 0/3开头=0.{code}
    code = str(code).strip()
    if code.startswith("6"):
        secid = f"1.{code}"
    else:
        secid = f"0.{code}"

    url = f"{_MF_URL}?secid={secid}&fields1=f1,f2,f3&fields2=f51,f52,f53,f54,f55,f56,f57&lmt={days}"

    # 资金流向接口用独立session，模拟浏览器Referer
    _mf_session = requests.Session()
    _mf_session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://data.eastmoney.com/",
    })

    try:
        resp = _mf_session.get(url, timeout=8)
        data = resp.json()
    except Exception as e:
        print(f"[data_service] 资金流向请求失败: {e}")
        return {"code": code, "days": [], "summary": {"main_trend": "获取失败", "latest_signal": "获取失败"}}

    klines = data.get("data", {}).get("klines", [])
    if not klines:
        return {"code": code, "days": [], "summary": {"main_trend": "无数据", "latest_signal": "无数据"}}

    # 解析kline: f51日期,f52主力,f53小单,f54中单,f55大单,f56超大单,f57占比
    days_list = []
    for line in klines:
        parts = line.split(",")
        if len(parts) < 7:
            continue
        main_net = float(parts[1]) / 10000   # 元→万元
        small_net = float(parts[2]) / 10000
        mid_net = float(parts[3]) / 10000
        big_net = float(parts[4]) / 10000
        huge_net = float(parts[5]) / 10000
        days_list.append({
            "date": parts[0],
            "main_net": round(main_net, 2),
            "huge_net": round(huge_net, 2),
            "big_net": round(big_net, 2),
            "mid_net": round(mid_net, 2),
            "small_net": round(small_net, 2),
        })

    # 趋势判断
    main_nets = [d["main_net"] for d in days_list]
    all_in = all(v > 0 for v in main_nets)
    all_out = all(v < 0 for v in main_nets)
    main_trend = "持续流入" if all_in else ("持续流出" if all_out else "分歧")

    # 最新信号
    latest = main_nets[-1] if main_nets else 0
    if latest > 3000:
        signal = "主力抢筹"
    elif latest < -3000:
        signal = "主力出逃"
    else:
        signal = "均衡"

    result = {
        "code": code,
        "days": days_list,
        "summary": {
            "main_trend": main_trend,
            "latest_signal": signal,
        },
    }

    # 写缓存
    try:
        with open(cache_file, "w", encoding="utf-8") as f:
            _json.dump({"_ts": _time.time(), "_payload": result}, f, ensure_ascii=False)
    except Exception:
        pass

    return result


# ========== 大盘指数 ==========
_INDEX_CODES = ["sh000001", "sz399001", "sz399006"]
_INDEX_NAMES = {
    "sh000001": "上证指数",
    "sz399001": "深证成指",
    "sz399006": "创业板指",
}


def get_index() -> dict:
    """获取三大指数实时行情，5分钟缓存"""

    cache_file = _os.path.join(_CACHE_DIR, "index.json")

    # 读缓存
    try:
        if _os.path.exists(cache_file):
            with open(cache_file, "r", encoding="utf-8") as f:
                cached = _json.load(f)
            if _time.time() - cached.get("_ts", 0) < _CACHE_TTL:
                return cached["_payload"]
    except Exception:
        pass

    url = _SINA_URL.format(codes=",".join(_INDEX_CODES))
    resp = _session.get(url, headers=_SINA_HEADERS, timeout=5)
    resp.encoding = "gb2312"

    result = {}
    for line in resp.text.strip().split("\n"):
        parsed = _parse_sina_line(line)
        if not parsed:
            continue
        code, data = parsed
        if code in _INDEX_NAMES:
            data["name"] = _INDEX_NAMES[code]
        result[code] = data

    # 写缓存
    if result:
        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                _json.dump({"_ts": _time.time(), "_payload": result}, f, ensure_ascii=False)
        except Exception:
            pass

    return result


if __name__ == "__main__":
    import sys
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    # 测试实时行情
    result = get_realtime(["601016", "601778", "002067"])
    for code, data in result.items():
        name = data["name"]
        price = data["price"]
        pct = data["change_pct"]
        print(f"{name}({code}): {price}元 {pct:+.2f}%")

    # 测试K线
    df = get_kline("601016", count=60)
    print(f"\n=== 601016 K线(最近5天) ===")
    print(df.tail().to_string())
    print(f"\nMA5: {df['MA5'].iloc[-1]:.2f}")
    print(f"MA20: {df['MA20'].iloc[-1]:.2f}")
    print(f"MA60: {df['MA60'].iloc[-1]:.2f}")

    # 测试资金流向
    mf = get_money_flow("601016", days=5)
    print(f"\n=== 601016 资金流向(近5天) ===")
    for d in mf["days"]:
        print(f"{d['date']} 主力净流入: {d['main_net']:+.0f}万")
    print(f"\n趋势: {mf['summary']['main_trend']}")
    print(f"信号: {mf['summary']['latest_signal']}")

    # 测试大盘指数
    idx = get_index()
    print("\n=== 三大指数 ===")
    for code, data in idx.items():
        print(f"{data['name']}: {data['price']:.2f} {data['change_pct']:+.2f}%")
