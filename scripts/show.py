"""
Daily Plan Status - 显示当前日程状态

用法：
  python show.py           # 完整日程表（Claude Code 内使用）
  python show.py --brief   # 简短状态（状态栏用）
"""
import json
import sys
import os
from datetime import datetime, date
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

SCRIPT_DIR = Path(__file__).resolve().parent
SCHEDULE_FILE = SCRIPT_DIR.parent / "schedule.json"

CATEGORY_EMOJI = {
    "health": "H", "work": "W", "routine": "R", "class": "C",
}

from schedule_utils import (
    DAY_NAMES, load_schedule as _load_schedule,
    get_current_week, get_today_blocks, _in_weeks,
)


def load_schedule():
    return _load_schedule(SCHEDULE_FILE)


def get_today_courses(schedule):
    """获取今天有效的课程（根据周次）。"""
    week = get_current_week(schedule)
    if not week:
        return []
    today_dow = datetime.now().weekday() + 1  # 1=Mon
    courses = schedule.get("courses", [])
    result = []
    for c in courses:
        if c["day"] != today_dow:
            continue
        for wt in c.get("weeks_teacher", []):
            weeks_str = wt["weeks"]
            if _in_weeks(week, weeks_str):
                result.append({
                    "name": c["name"],
                    "time": c["time"],
                    "duration": c["duration"],
                    "teacher": wt.get("teacher", ""),
                    "location": wt.get("location", ""),
                })
                break
    return result


def get_status(blocks):
    """返回 (当前任务, 下一个任务, 距下一个分钟数, 当前块索引)。"""
    now = datetime.now()
    now_minutes = now.hour * 60 + now.minute
    current = None
    next_block = None
    current_idx = -1

    for i, block in enumerate(blocks):
        h, m = map(int, block["time"].split(":"))
        start = h * 60 + m
        duration = block.get("duration", 0)
        end = start + duration if duration > 0 else start + 1440

        if start <= now_minutes < end:
            current = block
            current_idx = i
            if i + 1 < len(blocks):
                next_block = blocks[i + 1]
            break
        elif start > now_minutes:
            next_block = block
            break

    minutes_to_next = None
    if next_block:
        nh, nm = map(int, next_block["time"].split(":"))
        minutes_to_next = (nh * 60 + nm) - now_minutes

    return current, next_block, minutes_to_next, current_idx


def brief_output(schedule):
    blocks = get_today_blocks(schedule)
    current, next_block, minutes_to_next, _ = get_status(blocks)

    parts = []
    if current:
        cat = CATEGORY_EMOJI.get(current["category"], "?")
        parts.append(f"[{cat}]{current['task']}")
    if next_block and minutes_to_next is not None:
        parts.append(f">{next_block['time']} {next_block['task']}({minutes_to_next}m)")

    print(" | ".join(parts) if parts else "No schedule", end="")


def full_output(schedule):
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M")
    day_cn = ["周一","周二","周三","周四","周五","周六","周日"][now.weekday()]
    week = get_current_week(schedule)
    blocks = get_today_blocks(schedule)
    current, next_block, minutes_to_next, current_idx = get_status(blocks)
    courses = get_today_courses(schedule)

    print(f"=== Daily Plan ({now_str} {day_cn}) ===")
    if week:
        print(f"    第 {week} 周")
    print()

    if current:
        print(f"  NOW: {current['time']} - {current['task']} [{current['category']}]")
    if next_block and minutes_to_next is not None:
        print(f" NEXT: {next_block['time']} - {next_block['task']} (in {minutes_to_next} min)")
    print()

    # Today's courses
    if courses:
        print("--- 今日课程 ---")
        for c in courses:
            print(f"  {c['time']} {c['name']} ({c['teacher']}) @ {c['location']}")
        print()

    # Timeline
    print("--- Timeline ---")
    now_minutes = now.hour * 60 + now.minute
    for i, block in enumerate(blocks):
        h, m = map(int, block["time"].split(":"))
        start = h * 60 + m
        duration = block.get("duration", 0)
        end = start + duration

        if i == current_idx:
            marker = ">>>"
        elif end <= now_minutes and duration > 0:
            marker = "  ."
        else:
            marker = "   "

        cat = CATEGORY_EMOJI.get(block["category"], "?")
        dur_str = f"({duration}min)" if duration > 0 else ""
        print(f"{marker} {block['time']}  [{cat}] {block['task']} {dur_str}")

    # Weekly goals
    goals = schedule.get("weekly_goals", [])
    if goals:
        print("\n--- Weekly Goals ---")
        for g in goals:
            print(f"  - {g}")


def main():
    schedule = load_schedule()
    if not schedule:
        print("Schedule not found", end="")
        return

    if "--brief" in sys.argv:
        brief_output(schedule)
    else:
        full_output(schedule)


if __name__ == "__main__":
    main()
