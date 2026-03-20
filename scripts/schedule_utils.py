"""
Daily Plan - 公共工具函数

被 show.py、reminder.py、checkin.py 共享：
  - DAY_NAMES
  - load_schedule(path)
  - get_current_week(schedule)
  - get_today_blocks(schedule)
  - _in_weeks(current_week, weeks_str)
"""
import json
from datetime import datetime, date
from pathlib import Path

DAY_NAMES = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def load_schedule(schedule_file):
    """加载 schedule.json，失败返回 None。"""
    try:
        with open(schedule_file, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def get_current_week(schedule):
    """计算当前是第几周（从 semester_start 算起）。"""
    start = schedule.get("semester_start")
    if not start:
        return None
    delta = date.today() - date.fromisoformat(start)
    return delta.days // 7 + 1


def get_today_blocks(schedule):
    """获取今天的日程块（兼容 v1 list 格式和 v2 dict-by-day 格式）。"""
    blocks = schedule.get("daily_blocks", {})
    if isinstance(blocks, list):
        return blocks  # v1 兼容
    day_name = DAY_NAMES[datetime.now().weekday()]
    return blocks.get(day_name, blocks.get("default", []))


def _in_weeks(current_week, weeks_str):
    """检查当前周是否在 weeks_str 范围内，如 '2-5,8'。"""
    for part in weeks_str.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            if int(a) <= current_week <= int(b):
                return True
        else:
            if current_week == int(part):
                return True
    return False
