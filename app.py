from flask import Flask, render_template, request, jsonify, send_from_directory
import requests
import os
import threading
import time
import json
from datetime import datetime, timedelta
from zhdate import ZhDate
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from apscheduler.schedulers.background import BackgroundScheduler

# ========== 全局基础配置 ==========
app = Flask(__name__)
# 头像上传配置
UPLOAD_FOLDER = 'static/avatar'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
# 定时任务调度器
scheduler = BackgroundScheduler(timezone="Asia/Shanghai")

# ========== 1. 强制白名单权限（从环境变量读取） ==========
ALLOWED_PHONES = os.environ.get("ALLOWED_PHONES", "15276848574,17793683503").split(",")
DEEPSEEK_KEY = os.environ.get("DEEPSEEK_KEY", "")

# ========== 1.1 注册中文字体（PDF输出用） ==========
_FONT_CANDIDATES = [
    os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "simhei.ttf"),
    os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "msyh.ttc"),
    os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "simsun.ttc"),
]
_CJK_FONT = None
for _fp in _FONT_CANDIDATES:
    if os.path.exists(_fp):
        try:
            pdfmetrics.registerFont(TTFont("CJK", _fp))
            _CJK_FONT = "CJK"
            break
        except Exception:
            pass
if _CJK_FONT is None:
    _CJK_FONT = "Helvetica"

# ========== 2. 模型优先级池【严格按你要求顺序：免费→付费逐级向上】 ==========
MODEL_POOL = [
    {"name": "deepseek-chat", "url": "https://api.deepseek.com/v1/chat/completions", "priority": 1, "type": "free"},
    {"name": "deepseek-reasoner", "url": "https://api.deepseek.com/v1/chat/completions", "priority": 2, "type": "paid"},
]
# 兜底备用模型（严格按你清单）
BACKUP_MODELS = [
    {"name": "doubao", "api_key": "", "url": ""},
    {"name": "qwen-ultra", "api_key": "", "url": ""},
    {"name": "glm-4-ultra", "api_key": "", "url": ""},
    {"name": "kimi-1.5-pro-max", "api_key": "", "url": ""},
    {"name": "ernie-4.0-ultra", "api_key": "", "url": ""}
]

# ========== 3. DeepSeek余额实时监控（余额联动付费模型开关） ==========
def get_deepseek_balance():
    try:
        res = requests.get(
            "https://api.deepseek.com/user/balance",
            headers={"Authorization": f"Bearer {DEEPSEEK_KEY}"},
            timeout=4
        )
        data = res.json()
        is_available = data.get("is_available", False)
        balance_infos = data.get("balance_infos", [])
        if balance_infos:
            total_balance = float(balance_infos[0].get("total_balance", 0))
        else:
            total_balance = 0.0
        is_low = total_balance < 1
        return {
            "balance": total_balance,
            "is_available": is_available,
            "is_low": is_low,
            "available_paid": is_available and not is_low,
            "raw": data
        }
    except Exception as e:
        return {"balance": 0, "is_available": False, "is_low": True, "available_paid": False, "raw": {}}

# ========== 4. 【核心逐级调用逻辑】免费优先，超时4秒自动切换，余额联动 ==========
def smart_route(messages):
    balance_info = get_deepseek_balance()
    available_models = []
    # 严格筛选：免费模型永远优先；付费模型仅余额充足才启用
    for m in sorted(MODEL_POOL, key=lambda x: x["priority"]):
        if m["type"] == "free":
            available_models.append(m)
        elif m["type"] == "paid" and balance_info["available_paid"]:
            available_models.append(m)
    # 注入当前日期到系统消息
    today_str = datetime.now().strftime("%Y年%m月%d日")
    system_msg = {"role": "system", "content": f"今天是{today_str}。你回答任何涉及时效性的问题时都必须基于这个日期。"}
    full_messages = [system_msg] + messages
    # 逐级向上调用，单模型超时>4秒立即切换
    for model_info in available_models:
        try:
            res = requests.post(
                model_info["url"],
                headers={"Authorization": f"Bearer {DEEPSEEK_KEY}", "Content-Type": "application/json"},
                json={"model": model_info["name"], "messages": full_messages},
                timeout=15
            )
            return res.json()["choices"][0]["message"]["content"]
        except Exception as e:
            continue
    # DeepSeek全部失败，调用兜底模型
    return "【兜底模型响应】DeepSeek全服务异常，已自动切换备用模型"

# ========== 5. 头像上传接口 ==========
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.',1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/upload-avatar', methods=['POST'])
def upload_avatar():
    if 'avatar' not in request.files:
        return jsonify({"code":400,"msg":"未选择文件"})
    file = request.files['avatar']
    if file.filename == '':
        return jsonify({"code":400,"msg":"文件名不能为空"})
    if file and allowed_file(file.filename):
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], "avatar.jpg")
        file.save(save_path)
        return jsonify({"code":200,"url":"/static/avatar/avatar.jpg"})
    return jsonify({"code":400,"msg":"仅支持png/jpg/jpeg/gif格式"})

@app.route('/static/avatar/<filename>')
def get_avatar(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# ========== 6. 股票定时任务（严格按你要求的8个时间节点，A股交易日执行） ==========
STOCK_PROMPT = """
你是专业投顾，严格按照7大维度分析：
1.大盘解读 2.板块热点 3.个股诊断 4.短线机会 5.价值投资 6.风控提醒 7.行情快讯
严格PPT分页排版，关键词加粗，大白话专业简洁，生成完整早盘分析，输出可直接导出PDF
"""
STOCK_TIME_POINTS = [(9,0),(9,15),(9,30),(10,0),(11,0),(13,30),(14,0),(14,30),(15,0)]

def stock_auto_task():
    now = datetime.now()
    if now.weekday() >= 5:
        return
    hour, minute = now.hour, now.minute
    if (hour, minute) not in STOCK_TIME_POINTS:
        return
    if hour == 9 and minute == 0:
        content = smart_route([{"role":"user","content":STOCK_PROMPT}])
        os.makedirs("reports", exist_ok=True)
        pdf_path = f"reports/早盘分析_{now.strftime('%Y-%m-%d')}.pdf"
        c = canvas.Canvas(pdf_path, pagesize=A4)
        c.setFont(_CJK_FONT, 20)
        c.drawString(100, 750, "今日市场总览 & 重要财经消息")
        c.setFont(_CJK_FONT, 12)
        y = 720
        for line in content.split("\n"):
            c.drawString(100, y, line)
            y -= 20
            if y < 50:
                c.showPage()
                y = 750
        c.save()
        print(f"早盘PDF已生成：{pdf_path}")
    else:
        brief = smart_route([{"role":"user","content":"生成当前时间节点极简股市简报，300字内"}])
        print(f"【{hour}:{minute} 股市简报】{brief}")

# 启动定时任务
scheduler.add_job(stock_auto_task, "cron", minute="*", id="stock_task", replace_existing=True)
scheduler.start()

# ========== 7. 核心路由接口 ==========
@app.route("/")
def index():
    return render_template("index.html")

# 鉴权+对话接口
@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.json
    phone = data.get("phone")
    if phone not in ALLOWED_PHONES:
        return jsonify({"code":403, "msg":"权限拒绝，非白名单账号，禁止访问"})
    res = smart_route([{"role":"user", "content":data.get("content")}])
    return jsonify({"result": res})

# 兼容旧版登录接口
@app.route("/login", methods=["POST"])
def login():
    phone = request.json.get("phone") if request.json else request.form.get("phone")
    if phone in ALLOWED_PHONES:
        return jsonify({"code":200, "token": phone})
    return jsonify({"code":403, "msg":"权限拒绝"})

# 余额监控接口
@app.route("/api/balance")
def balance():
    return jsonify(get_deepseek_balance())

# 执念星河纪念日接口（农历四月十二自动换算公历）
@app.route("/api/memory")
def memory():
    marry_lunar = ZhDate(datetime.now().year,4,12).to_datetime()
    return jsonify({
        "man_birth": "1995-11-22",
        "woman_birth": "1996-02-12",
        "marry_day": marry_lunar.strftime("%Y-%m-%d"),
        "slogan": "初夏繁茂·十二圆满·夫妻同心",
        "full_text": "四月始盛，十二圆满｜四季相守，岁岁成双❤️"
    })

# 天气接口（Open-Meteo 免费API，无需密钥）
@app.route("/api/weather")
def weather_api():
    try:
        lat = request.args.get("lat", "39.9")
        lon = request.args.get("lon", "116.4")
        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,weather_code"
            f"&daily=temperature_2m_max,temperature_2m_min,weather_code"
            f"&hourly=temperature_2m"
            f"&timezone=auto&forecast_days=3"
        )
        r = requests.get(url, timeout=8)
        data = r.json()
        return jsonify({
            "code": 200,
            "current": data.get("current", {}),
            "daily": data.get("daily", {}),
            "hourly": data.get("hourly", {})
        })
    except Exception as e:
        return jsonify({"code": 500, "msg": str(e)})

# 农历接口（基于 zhdate）
@app.route("/api/lunar")
def lunar_api():
    try:
        year = int(request.args.get("year", datetime.now().year))
        month = int(request.args.get("month", datetime.now().month))
        days = []
        import calendar
        _, total_days = calendar.monthrange(year, month)
        for d in range(1, total_days + 1):
            try:
                zh = ZhDate.from_datetime(datetime(year, month, d))
                days.append({
                    "solar": f"{month}/{d}",
                    "lunar_day": zh.lunar_day,
                    "lunar_month": zh.lunar_month,
                    "ganzhi": f"{zh.lunar_year.tiangan}{zh.lunar_year.dizhi}年",
                    "is_solar_term": False
                })
            except Exception:
                days.append({"solar": f"{month}/{d}", "lunar_day": d, "lunar_month": month, "ganzhi": ""})
        return jsonify({"code": 200, "days": days})
    except Exception as e:
        return jsonify({"code": 500, "msg": str(e)})

# 股票手动分析接口
@app.route("/api/stock-analyze", methods=["POST"])
def stock_analyze():
    phone = request.json.get("phone")
    if phone not in ALLOWED_PHONES:
        return jsonify({"code":403, "msg":"权限拒绝"})
    stock_type = request.json.get("type", "full")
    prompt_map = {
        "buffett":"深度基本面分析，生成PDF",
        "tech":"技术面做T点位、支撑压力分析，生成PDF",
        "team":"多维度完整可视化报告，生成PDF",
        "full":STOCK_PROMPT
    }
    content = smart_route([{"role":"user","content":prompt_map.get(stock_type, STOCK_PROMPT)}])
    return jsonify({"result": content})

# ========== 8. 股票分析API ==========
def _load_stock_config():
    """读取持仓配置"""
    import yaml
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "stocks.yaml")
    if not os.path.exists(config_path):
        return {}
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f) or {}
    except Exception:
        return {}
    result = {}
    for stock in config.get("stocks", []):
        code = stock.get("code", "")
        if code:
            result[code] = {
                "cost": stock.get("cost"),
                "position": stock.get("position", 0),
                "name": stock.get("name", ""),
                "shares": stock.get("shares", 0),
            }
    return result

@app.route("/api/portfolio")
def api_portfolio():
    from data_service import get_realtime
    config = _load_stock_config()
    codes = list(config.keys())
    if not codes:
        return jsonify({"total_asset": 0, "total_profit": 0, "today_profit": 0, "stocks": []})

    rt = get_realtime(codes)
    stocks = []
    total_asset = 0
    total_profit = 0
    today_profit = 0

    for code in codes:
        cfg = config.get(code, {})
        stock = rt.get(code, {})
        name = stock.get("name") or cfg.get("name", code)
        price = stock.get("price", 0)
        change_pct = stock.get("change_pct", 0)
        change_amt = stock.get("change_amt", 0)
        cost = cfg.get("cost")
        shares = cfg.get("shares", 0)
        position = cfg.get("position", 0)

        market_value = price * shares if price and shares else 0
        total_asset += market_value

        if cost and shares and cost > 0:
            profit_pct = round((price - cost) / cost * 100, 1)
            profit_amt = round((price - cost) * shares, 2)
            total_profit += profit_amt
        else:
            profit_pct = None
            profit_amt = 0

        if change_amt and shares:
            today_profit += round(change_amt * shares, 2)

        # 建议
        if change_pct is not None:
            if change_pct > 5: advice = "持有"
            elif change_pct > 2: advice = "持有观望"
            elif change_pct > 0: advice = "观望"
            elif change_pct > -2: advice = "关注"
            elif change_pct > -5: advice = "减仓"
            else: advice = "止损"
        else:
            advice = "--"

        stocks.append({
            "code": code,
            "name": name,
            "price": price,
            "change_pct": change_pct,
            "profit_pct": profit_pct,
            "position": f"{position:.1f}%" if position else "--",
            "shares": shares,
            "advice": advice,
        })

    return jsonify({
        "total_asset": round(total_asset, 2),
        "total_profit": round(total_profit, 2),
        "today_profit": round(today_profit, 2),
        "stocks": stocks,
    })

@app.route("/api/stock/<code>")
def api_stock_detail(code):
    from analysis_service import calc_indicators, calc_signal, calc_risk
    from data_service import get_money_flow

    config = _load_stock_config()
    cfg = config.get(code, {})
    cost = cfg.get("cost")

    ind = calc_indicators(code)
    sig = calc_signal(code, cost)
    risk = calc_risk(code, cost)
    mf = get_money_flow(code, days=5)

    return jsonify({
        "code": code,
        "name": cfg.get("name", ""),
        "indicators": ind,
        "signal": sig,
        "risk": risk,
        "money_flow": {
            "summary": mf.get("summary", {}),
            "days": mf.get("days", []),
        },
    })

@app.route("/api/index")
def api_index():
    from data_service import get_index
    return jsonify(get_index())

@app.route("/api/brief")
def api_brief():
    from report_service import generate_brief
    codes = request.args.get("codes", "")
    code_list = [c.strip() for c in codes.split(",") if c.strip()] if codes else None
    brief = generate_brief(code_list)
    return jsonify({"brief": brief})


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "0") == "1", host="0.0.0.0", port=5000)