"""
Daily Check-in - SessionStart 时运行，检查是否需要回顾昨天

输出格式供 Claude Code 读取，触发对话式回顾。

用法：
  python checkin.py    # SessionStart hook 调用
"""
import sys
import json
from datetime import datetime, date, timedelta
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

SCRIPT_DIR = Path(__file__).resolve().parent
PROGRESS_FILE = SCRIPT_DIR.parent / "progress.json"
SCHEDULE_FILE = SCRIPT_DIR.parent / "schedule.json"

CATEGORY_EMOJI = {"health": "H", "work": "W", "routine": "R", "class": "C"}

# 健康习惯关键词（用于 task 名称模糊匹配）
HEALTH_TASKS = ["锻炼", "饭后散步", "午睡", "散步", "运动"]

from schedule_utils import DAY_NAMES, get_today_blocks


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def is_health_task(task_name):
    return any(kw in task_name for kw in HEALTH_TASKS)


def get_yesterday_unfinished(progress):
    """返回昨天 status 为 unknown 或 pending 的任务列表。"""
    yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    logs = progress.get(yesterday, {}).get("logs", [])
    unfinished = [
        log for log in logs
        if log.get("status") in ("unknown", "pending")
    ]
    return yesterday, unfinished


def get_weekly_health_rate(progress):
    """统计本周健康习惯执行率，返回 (done, total, rate_str)。"""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    done = 0
    total = 0
    for i in range(7):
        d = monday + timedelta(days=i)
        if d > today:
            break
        d_str = d.strftime("%Y-%m-%d")
        logs = progress.get(d_str, {}).get("logs", [])
        for log in logs:
            if is_health_task(log.get("task", "")):
                total += 1
                if log.get("status") == "done":
                    done += 1
    rate = f"{done}/{total} ({done * 100 // total}%)" if total > 0 else "暂无记录"
    return done, total, rate


def get_consecutive_skips(progress):
    """
    检查各健康任务连续跳过天数。
    返回 list of (task_name, consecutive_days)，仅包含连续跳过 >= 3 天的。
    """
    today = date.today()
    # 往前查最多 14 天
    look_back = 14

    # 收集所有出现过的健康任务名
    task_names = set()
    for i in range(look_back):
        d = (today - timedelta(days=i + 1)).strftime("%Y-%m-%d")
        for log in progress.get(d, {}).get("logs", []):
            if is_health_task(log.get("task", "")):
                task_names.add(log.get("task"))

    alerts = []
    for task in task_names:
        streak = 0
        for i in range(1, look_back + 1):
            d = (today - timedelta(days=i)).strftime("%Y-%m-%d")
            logs = progress.get(d, {}).get("logs", [])
            day_statuses = [
                log.get("status") for log in logs
                if log.get("task") == task
            ]
            if not day_statuses:
                # 当天无该任务记录（如周末无此任务），跳过继续向前查
                continue
            if "skipped" in day_statuses:
                streak += 1
            else:
                break
        if streak >= 3:
            alerts.append((task, streak))

    return alerts


def main():
    now = datetime.now()
    progress = load_json(PROGRESS_FILE)
    schedule = load_json(SCHEDULE_FILE)

    lines = []

    # ── 1. 当前 / 下一个任务（保留原有功能）──────────────────────────────
    blocks = get_today_blocks(schedule)
    now_minutes = now.hour * 60 + now.minute
    current = None
    next_block = None
    for i, block in enumerate(blocks):
        h, m = map(int, block["time"].split(":"))
        start = h * 60 + m
        duration = block.get("duration", 0)
        end = start + duration if duration > 0 else start + 1440
        if start <= now_minutes < end:
            current = block
            if i + 1 < len(blocks):
                next_block = blocks[i + 1]
            break
        elif start > now_minutes:
            next_block = block
            break

    status_parts = []
    if current:
        cat = CATEGORY_EMOJI.get(current["category"], "?")
        status_parts.append(f"[{cat}]{current['task']}")
    if next_block:
        nh, nm = map(int, next_block["time"].split(":"))
        mins = (nh * 60 + nm) - now_minutes
        status_parts.append(f">{next_block['time']} {next_block['task']}({mins}m)")

    lines.append(" | ".join(status_parts) if status_parts else "No schedule")

    # ── 2. 昨天未标记任务检查 ─────────────────────────────────────────────
    yesterday, unfinished = get_yesterday_unfinished(progress)
    if unfinished:
        lines.append(f"\n[昨日未确认] {yesterday} 有 {len(unfinished)} 项任务状态未记录：")
        for log in unfinished:
            lines.append(f"  ? {log.get('time', ''):10s} {log.get('task', '')}")

    # ── 3. 本周健康习惯执行率 ─────────────────────────────────────────────
    done, total, rate_str = get_weekly_health_rate(progress)
    if total > 0:
        lines.append(f"\n[本周健康] {rate_str}")

    # ── 4. 连续跳过提醒 ───────────────────────────────────────────────────
    skip_alerts = get_consecutive_skips(progress)
    if skip_alerts:
        lines.append("\n[习惯提醒]")
        for task, days in skip_alerts:
            lines.append(f"  「{task}」已连续 {days} 天跳过，要不要今天安排一下？")

    print("\n".join(lines), end="")


if __name__ == "__main__":
    main()
