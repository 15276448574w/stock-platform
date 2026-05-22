# -*- coding: utf-8 -*-
"""
定时任务调度服务 - 交易日自动推送
"""
import sys
import os
import json
import datetime
import argparse
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from apscheduler.schedulers.blocking import BlockingScheduler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "scheduler")
os.makedirs(LOG_DIR, exist_ok=True)


def _read_schedule_config():
    """读取 config/schedule.yaml"""
    config_path = os.path.join(BASE_DIR, "config", "schedule.yaml")
    try:
        import yaml
        with open(config_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {"tasks": []}


def _read_stock_config():
    """读取 config/stocks.yaml 持仓信息"""
    config_path = os.path.join(BASE_DIR, "config", "stocks.yaml")
    try:
        import yaml
        with open(config_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}


def _log(msg: str):
    """写入日志到 scheduler/log.txt"""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{now}] {msg}"
    print(line)
    log_path = os.path.join(LOG_DIR, "log.txt")
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def is_trading_time() -> bool:
    """判断当前是否为交易时间（周一至周五 9:15-15:00）"""
    now = datetime.datetime.now()
    if now.weekday() >= 5:
        return False
    if now.hour < 9 or now.hour > 15:
        return False
    if now.hour == 9 and now.minute < 15:
        return False
    return True


def screen_stocks() -> list:
    """简易选股：对持仓股按信号评分排序，返回前3推荐"""
    from analysis_service import calc_signal

    stock_cfg = _read_stock_config()
    codes = [s.get("code") for s in stock_cfg.get("stocks", [])]
    if not codes:
        return []

    results = []
    for code in codes:
        cfg = next((s for s in stock_cfg.get("stocks", []) if s.get("code") == code), {})
        cost = cfg.get("cost")
        sig = calc_signal(code, cost)
        name = cfg.get("name", code)
        results.append({
            "code": code,
            "name": name,
            "score": sig.get("score", 0),
            "signal": sig.get("signal", "--"),
            "price": sig.get("key_levels", {}).get("support", 0),
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:3]


# ========== 任务执行 ==========

def run_task(task: dict, force: bool = False):
    """执行单个定时任务"""
    from push_service import push
    from report_service import generate_brief, generate_daily

    name = task.get("name", task.get("time", ""))
    task_type = task.get("type", "brief")
    stock_cfg = _read_stock_config()
    codes = [s.get("code") for s in stock_cfg.get("stocks", [])]

    if not force and not is_trading_time():
        _log(f"{name} → 非交易时间，跳过")
        return

    success = True
    try:
        if task_type == "brief":
            brief = generate_brief(codes if codes else None)
            result = push(f"📊 {name}", brief)
            _log(f"{name} → 快讯推送完成")

        elif task_type == "daily":
            for code in codes:
                try:
                    report = generate_daily(code)
                    cfg = next((s for s in stock_cfg.get("stocks", []) if s.get("code") == code), {})
                    stock_name = cfg.get("name", code)
                    r = push(f"📋 {stock_name}({code}) 盘后分析", report)
                    _log(f"{name} → {code} 推送完成")
                except Exception as e:
                    _log(f"{name} → {code} 推送失败: {e}")
                    success = False

        elif task_type == "screen":
            picks = screen_stocks()
            if picks:
                lines = ["## 今日选股推荐\n"]
                for i, s in enumerate(picks, 1):
                    lines.append(f"{i}. **{s['name']}**({s['code']}) — 评分{s['score']}分，信号{s['signal']}")
                content = "\n".join(lines)
                r = push("🔍 选股推荐", content)
                _log(f"{name} → 推荐 {len(picks)} 只，推送完成")
            else:
                _log(f"{name} → 无推荐标的")

    except Exception as e:
        _log(f"{name} → 执行失败: {e}")
        success = False

    return success


def check_alerts(force: bool = False):
    """异动监控：大盘涨跌超2%或个股涨跌超阈值时推送提醒"""
    from data_service import get_realtime, get_index
    from push_service import push

    if not force and not is_trading_time():
        return

    stock_cfg = _read_stock_config()
    codes = [s.get("code") for s in stock_cfg.get("stocks", [])]

    alerts = []

    # 大盘异动
    try:
        idx = get_index()
        for key, label in [("000001", "上证"), ("399001", "深证"), ("399006", "创业板")]:
            data = idx.get(key, {})
            chg = data.get("change_pct", 0)
            if abs(chg) >= 2:
                alerts.append(f"⚠️ {label}指数{'大涨' if chg > 0 else '大跌'}{chg:+.2f}%")
    except Exception as e:
        _log(f"异动监控-大盘: {e}")

    # 个股异动
    try:
        rt = get_realtime(codes)
        for code in codes:
            stock = rt.get(code, {})
            chg = stock.get("change_pct", 0)
            name = stock.get("name", code)
            threshold = 5  # 默认阈值5%
            for s in stock_cfg.get("stocks", []):
                if s.get("code") == code:
                    threshold = s.get("alert_threshold", 5)
                    break
            if abs(chg) >= threshold:
                direction = "拉升" if chg > 0 else "下跌"
                alerts.append(f"🚨 {name} {direction} {chg:+.2f}%（阈值±{threshold}%）")
    except Exception as e:
        _log(f"异动监控-个股: {e}")

    if alerts:
        content = "\n".join(alerts)
        r = push("🚨 异动提醒", content)
        _log(f"异动监控 → {len(alerts)}条异动，推送完成")
    # 无异动不推送，不记日志


# ========== CI 模式任务映射 ==========

CI_TASK_MAP = {
    "auction":    {"name": "集合竞价快讯", "type": "brief"},
    "open":       {"name": "开盘快讯",     "type": "brief"},
    "midday":     {"name": "盘中快讯",     "type": "brief"},
    "lunch":      {"name": "午盘快讯",     "type": "brief"},
    "afternoon":  {"name": "午后快讯",     "type": "brief"},
    "tail":       {"name": "尾盘快讯",     "type": "brief"},
    "close":      {"name": "收盘前快讯",   "type": "brief"},
    "daily":      {"name": "盘后深度分析", "type": "daily"},
    "brief":      {"name": "通用快讯",     "type": "brief"},
    "screen":     {"name": "选股推荐",     "type": "screen"},
    "alert":      {"name": "异动监控",     "type": "alert"},
}


def _detect_ci_task():
    """根据当前UTC时间自动检测应执行的任务"""
    now = datetime.datetime.utcnow()
    h, m = now.hour, now.minute
    # 匹配 cron 触发时间 (UTC → 北京时间)
    if h == 1 and m < 20:       return "auction"     # 1:15 → 9:15 集合竞价
    elif h == 1 and m < 59:     return "open"         # 1:30 → 9:30 开盘
    elif h == 2:                return "midday"       # 2:30 → 10:30 盘中
    elif h == 3:                return "lunch"        # 3:30 → 11:30 午盘
    elif h == 5:                return "afternoon"    # 5:00 → 13:00 午后
    elif h == 6 and m < 30:     return "tail"         # 6:00 → 14:00 尾盘
    elif h == 6 and m >= 30:    return "close"        # 6:50 → 14:50 收盘前
    elif h == 7:                return "daily"        # 7:15 → 15:15 盘后
    else:                       return "brief"        # 兜底


def run_ci(task_name: str = None):
    """CI 环境单任务执行，不传task则自动检测"""
    if task_name is None:
        task_name = _detect_ci_task()
        _log(f"CI自动检测任务: {task_name}")
    task_info = CI_TASK_MAP.get(task_name)
    if not task_info:
        print(f"未知任务: {task_name}")
        print(f"可用: {', '.join(CI_TASK_MAP.keys())}")
        return

    t = task_info["type"]
    if t == "alert":
        check_alerts(force=True)
    else:
        run_task(task_info, force=True)


# ========== 主入口 ==========

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="定时任务调度器")
    parser.add_argument("--test-task", type=str, choices=["brief", "daily", "screen"],
                        help="测试单个任务类型")
    parser.add_argument("--test-alert", action="store_true",
                        help="测试异动监控")
    parser.add_argument("--run", action="store_true",
                        help="启动完整调度器")
    parser.add_argument("--ci", action="store_true",
                        help="GitHub Actions 模式（单任务执行后退出）")
    parser.add_argument("--task", type=str,
                        help="CI 模式任务名: auction/open/midday/lunch/afternoon/tail/close/daily/brief/screen/alert")
    args = parser.parse_args()

    if args.ci:
        run_ci(args.task)
        sys.exit(0)

    config = _read_schedule_config()
    tasks = config.get("tasks", [])

    if args.test_task:
        task = next((t for t in tasks if t.get("type") == args.test_task), None)
        if task is None:
            task = {"name": f"测试-{args.test_task}", "type": args.test_task, "time": "00:00"}
        print(f"=== 测试任务: {task['name']} (type={task['type']}) ===\n")
        run_task(task, force=True)
        print("\n测试完成")

    elif args.test_alert:
        print("=== 测试异动监控 ===\n")
        check_alerts(force=True)
        print("\n测试完成")

    elif args.run:
        sched = BlockingScheduler(timezone="Asia/Shanghai")

        for task in tasks:
            hour, minute = map(int, task["time"].split(":"))
            sched.add_job(
                run_task,
                "cron",
                day_of_week="mon-fri",
                hour=hour,
                minute=minute,
                args=[task],
                id=task.get("name", task["time"]),
                replace_existing=True,
            )
            _log(f"注册任务: {task['time']} {task['name']}")

        sched.add_job(
            check_alerts,
            "cron",
            day_of_week="mon-fri",
            hour="9-15",
            minute="*/5",
            id="check_alerts",
            replace_existing=True,
        )
        _log("注册异动监控: 交易日 9:00-15:00 每5分钟")

        _log("调度器启动，等待交易时间...")
        try:
            sched.start()
        except (KeyboardInterrupt, SystemExit):
            _log("调度器已停止")

    else:
        print("用法:")
        print("  python scheduler_service.py --test-task brief    # 测试快讯")
        print("  python scheduler_service.py --test-task daily    # 测试盘后分析")
        print("  python scheduler_service.py --test-task screen   # 测试选股")
        print("  python scheduler_service.py --test-alert         # 测试异动")
        print("  python scheduler_service.py --run                # 启动调度器")
        print("  python scheduler_service.py --ci --task auction  # CI单任务")
