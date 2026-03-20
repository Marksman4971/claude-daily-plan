"""
render_diary_html.py - 渲染 HTML 可视化日记

将 daily_report 数据 + LLM 生成内容 → 填充 diary_template.html → 输出 HTML

使用：
  python render_diary_html.py <YYYY-MM-DD> <context.json> [--output <path>]

context.json 包含 LLM 生成的内容（标题、目标、反思、晚安语等），
自动数据（屏幕时间、Garmin 健康、Timeline 等）由脚本自动采集。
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
from datetime import date, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import daily_report
import garmin_client
import aw_client

TEMPLATE_PATH = os.path.join(SCRIPT_DIR, "..", "templates", "diary_template.html")
DIARY_BASE = os.path.expanduser(_CFG.get("diary_dir", "~/Documents/diary/daily"))


# ═══════════════════════════════════════════════════════
# Color & Icon Mappings
# ═══════════════════════════════════════════════════════

APP_COLORS = {
    "Chrome":       {"color": "#6c8cff", "color2": "#818cf8", "bg": "rgba(108,140,255,.12)"},
    "VS Code":      {"color": "#22d3ee", "color2": "#06b6d4", "bg": "rgba(34,211,238,.12)"},
    "Edge":         {"color": "#34d399", "color2": "#10b981", "bg": "rgba(52,211,153,.12)"},
    "微信":         {"color": "#fbbf24", "color2": "#f59e0b", "bg": "rgba(251,191,36,.12)"},
    "Typora":       {"color": "#fb7185", "color2": "#f43f5e", "bg": "rgba(251,113,133,.12)"},
    "Obsidian":     {"color": "#a78bfa", "color2": "#8b5cf6", "bg": "rgba(167,139,250,.12)"},
    "Adobe Acrobat": {"color": "#f87171", "color2": "#ef4444", "bg": "rgba(248,113,113,.12)"},
    "Word":         {"color": "#60a5fa", "color2": "#3b82f6", "bg": "rgba(96,165,250,.12)"},
    "Excel":        {"color": "#34d399", "color2": "#059669", "bg": "rgba(52,211,153,.12)"},
    "PowerPoint":   {"color": "#fb923c", "color2": "#ea580c", "bg": "rgba(251,146,60,.12)"},
    "文件管理器":   {"color": "#fbbf24", "color2": "#d97706", "bg": "rgba(251,191,36,.12)"},
    "Zotero":       {"color": "#f87171", "color2": "#dc2626", "bg": "rgba(248,113,113,.12)"},
    "Gemini":       {"color": "#34d399", "color2": "#10b981", "bg": "rgba(52,211,153,.12)"},
    "Terminal":     {"color": "#6b7280", "color2": "#4b5563", "bg": "rgba(107,114,128,.12)"},
    "R":            {"color": "#60a5fa", "color2": "#2563eb", "bg": "rgba(96,165,250,.12)"},
    "Cursor":       {"color": "#a78bfa", "color2": "#7c3aed", "bg": "rgba(167,139,250,.12)"},
    "Notion":       {"color": "#e8ecf4", "color2": "#c8cdd8", "bg": "rgba(232,236,244,.12)"},
    "Slack":        {"color": "#fb923c", "color2": "#ea580c", "bg": "rgba(251,146,60,.12)"},
}
_DEFAULT_APP_COLOR = {"color": "#60a5fa", "color2": "#3b82f6", "bg": "rgba(96,165,250,.12)"}

TAG_PALETTE = {
    "amber":  {"bg": "var(--amber-dim)", "fg": "var(--amber)"},
    "accent": {"bg": "var(--accent-dim)", "fg": "var(--accent)"},
    "purple": {"bg": "var(--purple-dim)", "fg": "var(--purple)"},
    "green":  {"bg": "var(--green-dim)", "fg": "var(--green)"},
    "cyan":   {"bg": "var(--cyan-dim)", "fg": "var(--cyan)"},
    "red":    {"bg": "var(--red-dim)", "fg": "var(--red)"},
    "rose":   {"bg": "rgba(251,113,133,0.10)", "fg": "var(--rose)"},
}

ACTIVITY_ICONS = {
    "running":           {"icon": "\U0001f3c3", "bg": "rgba(52,211,153,.15)"},
    "cycling":           {"icon": "\U0001f6b4", "bg": "rgba(34,211,238,.15)"},
    "walking":           {"icon": "\U0001f6b6", "bg": "rgba(251,191,36,.15)"},
    "strength_training": {"icon": "\U0001f4aa", "bg": "rgba(248,113,113,.15)"},
    "yoga":              {"icon": "\U0001f9d8", "bg": "rgba(167,139,250,.15)"},
    "swimming":          {"icon": "\U0001f3ca", "bg": "rgba(96,165,250,.15)"},
    "indoor_cycling":    {"icon": "\U0001f6b2", "bg": "rgba(34,211,238,.15)"},
    "elliptical":        {"icon": "\U0001f3cb\ufe0f", "bg": "rgba(251,146,60,.15)"},
}
_DEFAULT_ACT_ICON = {"icon": "\U0001f3cb\ufe0f", "bg": "rgba(107,114,128,.15)"}

DONUT_PALETTE = [
    '#6c8cff', '#22d3ee', '#34d399', '#fbbf24', '#fb7185',
    '#a78bfa', '#f87171', '#60a5fa', '#fb923c', '#4b5563',
]


# ═══════════════════════════════════════════════════════
# Minimal Mustache Renderer (no HTML escaping)
# ═══════════════════════════════════════════════════════

def _mustache(template, ctx):
    """Render Mustache template. Processes sections outermost-first to handle nesting."""

    def _find_closing(tmpl, start, key):
        """Find matching {{/key}}, handling nested sections of same key."""
        depth = 1
        pos = start
        open_n = '{{#' + key + '}}'
        open_i = '{{^' + key + '}}'
        close = '{{/' + key + '}}'
        while depth > 0 and pos < len(tmpl):
            nc = tmpl.find(close, pos)
            if nc == -1:
                break
            no_n = tmpl.find(open_n, pos)
            no_i = tmpl.find(open_i, pos)
            # earliest opener
            no = -1
            if no_n != -1 and no_i != -1:
                no = min(no_n, no_i)
            elif no_n != -1:
                no = no_n
            elif no_i != -1:
                no = no_i
            if no != -1 and no < nc:
                depth += 1
                pos = no + len(open_n)
            else:
                depth -= 1
                if depth == 0:
                    return tmpl[start:nc], nc + len(close)
                pos = nc + len(close)
        return tmpl[start:], len(tmpl)

    def _process(tmpl, data):
        # Process sections one at a time, outermost first (left to right)
        while True:
            m = re.search(r'\{\{([#^])(\w+)\}\}', tmpl)
            if not m:
                break
            sec_type = m.group(1)  # '#' or '^'
            key = m.group(2)
            body, end_pos = _find_closing(tmpl, m.end(), key)
            val = data.get(key)

            if sec_type == '^':
                # Inverted section: render if val is falsy
                replacement = _process(body, data) if not val else ''
            else:
                # Normal section
                if not val:
                    replacement = ''
                elif isinstance(val, list):
                    parts = []
                    for item in val:
                        if isinstance(item, dict):
                            parts.append(_process(body, {**data, **item}))
                        else:
                            parts.append(_process(body.replace('{{.}}', str(item)), data))
                    replacement = ''.join(parts)
                else:
                    replacement = _process(body, data)

            tmpl = tmpl[:m.start()] + replacement + tmpl[end_pos:]

        # Variable replacement
        tmpl = re.sub(r'\{\{\{(\w+)\}\}\}', lambda m: str(data.get(m.group(1), '')), tmpl)
        tmpl = re.sub(r'\{\{(\w+)\}\}', lambda m: str(data.get(m.group(1), '')), tmpl)
        return tmpl

    return _process(template, ctx)


# ═══════════════════════════════════════════════════════
# Helper Functions
# ═══════════════════════════════════════════════════════

def _fmt_hm(minutes):
    """Format minutes → XhYYm."""
    h, m = int(minutes) // 60, int(minutes) % 60
    return f"{h}h{m:02d}m" if h > 0 else f"{m}m"


def _fmt_secs_hm(secs):
    """Format seconds → XhYYm."""
    return _fmt_hm(int(secs) // 60)


def _fmt_steps(n):
    """Format steps with comma separator."""
    return f"{int(n):,}"


def _app_color(app_name):
    """Get color dict for app (fuzzy match)."""
    if app_name in APP_COLORS:
        return APP_COLORS[app_name]
    for key in APP_COLORS:
        if key.lower() in app_name.lower():
            return APP_COLORS[key]
    return _DEFAULT_APP_COLOR


def _tag_css(color_name):
    """Get tag CSS from palette name."""
    return TAG_PALETTE.get(color_name, TAG_PALETTE["accent"])


def _to_minutes(t):
    """Convert HH:MM string to minutes since midnight."""
    h, m = map(int, t.split(":"))
    return h * 60 + m


def _time_diff_min(t1, t2):
    """Minute difference between HH:MM strings (handles midnight crossing)."""
    try:
        diff = _to_minutes(t2) - _to_minutes(t1)
        if diff < -720:  # likely midnight crossing
            diff += 1440
        return diff
    except Exception:
        return 0


# ═══════════════════════════════════════════════════════
# 5-Day Garmin Trend Data
# ═══════════════════════════════════════════════════════

def _fetch_trends(target_date):
    """Fetch 5-day Garmin health trends (target + 4 previous days)."""
    dates = [target_date - timedelta(days=i) for i in range(4, -1, -1)]
    trends = {
        "dates": [], "sleep_deep": [], "sleep_rem": [], "sleep_light": [], "sleep_awake": [],
        "hr_resting": [], "stress_avg": [], "battery_max": [],
    }

    for d in dates:
        trends["dates"].append(d.strftime("%m/%d"))
        try:
            g = garmin_client.get_health_data(d)
            if g:
                sl = g.get("sleep") or {}
                trends["sleep_deep"].append(sl.get("deep_min", 0))
                trends["sleep_rem"].append(sl.get("rem_min", 0))
                trends["sleep_light"].append(sl.get("light_min", 0))
                trends["sleep_awake"].append(sl.get("awake_min", 0))
                trends["hr_resting"].append((g.get("heart_rate") or {}).get("resting") or 0)
                trends["stress_avg"].append((g.get("stress") or {}).get("avg") or 0)
                trends["battery_max"].append((g.get("body_battery") or {}).get("max") or 0)
            else:
                for k in ["sleep_deep", "sleep_rem", "sleep_light", "sleep_awake",
                           "hr_resting", "stress_avg", "battery_max"]:
                    trends[k].append(0)
        except Exception:
            for k in ["sleep_deep", "sleep_rem", "sleep_light",
                       "hr_resting", "stress_avg", "battery_max"]:
                trends[k].append(0)

    return trends


# ═══════════════════════════════════════════════════════
# Auto-Generate Health Warnings
# ═══════════════════════════════════════════════════════

def _gen_warnings(garmin_data, trends):
    """Generate health warning strings from data patterns."""
    warnings = []
    if not garmin_data:
        return warnings

    steps_data = garmin_data.get("steps") or {}
    sedentary = steps_data.get("sedentary_min", 0)
    steps = steps_data.get("total", 0)
    sleep = garmin_data.get("sleep") or {}

    if sedentary > 600:
        warnings.append(f"久坐 {sedentary} min")
    if 0 < steps < 3000:
        warnings.append(f"步数偏低 ({_fmt_steps(steps)})")
    sleep_dur = sleep.get("duration_min")
    if sleep_dur is not None and sleep_dur < 360:
        h, m = sleep_dur // 60, sleep_dur % 60
        warnings.append(f"睡眠不足 ({h}h{m:02d}m)")
    if sleep.get("deep_min", 999) < 15:
        warnings.append(f"深睡不足 ({sleep.get('deep_min', 0)}m)")

    # HR increase from previous day
    hr_vals = [v for v in trends.get("hr_resting", []) if v > 0]
    if len(hr_vals) >= 2 and hr_vals[-1] > hr_vals[-2]:
        warnings.append(f"心率\u2191 {hr_vals[-2]}\u2192{hr_vals[-1]}")

    return warnings


# ═══════════════════════════════════════════════════════
# Build Template Data
# ═══════════════════════════════════════════════════════

def build_data(report, trends, context):
    """Map report + trends + context → complete template variables dict."""
    d = {}
    target_date = date.fromisoformat(report["date"])
    garmin = report.get("garmin") or {}

    WEEKDAYS_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday",
                     "Friday", "Saturday", "Sunday"]

    # ── Header ──
    d["date"] = report["date"]
    d["weekday_en"] = WEEKDAYS_FULL[target_date.weekday()]
    d["week"] = target_date.isocalendar()[1]
    d["title"] = context.get("title", report["date"])
    d["oneliner"] = context.get("oneliner", "")
    d["tags"] = context.get("tags", [])

    # ── Stat Strip ──
    apps_merged = report.get("apps_merged", {})
    total_app_secs = sum(apps_merged.values())
    active_secs = report.get("active_secs", 0)
    idle_secs = report.get("idle_secs", 0)
    # Screen time = active (AFK watcher); active rate = active / (active + idle)
    screen_secs = active_secs if active_secs > 0 else total_app_secs
    total_screen = active_secs + idle_secs
    d["screen_time"] = _fmt_secs_hm(screen_secs) if screen_secs > 0 else "0m"
    d["active_rate"] = round(active_secs / total_screen * 100) if total_screen > 0 else 0

    cc_sessions = [s for s in report.get("cc_sessions", []) if s.get("size_kb", 0) >= 5]
    d["cc_sessions"] = len(cc_sessions)
    d["cc_messages"] = sum(s.get("msg_count", 0) for s in cc_sessions)

    sleep = garmin.get("sleep") or {}
    d["sleep_time"] = _fmt_hm(sleep.get("duration_min", 0)) if sleep.get("duration_min") else "N/A"

    steps_data = garmin.get("steps") or {}
    d["steps"] = _fmt_steps(steps_data.get("total", 0))

    # ── Goals (from context) ──
    task_groups = []
    for tg in context.get("task_groups", []):
        css = _tag_css(tg.get("color", "accent"))
        items = []
        for item in tg.get("items", []):
            done = item.get("done", False)
            items.append({
                "status": "done" if done else "pending",
                "icon": "\u2713" if done else "\u25cb",
                "text": item.get("text", ""),
            })
        task_groups.append({
            "group_label": tg.get("label", ""),
            "group_bg": css["bg"],
            "group_color": css["fg"],
            "items": items,
        })
    d["task_groups"] = task_groups

    outputs = []
    for o in context.get("outputs", []):
        css = _tag_css(o.get("color", "accent"))
        outputs.append({
            "tag": o.get("tag", ""),
            "tag_bg": css["bg"],
            "tag_color": css["fg"],
            "desc": o.get("desc", ""),
        })
    d["outputs"] = outputs

    # ── Health ──
    warnings = _gen_warnings(garmin, trends)
    d["warnings"] = warnings

    d["resting_hr"] = (garmin.get("heart_rate") or {}).get("resting", "N/A")
    d["stress_avg"] = (garmin.get("stress") or {}).get("avg", "N/A")

    bb = garmin.get("body_battery") or {}
    if bb.get("min") is not None and bb.get("max") is not None:
        d["battery_range"] = f"{bb['min']}\u2192{bb['max']}"
    else:
        d["battery_range"] = "N/A"

    d["vo2max"] = garmin.get("vo2max") or "N/A"
    d["distance_km"] = steps_data.get("distance_km", 0)
    d["active_min"] = steps_data.get("active_min", 0)
    d["sedentary_min"] = steps_data.get("sedentary_min", 0)

    hr = garmin.get("heart_rate") or {}
    d["hr_min"] = hr.get("min", "N/A")
    d["hr_max"] = hr.get("max", "N/A")

    resp = garmin.get("respiration") or {}
    d["resp_waking"] = resp.get("avg_waking", "N/A")
    d["resp_sleep"] = resp.get("avg_sleep", "N/A")

    # ── Activity ──
    activities = garmin.get("activities", [])
    d["has_activities"] = len(activities) > 0
    act_list = []
    for a in activities:
        atype = a.get("type", "other")
        icons = ACTIVITY_ICONS.get(atype, _DEFAULT_ACT_ICON)
        act_list.append({
            "name": a.get("name", atype),
            "duration_min": a.get("duration_min", 0),
            "distance_km": a.get("distance_km", 0),
            "calories": a.get("calories", 0),
            "avg_hr": a.get("avg_hr"),
            "max_hr": a.get("max_hr"),
            "icon": icons["icon"],
            "icon_bg": icons["bg"],
        })
    d["activities"] = act_list
    d["steps_message"] = ("今日无运动记录 \u00b7 轻度活动"
                          if steps_data.get("total", 0) > 1000
                          else "今日无运动记录")

    # ── Sleep Composition ──
    total_sleep = sleep.get("duration_min", 0) or 1
    d["sleep_deep_min"] = sleep.get("deep_min", 0)
    d["sleep_light_min"] = sleep.get("light_min", 0)
    d["sleep_rem_min"] = sleep.get("rem_min", 0)
    d["sleep_awake_min"] = sleep.get("awake_min", 0)
    d["sleep_deep_pct"] = round(d["sleep_deep_min"] / total_sleep * 100, 1)
    d["sleep_light_pct"] = round(d["sleep_light_min"] / total_sleep * 100, 1)
    d["sleep_rem_pct"] = round(d["sleep_rem_min"] / total_sleep * 100, 1)
    d["sleep_awake_pct"] = round(d["sleep_awake_min"] / total_sleep * 100, 1)
    d["sleep_deep_label"] = f"{d['sleep_deep_min']}m" if d["sleep_deep_pct"] > 5 else ""

    # ── Chart: Sleep Trend (5-day) ──
    d["sleep_trend_labels"] = ",".join(f"'{x}'" for x in trends.get("dates", []))
    d["sleep_trend_deep"] = ",".join(str(x) for x in trends.get("sleep_deep", []))
    d["sleep_trend_rem"] = ",".join(str(x) for x in trends.get("sleep_rem", []))
    d["sleep_trend_light"] = ",".join(str(x) for x in trends.get("sleep_light", []))
    d["sleep_trend_awake"] = ",".join(str(x) for x in trends.get("sleep_awake", []))

    # ── Chart: HR / Stress / Battery Trend ──
    d["hr_trend_labels"] = d["sleep_trend_labels"]
    d["hr_trend_resting"] = ",".join(str(x) for x in trends.get("hr_resting", []))
    d["stress_trend_avg"] = ",".join(str(x) for x in trends.get("stress_avg", []))
    d["battery_trend_max"] = ",".join(str(x) for x in trends.get("battery_max", []))

    hr_vals = [v for v in trends.get("hr_resting", []) if v > 0]
    d["hr_y_min"] = min(hr_vals) - 5 if hr_vals else 45
    d["hr_y_max"] = max(hr_vals) + 7 if hr_vals else 70

    # ── Rest & Fun ──
    d["rest_fun"] = context.get("rest_fun", "无记录")

    # ── Deep Work ──
    d["deep_work_total"] = _fmt_secs_hm(total_app_secs)

    dw_apps = []
    sorted_apps = sorted(apps_merged.items(), key=lambda x: -x[1])
    for app, secs in sorted_apps[:8]:
        if secs < 120:
            break
        pct = secs / total_app_secs * 100 if total_app_secs > 0 else 0
        colors = _app_color(app)
        dw_apps.append({
            "label": app,
            "pct": round(pct, 1),
            "pct_label": f"{round(pct)}%" if pct >= 4 else "",
            "time": _fmt_secs_hm(secs),
            "color": colors["color"],
            "color2": colors["color2"],
        })
    d["deep_work_apps"] = dw_apps

    # Deep Work donut chart data
    dw_labels = [a["label"] for a in dw_apps]
    dw_values = [int(apps_merged.get(a["label"], 0) / 60) for a in dw_apps]
    dw_colors = [_app_color(a["label"])["color"] for a in dw_apps]
    d["dw_donut_labels"] = ",".join(f"'{x}'" for x in dw_labels)
    d["dw_donut_values"] = ",".join(str(x) for x in dw_values)
    d["dw_donut_colors"] = ",".join(f"'{x}'" for x in dw_colors)

    # ── Timeline (use AW/MT blocks directly) ──
    merged_tl = report.get("timeline", [])

    # Build Active/Away lookup from AW AFK watcher
    usage_periods = report.get("usage_periods", [])
    away_periods = [p for p in usage_periods if not p.get("is_active")]

    def _is_away(t1, t2):
        """Check if gap is mostly Away (>50% overlap with Away periods)."""
        gap_min = _time_diff_min(t1, t2)
        if gap_min <= 0:
            return False
        away_min = 0
        t1_m = _to_minutes(t1)
        t2_m = _to_minutes(t2)
        for p in away_periods:
            p_start = _to_minutes(p["start_time"])
            p_end = _to_minutes(p["end_time"])
            overlap_start = max(t1_m, p_start)
            overlap_end = min(t2_m, p_end)
            if overlap_end > overlap_start:
                away_min += overlap_end - overlap_start
        return away_min > gap_min * 0.5

    timeline_blocks = []
    max_dur = max((b.get("duration", 1) for b in merged_tl), default=1)
    prev_end = None

    for b in merged_tl:
        # Insert gap block: Away → "离开电脑", Active → "电脑活跃（未追踪窗口）"
        if prev_end and b.get("start_time"):
            gap = _time_diff_min(prev_end, b["start_time"])
            if gap > 15:
                if _is_away(prev_end, b["start_time"]):
                    timeline_blocks.append({
                        "time": "",
                        "is_idle": True,
                        "desc": f"\u79bb\u5f00\u7535\u8111 ~{_fmt_hm(gap)}",
                    })
                else:
                    # Active but no window tracked - show as active gap
                    colors = _DEFAULT_APP_COLOR
                    timeline_blocks.append({
                        "time": prev_end,
                        "is_idle": False,
                        "color": colors["color"],
                        "color_bg": colors["bg"],
                        "title": f"\u7535\u8111\u6d3b\u8dc3 ({_fmt_hm(gap)})",
                        "sub": f"{prev_end}\u2013{b['start_time']} \u00b7 \u672a\u8ffd\u8e2a\u7a97\u53e3",
                        "width": max(15, round(gap * 60 / max_dur * 100)) if max_dur > 0 else 30,
                    })

        dur = b.get("duration", 0)
        app = b.get("app", "")
        colors = _app_color(app)
        ctx_list = b.get("contexts", [""])
        ctx_str = ctx_list[0][:40] if ctx_list else ""
        title = ctx_str if ctx_str else app
        width = max(15, round(dur / max_dur * 100))

        timeline_blocks.append({
            "time": b.get("start_time", ""),
            "is_idle": False,
            "color": colors["color"],
            "color_bg": colors["bg"],
            "title": title,
            "sub": f"{b.get('start_time', '')}\u2013{b.get('end_time', '')} \u00b7 {app} \u00b7 {_fmt_secs_hm(dur)}",
            "width": width,
        })
        prev_end = b.get("end_time")

    d["timeline_blocks"] = timeline_blocks

    # ── Claude Code: merge small sessions (<10 msg) into "Other" ──
    major_sessions = [s for s in cc_sessions if s.get("msg_count", 0) >= 10]
    minor_sessions = [s for s in cc_sessions if s.get("msg_count", 0) < 10]
    if minor_sessions:
        other_msgs = sum(s.get("msg_count", 0) for s in minor_sessions)
        if other_msgs > 0:
            major_sessions.append({
                "title": "\u5176\u4ed6",
                "needs_title": False,
                "session_id": "other",
                "project": "",
                "size_kb": sum(s.get("size_kb", 0) for s in minor_sessions),
                "msg_count": other_msgs,
                "user_messages": [],
                "tools_used": [],
            })
    cc_sessions = major_sessions

    cc_titles = context.get("cc_titles", {})
    for i, s in enumerate(cc_sessions):
        sid = s.get("session_id", s.get("title", ""))
        short_id = sid[:8] if len(sid) > 8 else sid
        if short_id in cc_titles:
            s["title"] = cc_titles[short_id]
    d["cc_donut_labels"] = ",".join(f"'{s.get('title', '?')}'" for s in cc_sessions)
    d["cc_donut_values"] = ",".join(str(s.get("msg_count", 0)) for s in cc_sessions)
    d["cc_donut_colors"] = ",".join(
        f"'{DONUT_PALETTE[i % len(DONUT_PALETTE)]}'" for i in range(len(cc_sessions))
    )
    total_cc_msgs = sum(s.get("msg_count", 0) for s in cc_sessions) or 1
    d["cc_session_list"] = [
        {
            "name": s.get("title", "?"),
            "msgs": s.get("msg_count", 0),
            "pct": round(s.get("msg_count", 0) / total_cc_msgs * 100),
            "color": DONUT_PALETTE[i % len(DONUT_PALETTE)],
        }
        for i, s in enumerate(cc_sessions)
    ]
    d["work_mode"] = context.get("work_mode", "")

    # ── Reflection ──
    d["reflection_well"] = context.get("reflection_well", "")
    d["reflection_better"] = context.get("reflection_better", "")
    d["reflection_tomorrow"] = context.get("reflection_tomorrow", "")

    # ── Category Breakdown (Work/Media/Comms) ──
    cats = report.get("categories", {})
    cat_items = []
    cat_total = sum(v.get("total", 0) for v in cats.values())
    cat_labels = []
    cat_values = []
    cat_colors = []
    CAT_COLORS = {"Work": "#6c8cff", "Media": "#fb7185", "Comms": "#fbbf24", "Uncategorized": "#4b5563"}
    for cat_name, cat_data in sorted(cats.items(), key=lambda x: -x[1].get("total", 0)):
        secs = cat_data.get("total", 0)
        if secs < 60:
            continue
        pct = round(secs / cat_total * 100, 1) if cat_total > 0 else 0
        color = CAT_COLORS.get(cat_name, "#4b5563")
        cat_items.append({
            "cat_name": cat_name,
            "cat_time": _fmt_secs_hm(secs),
            "cat_pct": pct,
            "cat_color": color,
        })
        cat_labels.append(cat_name)
        cat_values.append(round(secs / 60))
        cat_colors.append(color)
        # Sub-categories
        for sub_name, sub_secs in sorted(cat_data.get("subs", {}).items(), key=lambda x: -x[1]):
            if sub_secs < 60:
                continue
            cat_items.append({
                "cat_name": f"  {sub_name}",
                "cat_time": _fmt_secs_hm(sub_secs),
                "cat_pct": round(sub_secs / cat_total * 100, 1) if cat_total > 0 else 0,
                "cat_color": color,
            })
    d["cat_items"] = cat_items
    d["cat_donut_labels"] = ",".join(f"'{x}'" for x in cat_labels)
    d["cat_donut_values"] = ",".join(str(x) for x in cat_values)
    d["cat_donut_colors"] = ",".join(f"'{x}'" for x in cat_colors)
    d["has_categories"] = len(cat_items) > 0

    # ── Deep Work Blocks ──
    try:
        dw_blocks = aw_client.get_deep_work_blocks(target_date)
        d["deep_work_blocks"] = len(dw_blocks)
    except Exception:
        d["deep_work_blocks"] = 0

    # ── Hourly Activity Heatmap (single row) ──
    try:
        hourly = aw_client.get_hourly_activity(target_date)
        max_h = max(hourly.values()) if hourly else 1
        heatmap_cells = []
        for h in range(24):
            secs = hourly.get(h, 0)
            intensity = min(secs / max_h, 1) if max_h > 0 else 0
            alpha = round(intensity * 0.85 + 0.05, 2) if intensity > 0.01 else 0
            bg = f"rgba(108,140,255,{alpha})" if alpha > 0 else "var(--bg-elevated)"
            heatmap_cells.append({"hour": f"{h:02d}", "bg": bg, "mins": f"{secs // 60}m"})
        d["hourly_cells"] = heatmap_cells
    except Exception:
        d["hourly_cells"] = []

    # ── Sleep Timing Bar ──
    try:
        st = garmin_client.get_sleep_timing(target_date)
        if st:
            d["has_sleep_timing"] = True
            d["sleep_start_time"] = st["sleep_start"]
            d["sleep_end_time"] = st["sleep_end"]
            # Convert to position on 20:00-12:00 axis (16h span)
            def _to_dec(t):
                hh, mm = map(int, t.split(":"))
                return hh + mm / 60
            axis_start, axis_len = 20, 16
            s_dec = _to_dec(st["sleep_start"])
            e_dec = _to_dec(st["sleep_end"])
            if s_dec < axis_start:
                s_dec += 24
            if e_dec < axis_start:
                e_dec += 24
            d["sleep_bar_left"] = round((s_dec - axis_start) / axis_len * 100, 1)
            d["sleep_bar_width"] = round((e_dec - s_dec) / axis_len * 100, 1)
        else:
            d["has_sleep_timing"] = False
    except Exception:
        d["has_sleep_timing"] = False

    # ── Garmin availability ──
    d["garmin_available"] = bool(garmin)

    # ── Good Night ──
    goodnight_text = context.get("goodnight", "")
    paragraphs = [p.strip() for p in goodnight_text.split("\n\n") if p.strip()]
    d["goodnight_paragraphs"] = "\n".join(f"<p>{p}</p>" for p in paragraphs) if paragraphs else ""

    return d


# ═══════════════════════════════════════════════════════
# Main Render Function
# ═══════════════════════════════════════════════════════

def render(target_date, context, output_path=None):
    """Render HTML diary for given date.

    Args:
        target_date: date object
        context: dict with LLM-generated content (see CONTEXT_SCHEMA)
        output_path: optional output path (default: diary directory)

    Returns:
        path to generated HTML file
    """
    # 1. Collect auto data
    report = daily_report.collect_data(target_date)

    # 2. Fetch 5-day Garmin trends
    print("Fetching 5-day Garmin trends...", file=sys.stderr)
    trends = _fetch_trends(target_date)

    # 3. Build template data
    data = build_data(report, trends, context)

    # 4. Read template
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        template = f.read()

    # 5. Render
    html = _mustache(template, data)

    # 6. Save
    if not output_path:
        month_dir = os.path.join(DIARY_BASE, target_date.strftime("%Y-%m"))
        os.makedirs(month_dir, exist_ok=True)
        output_path = os.path.join(month_dir, f"{target_date.isoformat()}.html")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"HTML diary saved: {output_path}", file=sys.stderr)

    # 7. Auto-update dashboard (last 7 days)
    try:
        import render_dashboard
        print("Updating dashboard...", file=sys.stderr)
        render_dashboard.render(
            target_date - timedelta(days=6),
            target_date,
        )
    except Exception as e:
        print(f"Dashboard update skipped: {e}", file=sys.stderr)

    return output_path


# ═══════════════════════════════════════════════════════
# Context JSON Schema (for reference)
# ═══════════════════════════════════════════════════════

CONTEXT_SCHEMA = {
    "title": "日记标题（如'Skill 体系整合日'）",
    "oneliner": "一句话总结今天",
    "tags": ["工具/xxx", "论文/xxx"],
    "task_groups": [
        {
            "label": "分组名（如'论文/学术'）",
            "color": "amber|accent|purple|green|cyan|red|rose",
            "items": [
                {"done": True, "text": "任务描述"},
            ],
        },
    ],
    "outputs": [
        {"tag": "标签名", "color": "amber", "desc": "产出描述"},
    ],
    "rest_fun": "休闲娱乐描述",
    "work_mode": "Claude Code 工作模式描述（一段话）",
    "reflection_well": "做得好的（一段话）",
    "reflection_better": "可以改进的（一段话）",
    "reflection_tomorrow": "明天计划（一段话）",
    "goodnight": "晚安语（段落之间用空行分隔，脚本自动包裹 <p> 标签）",
    "cc_titles": {"hash前8位": "人类可读标题（可选，覆盖 needs_title 的会话）"},
}


# ═══════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════

if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if len(sys.argv) < 3:
        print("Usage: python render_diary_html.py <YYYY-MM-DD> <context.json> [--output <path>]")
        print("\nContext JSON schema:")
        print(json.dumps(CONTEXT_SCHEMA, ensure_ascii=False, indent=2))
        sys.exit(1)

    target = date.fromisoformat(sys.argv[1])

    with open(sys.argv[2], "r", encoding="utf-8") as f:
        ctx = json.load(f)

    output = None
    if "--output" in sys.argv:
        idx = sys.argv.index("--output")
        if idx + 1 < len(sys.argv):
            output = sys.argv[idx + 1]

    result_path = render(target, ctx, output)
    print(result_path)
