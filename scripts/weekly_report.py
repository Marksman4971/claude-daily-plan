"""
Weekly Report - 聚合 7 天 Garmin + 日记数据生成周报

数据源：
  1. Garmin Connect  — 7天健康数据（睡眠/心率/压力/Battery/步数/呼吸）
  2. 日记 frontmatter — 屏幕时间/活跃率/CC会话/消息数

输出：结构化文本报告，供 Claude 生成 Obsidian 周记用。

直接运行：
  python weekly_report.py              # 本周（周一到今天）
  python weekly_report.py 2026-W12     # 指定周
  python weekly_report.py --json       # JSON 格式输出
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

import re
from datetime import date, datetime, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import garmin_client

DIARY_BASE = os.path.expanduser(_CFG.get("diary_dir", "~/Documents/diary/daily"))
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _week_dates(week_str=None):
    """Get Monday-Sunday dates for a given ISO week or current week."""
    if week_str:
        # Parse "2026-W12" format using Python's ISO calendar
        year, week = week_str.split("-W")
        monday = date.fromisocalendar(int(year), int(week), 1)
    else:
        today = date.today()
        monday = today - timedelta(days=today.weekday())

    return [monday + timedelta(days=i) for i in range(7)]


def _parse_diary_frontmatter(target_date):
    """Extract frontmatter fields from a diary file."""
    month_dir = target_date.strftime("%Y-%m")
    path = os.path.join(DIARY_BASE, month_dir, f"{target_date.isoformat()}.md")

    if not os.path.exists(path):
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()

        # Extract YAML frontmatter
        match = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
        if not match:
            return None

        fm_text = match.group(1)

        # Try pyyaml first, fall back to manual parsing
        try:
            import yaml
            fm = yaml.safe_load(fm_text)
            return fm if isinstance(fm, dict) else None
        except Exception:
            pass

        fm = {}
        for line in fm_text.split("\n"):
            if ":" in line and not line.strip().startswith("-"):
                key, val = line.split(":", 1)
                key = key.strip()
                val = val.strip()
                # Try to parse as number
                try:
                    fm[key] = int(val)
                except ValueError:
                    try:
                        fm[key] = float(val)
                    except ValueError:
                        fm[key] = val
        return fm
    except Exception:
        return None


def collect_weekly_data(week_str=None):
    """Collect 7 days of Garmin + diary data."""
    dates = _week_dates(week_str)
    today = date.today()

    # ISO week number
    iso_year, iso_week, _ = dates[0].isocalendar()
    week_label = f"{iso_year}-W{iso_week:02d}"

    report = {
        "week": week_label,
        "monday": dates[0].isoformat(),
        "sunday": dates[6].isoformat(),
        "days": [],
    }

    import time

    for i, d in enumerate(dates):
        if d > today:
            break

        day = {
            "date": d.isoformat(),
            "weekday": WEEKDAY_CN[d.weekday()],
        }

        # Garmin data
        try:
            day["garmin"] = garmin_client.get_health_data(d)
        except Exception:
            day["garmin"] = None

        # Rate limit protection: sleep between days
        if i > 0:
            time.sleep(2)

        # Diary frontmatter
        day["diary"] = _parse_diary_frontmatter(d)

        report["days"].append(day)

    # Compute aggregates
    _compute_aggregates(report)

    return report


def _safe_avg(values):
    """Average of non-None values."""
    valid = [v for v in values if v is not None]
    return round(sum(valid) / len(valid), 1) if valid else None


def _compute_aggregates(report):
    """Compute weekly averages and totals."""
    days = report["days"]
    agg = {}

    # Garmin aggregates
    def garmin_vals(path):
        """Extract values from garmin data by dot-separated path."""
        result = []
        for d in days:
            g = d.get("garmin")
            if not g:
                result.append(None)
                continue
            val = g
            for key in path.split("."):
                if isinstance(val, dict):
                    val = val.get(key)
                else:
                    val = None
                    break
            result.append(val)
        return result

    agg["sleep_min"] = {
        "values": garmin_vals("sleep.duration_min"),
        "avg": _safe_avg(garmin_vals("sleep.duration_min")),
    }
    agg["deep_min"] = {
        "values": garmin_vals("sleep.deep_min"),
        "avg": _safe_avg(garmin_vals("sleep.deep_min")),
    }
    agg["rem_min"] = {
        "values": garmin_vals("sleep.rem_min"),
        "avg": _safe_avg(garmin_vals("sleep.rem_min")),
    }
    agg["resting_hr"] = {
        "values": garmin_vals("heart_rate.resting"),
        "avg": _safe_avg(garmin_vals("heart_rate.resting")),
    }
    agg["stress_avg"] = {
        "values": garmin_vals("stress.avg"),
        "avg": _safe_avg(garmin_vals("stress.avg")),
    }
    agg["battery_max"] = {
        "values": garmin_vals("body_battery.max"),
        "avg": _safe_avg(garmin_vals("body_battery.max")),
    }
    agg["steps"] = {
        "values": garmin_vals("steps.total"),
        "avg": _safe_avg(garmin_vals("steps.total")),
        "total": sum(v for v in garmin_vals("steps.total") if v),
    }
    agg["sedentary_min"] = {
        "values": garmin_vals("steps.sedentary_min"),
        "avg": _safe_avg(garmin_vals("steps.sedentary_min")),
    }
    agg["resp_waking"] = {
        "values": garmin_vals("respiration.avg_waking"),
        "avg": _safe_avg(garmin_vals("respiration.avg_waking")),
    }

    # Diary aggregates
    def diary_vals(key):
        return [d.get("diary", {}).get(key) if d.get("diary") else None for d in days]

    agg["screen_min"] = {
        "values": diary_vals("screen_min"),
        "avg": _safe_avg(diary_vals("screen_min")),
    }
    agg["cc_sessions"] = {
        "values": diary_vals("cc_sessions"),
        "total": sum(v for v in diary_vals("cc_sessions") if v),
    }
    agg["cc_messages"] = {
        "values": diary_vals("cc_messages"),
        "total": sum(v for v in diary_vals("cc_messages") if v),
    }

    report["aggregates"] = agg


def _fmt_min(m):
    """Format minutes to XhXXm."""
    if m is None:
        return "---"
    m = int(m)
    return f"{m // 60}h{m % 60:02d}m"


def render_text(report):
    """Render weekly report as text."""
    lines = []
    agg = report.get("aggregates", {})
    days = report["days"]

    lines.append(f"=== Weekly Report: {report['week']} ({report['monday']} ~ {report['sunday']}) ===")
    lines.append(f"    Days with data: {len(days)}")
    lines.append("")

    # ── Health Dashboard ──
    lines.append("  HEALTH DASHBOARD")
    lines.append("  " + "=" * 70)

    # Header
    day_labels = [d["weekday"] for d in days]
    header = f"  {'':12s}" + "".join(f"{l:>8s}" for l in day_labels) + f"  {'avg':>8s}"
    lines.append(header)
    lines.append("  " + "-" * 70)

    def row(label, key, fmt_func=str):
        vals = agg.get(key, {}).get("values", [])
        avg = agg.get(key, {}).get("avg")
        cells = "".join(f"{fmt_func(v) if v is not None else '---':>8s}" for v in vals)
        avg_str = fmt_func(avg) if avg is not None else "---"
        lines.append(f"  {label:<12s}{cells}  {avg_str:>8s}")

    row("Sleep", "sleep_min", _fmt_min)
    row("Deep", "deep_min", lambda v: f"{int(v)}m")
    row("REM", "rem_min", lambda v: f"{int(v)}m")
    row("HR(rest)", "resting_hr", lambda v: str(int(v)))
    row("Stress", "stress_avg", lambda v: str(int(v)))
    row("Battery", "battery_max", lambda v: str(int(v)))
    row("Steps", "steps", lambda v: f"{int(v):,}")
    row("Sedentary", "sedentary_min", _fmt_min)
    row("Resp", "resp_waking", lambda v: f"{v:.0f}")
    lines.append("")

    # ── Totals ──
    lines.append("  WEEKLY TOTALS")
    lines.append("  " + "-" * 40)
    steps_total = agg.get("steps", {}).get("total", 0)
    cc_sess = agg.get("cc_sessions", {}).get("total", 0)
    cc_msgs = agg.get("cc_messages", {}).get("total", 0)
    lines.append(f"  Steps total     {steps_total:>10,}")
    lines.append(f"  CC sessions     {cc_sess:>10}")
    lines.append(f"  CC messages     {cc_msgs:>10}")
    lines.append("")

    # ── Work Summary ──
    lines.append("  WORK SUMMARY")
    lines.append("  " + "-" * 40)
    row("Screen", "screen_min", _fmt_min)
    lines.append("")

    return "\n".join(lines)


# === CLI ===
if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    week_str = None
    as_json = False

    for arg in sys.argv[1:]:
        if arg == "--json":
            as_json = True
        elif "-W" in arg:
            week_str = arg

    print(f"Collecting weekly data{f' for {week_str}' if week_str else ''}...")
    report = collect_weekly_data(week_str)

    if as_json:
        def _clean(obj):
            if isinstance(obj, dict):
                return {k: _clean(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_clean(v) for v in obj]
            if isinstance(obj, (int, float, str, bool, type(None))):
                return obj
            return str(obj)
        print(json.dumps(_clean(report), ensure_ascii=True, indent=2))
    else:
        print(render_text(report))
