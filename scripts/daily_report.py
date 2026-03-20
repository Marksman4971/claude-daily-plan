"""
Daily Report - 整合 4 个数据源生成每日数据报告

数据源：
  1. ActivityWatch  — 活跃率、进程时长、分类时间、窗口追踪、Active/Away
  2. progress.json  — 健康习惯
  3. Claude Code    — 会话标题、工作内容
  4. Garmin Connect — 心率/睡眠/压力/Body Battery/步数/呼吸/血氧/HRV

输出：结构化文本报告，供 Claude 生成 Obsidian 日记用。

直接运行：
  python daily_report.py              # 今天
  python daily_report.py 2026-03-14   # 指定日期
  python daily_report.py --json       # JSON 格式输出
"""
import sys
import os
import json, os
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONFIG_PATH = os.path.join(_SKILL_DIR, 'config.json')
def _load_config():
    try:
        with open(_CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
_CFG = _load_config()

from datetime import date, datetime

# Import sibling modules
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import aw_client
import cc_client
import garmin_client

# ManicTime no longer needed — AW provides all window/idle/category data

PROGRESS_FILE = os.path.join(SCRIPT_DIR, "..", "progress.json")
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
WEEKDAY_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _fmt_duration(secs):
    """Format seconds to Xh XXm."""
    h, m = int(secs) // 3600, (int(secs) % 3600) // 60
    if h > 0:
        return f"{h}h{m:02d}m"
    return f"{m}m"



def _load_progress(target_date):
    """Load health/habit data from progress.json."""
    try:
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get(target_date.isoformat(), {}).get("logs", [])
    except Exception:
        return []


def collect_data(target_date):
    """Collect all data sources into a unified dict."""
    report = {
        "date": target_date.isoformat(),
        "weekday_cn": WEEKDAY_CN[target_date.weekday()],
        "weekday_en": WEEKDAY_EN[target_date.weekday()],
        "sources": [],
    }

    errors = []

    # 1. ActivityWatch (sole source for screen/window/category data)
    try:
        if aw_client.is_available():
            report["sources"].append("ActivityWatch")
            active, idle = aw_client.get_active_time(target_date)
            report["active_secs"] = active
            report["idle_secs"] = idle
            report["apps_merged"] = aw_client.get_app_usage(target_date)
            report["timeline"] = aw_client.get_merged_timeline(target_date)
            report["usage_periods"] = aw_client.get_usage_periods(target_date)
            report["categories"] = aw_client.get_categorized_time(target_date)
        else:
            report["active_secs"] = 0
            report["idle_secs"] = 0
            report["apps_merged"] = {}
            report["timeline"] = []
            report["usage_periods"] = []
            report["categories"] = {}
    except Exception as e:
        errors.append(f"ActivityWatch: {e}")
        report["active_secs"] = 0
        report["idle_secs"] = 0
        report["apps_merged"] = {}
        report["timeline"] = []
        report["usage_periods"] = []
        report["categories"] = {}

    # 7. Progress/habits
    report["habits"] = _load_progress(target_date)

    # 8. Claude Code sessions (title + msg count only, no user_messages for privacy)
    try:
        report["cc_sessions"] = cc_client.get_sessions(target_date)
        report["cc_summary"] = cc_client.get_summary(target_date)
        report["sources"].append("Claude Code")
    except Exception as e:
        errors.append(f"Claude Code: {e}")
        report["cc_sessions"] = []
        report["cc_summary"] = "Claude Code data unavailable"

    # 9. Garmin health data
    try:
        if garmin_client.is_available():
            report["sources"].append("Garmin")
            report["garmin"] = garmin_client.get_health_data(target_date)
    except Exception as e:
        errors.append(f"Garmin: {e}")
        report["garmin"] = None

    report["errors"] = errors

    # Compute work window from AFK-filtered usage periods (not raw timeline)
    active_periods = [p for p in report.get("usage_periods", []) if p.get("is_active")]
    if active_periods:
        report["first_active_time"] = active_periods[0]["start_time"]
        report["last_active_time"] = active_periods[-1]["end_time"]

    return report


def render_text(report):
    """Render report as aligned, human-readable text for Claude to use."""
    lines = []
    d = report
    sources = ", ".join(d["sources"])
    unavail = [e.split(":")[0] for e in d.get("errors", [])]
    src_note = f" (unavailable: {', '.join(unavail)})" if unavail else ""
    lines.append(f"=== Daily Report: {d['date']} ({d['weekday_cn']}) ===")
    lines.append(f"    Sources: {sources}{src_note}")
    lines.append("")

    # ── Screen Time ──
    total = d["active_secs"] + d["idle_secs"]
    if total > 0:
        rate = d["active_secs"] / total * 100
        lines.append(f"  Screen Time   Active {_fmt_duration(d['active_secs']):>7s}  "
                      f"Idle {_fmt_duration(d['idle_secs']):>7s}  "
                      f"Rate {rate:.0f}%")
    if d.get("first_active_time") and d.get("last_active_time"):
        lines.append(f"  Work Window   {d['first_active_time']} \u2014 {d['last_active_time']}")
    lines.append("")

    # ── App Usage (aligned columns) ──
    lines.append("  App Usage")
    lines.append("  " + "-" * 42)
    app_items = [(app, dur) for app, dur in d["apps_merged"].items() if dur >= 60]
    total_app = sum(dur for _, dur in app_items)
    for app, dur in app_items[:12]:
        pct = dur / total_app * 100 if total_app > 0 else 0
        bar_len = int(pct / 100 * 20)
        bar = "\u2588" * bar_len + "\u2591" * (20 - bar_len)
        lines.append(f"  {app:<14s} {bar} {_fmt_duration(dur):>7s}  ({pct:4.1f}%)")
    lines.append("")

    # ── Categories (AW) ──
    cats = d.get("categories", {})
    if cats:
        lines.append("  Categories (AW)")
        lines.append("  " + "-" * 42)
        for cat, info in cats.items():
            lines.append(f"  {cat:<16s} {_fmt_duration(info['total']):>7s}")
            for sub, dur in sorted(info.get("subs", {}).items(), key=lambda x: -x[1]):
                lines.append(f"    {sub:<14s} {_fmt_duration(dur):>7s}")
        lines.append("")

    # ── Timeline (merged blocks) ──
    if d["timeline"]:
        lines.append("  Timeline")
        lines.append("  " + "-" * 42)
        for b in d["timeline"]:
            ctx_str = b["contexts"][0][:35] if b["contexts"] else ""
            lines.append(f"  {b['start_time']}-{b['end_time']}  "
                          f"{b['app']:<16s} {_fmt_duration(b['duration']):>6s}  {ctx_str}")
        lines.append("")

    # ── Habits ──
    if d["habits"]:
        lines.append("  Habits")
        lines.append("  " + "-" * 42)
        for h in d["habits"]:
            icon = {"done": "\u2713", "skipped": "\u2717", "late": "~",
                    "partial": "~", "pending": "?", "unknown": "?"}.get(
                h.get("status", "?"), "?")
            note = f"  {h.get('note', '')}" if h.get("note") else ""
            lines.append(f"  {icon} {h.get('task', '?'):<20s}{note}")
    else:
        lines.append("  Habits: not recorded today")
    lines.append("")

    # ── Claude Code (title + msg count only, no user content for privacy) ──
    sessions = d.get("cc_sessions", [])
    if sessions:
        total_msgs = sum(s["msg_count"] for s in sessions)
        active_sessions = [s for s in sessions if s["size_kb"] >= 5]
        lines.append(f"  Claude Code  {len(active_sessions)} sessions / {total_msgs} messages")
        lines.append("  " + "-" * 42)
        for s in active_sessions:
            lines.append(f"  {s['title']:<24s} {s['msg_count']:>4d} msg  {s['size_kb']:>6d} KB")
    else:
        lines.append("  Claude Code: no sessions today")
    lines.append("")

    # ── Garmin Health ──
    garmin = d.get("garmin")
    if garmin:
        lines.append(garmin_client.render_text(garmin))

    return "\n".join(lines)


# === CLI ===
if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    target = date.today()
    as_json = False

    for arg in sys.argv[1:]:
        if arg == "--json":
            as_json = True
        else:
            try:
                target = date.fromisoformat(arg)
            except ValueError:
                pass

    report = collect_data(target)

    if as_json:
        # JSON output (for programmatic use)
        # Remove non-serializable items
        def _clean(obj):
            if isinstance(obj, dict):
                return {k: _clean(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_clean(v) for v in obj]
            if isinstance(obj, (int, float, str, bool, type(None))):
                return obj
            return str(obj)
        print(json.dumps(_clean(report), ensure_ascii=False, indent=2))
    else:
        print(render_text(report))
