# -*- coding: utf-8 -*-
"""
消息推送服务 - Server酱(微信) / 飞书Webhook
"""
import os
import sys
import json
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _read_push_config():
    """读取 config/push.yaml，返回 {wechat: bool, feishu: bool}"""
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "push.yaml")
    if not os.path.exists(config_path):
        return {"wechat": True, "feishu": True}
    try:
        import yaml
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
    except Exception:
        return {"wechat": True, "feishu": True}
    return {
        "wechat": cfg.get("wechat", True),
        "feishu": cfg.get("feishu", True),
    }


def send_wechat(title: str, content: str) -> dict:
    """通过Server酱推送到微信"""
    key = os.environ.get("SERVERCHAN_KEY", "")
    if not key:
        return {"success": False, "error": "未配置 SERVERCHAN_KEY 环境变量"}

    url = f"https://sctapi.ftqq.com/{key}.send"
    payload = {"title": title, "desp": content}

    for attempt in range(2):
        try:
            r = requests.post(url, data=payload, timeout=10)
            data = r.json()
            if data.get("code") == 0:
                return {"success": True, "error": ""}
            return {"success": False, "error": data.get("message", "未知错误")}
        except Exception as e:
            if attempt == 0:
                time.sleep(3)
            else:
                return {"success": False, "error": str(e)}
    return {"success": False, "error": "unknown"}


def send_feishu(title: str, content: str) -> dict:
    """通过飞书Webhook推送富文本消息"""
    webhook = os.environ.get("FEISHU_WEBHOOK", "")
    if not webhook:
        return {"success": False, "error": "未配置 FEISHU_WEBHOOK 环境变量"}

    # 将简单Markdown转成飞书富文本段落
    paragraphs = []
    for line in content.split("\n"):
        line = line.strip()
        if not line:
            continue
        paragraphs.append([{"tag": "text", "text": line}])

    body = {
        "msg_type": "post",
        "content": {
            "post": {
                "zh_cn": {
                    "title": title,
                    "content": paragraphs,
                }
            }
        },
    }

    try:
        r = requests.post(webhook, json=body, timeout=10)
        data = r.json()
        if data.get("code") == 0:
            return {"success": True, "error": ""}
        return {"success": False, "error": data.get("msg", "未知错误")}
    except Exception as e:
        return {"success": False, "error": str(e)}


def push(title: str, content: str) -> dict:
    """统一推送入口，推送到所有已启用的渠道"""
    cfg = _read_push_config()
    results = {}

    wechat_key = os.environ.get("SERVERCHAN_KEY", "")
    feishu_key = os.environ.get("FEISHU_WEBHOOK", "")

    if cfg.get("wechat") and wechat_key:
        results["wechat"] = send_wechat(title, content)
    elif cfg.get("wechat"):
        results["wechat"] = {"success": False, "error": "未配置 SERVERCHAN_KEY"}

    if cfg.get("feishu") and feishu_key:
        results["feishu"] = send_feishu(title, content)
    elif cfg.get("feishu"):
        results["feishu"] = {"success": False, "error": "未配置 FEISHU_WEBHOOK"}

    if not results:
        print("未配置推送渠道，跳过")
        return {}

    return results


if __name__ == "__main__":
    print("=== 推送测试 ===\n")

    key = os.environ.get("SERVERCHAN_KEY", "")
    feishu = os.environ.get("FEISHU_WEBHOOK", "")

    if not key and not feishu:
        print("未配置 SERVERCHAN_KEY / FEISHU_WEBHOOK 环境变量")
        print()
        print("设置方法：")
        print('  PowerShell: $env:SERVERCHAN_KEY="你的key"')
        print('  CMD:        set SERVERCHAN_KEY=你的key')
        print()
        print("模拟推送内容：")
        print("---")
        print("📊 测试推送")
        print("## 持仓动态")
        print("| 股票 | 涨跌 |")
        print("|------|------|")
        print("| 节能风电 | -3.64% |")
        print("---")
    else:
        result = push(
            "📊 测试推送",
            "## 持仓动态\n| 股票 | 涨跌 |\n|------|------|\n| 节能风电 | -3.64% |",
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
