"""
render_dashboard.py - 生成历史总览 Dashboard HTML

将日期范围内的 AW/Garmin/CC 数据聚合为可视化看板。

使用：
  python render_dashboard.py --start 2026-03-12 --end 2026-03-18
  python render_dashboard.py --start 2026-03-01               # end 默认今天
  python render_dashboard.py --days 7                          # 最近 7 天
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

import math
from datetime import date, timedelta
from collections import defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import aw_client
import garmin_client
import cc_client

TEMPLATE_PATH = os.path.join(SCRIPT_DIR, "..", "templates", "dashboard_template.html")
OUTPUT_PATH = os.path.expanduser(_CFG.get("dashboard_path", "~/Documents/diary/dashboard.html"))


# ═══════════════════════════════════════════════════════
# Mustache Renderer (shared with render_diary_html.py)
# ═══════════════════════════════════════════════════════

import re

def _mustache(template, ctx):
    """Minimal mustache renderer (same as render_diary_html.py)."""
    def _find_closing(tmpl, start, key):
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
        while True:
            m = re.search(r'\{\{([#^])(\w+)\}\}', tmpl)
            if not m:
                break
            sec_type = m.group(1)
            key = m.group(2)
            body, end_pos = _find_closing(tmpl, m.end(), key)
            val = data.get(key)
            if sec_type == '^':
                replacement = _process(body, data) if not val else ''
            else:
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
        tmpl = re.sub(r'\{\{\{(\w+)\}\}\}', lambda m: str(data.get(m.group(1), '')), tmpl)
        tmpl = re.sub(r'\{\{(\w+)\}\}', lambda m: str(data.get(m.group(1), '')), tmpl)
        return tmpl

    return _process(template, ctx)


# ═══════════════════════════════════════════════════════
# Data Collection
# ═══════════════════════════════════════════════════════

def _collect_daily(target_date):
    """Collect one day's data from all sources. Returns dict or None on total failure."""
    day = {"date": target_date.isoformat(), "label": target_date.strftime("%m/%d")}

    # AW
    try:
        if aw_client.is_available():
            active, idle = aw_client.get_active_time(target_date)
            day["active_secs"] = active
            day["idle_secs"] = idle
            day["categories"] = aw_client.get_categorized_time(target_date)
            day["apps"] = aw_client.get_app_usage(target_date)
            day["deep_work"] = aw_client.get_deep_work_blocks(target_date)
            day["hourly"] = aw_client.get_hourly_activity(target_date)
        else:
            day["active_secs"] = 0
            day["idle_secs"] = 0
    except Exception:
        day["active_secs"] = 0
        day["idle_secs"] = 0

    # Garmin
    try:
        if garmin_client.is_available():
            day["garmin"] = garmin_client.get_health_data(target_date)
            day["sleep_timing"] = garmin_client.get_sleep_timing(target_date)
    except Exception:
        pass

    # CC
    try:
        sessions = cc_client.get_sessions(target_date)
        day["cc_sessions"] = [s for s in sessions if s.get("size_kb", 0) >= 5]
    except Exception:
        day["cc_sessions"] = []

    return day


def collect_range(start_date, end_date):
    """Collect data for each day in [start, end]. Returns list of daily dicts."""
    days = []
    current = start_date
    total = (end_date - start_date).days + 1
    i = 0
    while current <= end_date:
        i += 1
        print(f"\r  [{i}/{total}] {current.isoformat()}...", end="", file=sys.stderr)
        days.append(_collect_daily(current))
        current += timedelta(days=1)
    print("", file=sys.stderr)
    return days


# ═══════════════════════════════════════════════════════
# Aggregation & Stats
# ═══════════════════════════════════════════════════════

def _safe_avg(values):
    """Average of non-None values, or None if empty."""
    valid = [v for v in values if v is not None]
    return round(sum(valid) / len(valid), 1) if valid else None


def _pearson(x, y):
    """Pearson correlation coefficient. Returns float or None."""
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    n = len(pairs)
    if n < 3:
        return None
    xs, ys = zip(*pairs)
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((xi - mx) ** 2 for xi in xs))
    sy = math.sqrt(sum((yi - my) ** 2 for yi in ys))
    if sx == 0 or sy == 0:
        return None
    cov = sum((xi - mx) * (yi - my) for xi, yi in pairs)
    return round(cov / (sx * sy), 2)


def _fmt_hm(minutes):
    h, m = int(minutes) // 60, int(minutes) % 60
    return f"{h}h{m:02d}m" if h > 0 else f"{m}m"


def _fmt_secs_hm(secs):
    return _fmt_hm(int(secs) // 60)


def _delta_str(current, previous):
    """Format delta as +X% / -X% or '' if not computable."""
    if current is None or previous is None or previous == 0:
        return ""
    pct = (current - previous) / abs(previous) * 100
    arrow = "\u2191" if pct > 0 else "\u2193"
    return f"{arrow}{abs(pct):.0f}%"


def build_dashboard_data(days, compare_days=None):
    """Transform daily data list → template variables dict."""
    d = {}
    n = len(days)

    labels = [day["label"] for day in days]

    # ── Per-day series ──
    active_hours = []
    active_rates = []
    cat_work, cat_media, cat_comms, cat_other = [], [], [], []
    work_subs_all = defaultdict(list)
    sleep_hours = []
    battery_max = []
    hr_resting = []
    stress_avg = []
    steps = []
    workout_counts = []
    workout_mins = []
    all_workout_types = defaultdict(int)
    cc_session_counts = []
    cc_msg_rates = []
    deep_work_counts = []
    deep_work_hours_list = []
    hourly_matrix = []
    sleep_patterns = []

    all_apps = defaultdict(int)

    for day in days:
        active = day.get("active_secs", 0)
        idle = day.get("idle_secs", 0)
        total_screen = active + idle
        active_hours.append(round(active / 3600, 2) if active > 0 else None)
        active_rates.append(round(active / total_screen * 100, 1) if total_screen > 0 else None)

        # Categories
        cats = day.get("categories", {})
        cat_work.append(round(cats.get("Work", {}).get("total", 0) / 3600, 2))
        cat_media.append(round(cats.get("Media", {}).get("total", 0) / 3600, 2))
        cat_comms.append(round(cats.get("Comms", {}).get("total", 0) / 3600, 2))
        other_secs = sum(v["total"] for k, v in cats.items() if k not in ("Work", "Media", "Comms"))
        cat_other.append(round(other_secs / 3600, 2))

        # Work subcategories
        work_subs = cats.get("Work", {}).get("subs", {})
        for sub_name in ("Programming", "Research", "Office", "Browser"):
            work_subs_all[sub_name].append(round(work_subs.get(sub_name, 0) / 3600, 2))

        # Apps
        for app, secs in day.get("apps", {}).items():
            all_apps[app] += secs

        # Garmin
        g = day.get("garmin") or {}
        sl = g.get("sleep") or {}
        sleep_min = sl.get("duration_min")
        sleep_hours.append(round(sleep_min / 60, 2) if sleep_min else None)
        bb = g.get("body_battery") or {}
        battery_max.append(bb.get("max"))
        hr = g.get("heart_rate") or {}
        hr_resting.append(hr.get("resting"))
        st = g.get("stress") or {}
        stress_avg.append(st.get("avg"))
        steps_val = (g.get("steps") or {}).get("total")
        steps.append(steps_val if steps_val and steps_val > 0 else None)

        # Workouts
        acts = g.get("activities", [])
        workout_counts.append(len(acts))
        day_workout_min = sum(a.get("duration_min", 0) for a in acts)
        workout_mins.append(day_workout_min if acts else 0)
        for a in acts:
            atype = a.get("type", "other")
            all_workout_types[atype] += 1

        # CC
        cc = day.get("cc_sessions", [])
        cc_session_counts.append(len(cc))
        total_msgs = sum(s.get("msg_count", 0) for s in cc)
        cc_msg_rates.append(round(total_msgs / len(cc), 1) if cc else None)

        # Deep work
        dw = day.get("deep_work", [])
        deep_work_counts.append(len(dw))
        deep_work_hours_list.append(round(sum(b.get("duration_min", 0) for b in dw) / 60, 2))

        # Hourly activity
        hourly = day.get("hourly", {})
        hourly_matrix.append([hourly.get(h, 0) for h in range(24)])

        # Sleep pattern
        st_data = day.get("sleep_timing")
        if st_data:
            # Convert HH:MM to decimal hours
            def _to_dec(t):
                hh, mm = map(int, t.split(":"))
                return hh + mm / 60
            sleep_patterns.append({
                "date": day["label"],
                "start": _to_dec(st_data["sleep_start"]),
                "end": _to_dec(st_data["sleep_end"]),
            })
        else:
            sleep_patterns.append({"date": day["label"], "start": None, "end": None})

    # ── Stat strip aggregates ──
    total_active_secs = sum(day.get("active_secs", 0) for day in days)
    avg_active_rate = _safe_avg(active_rates)
    total_cc_sessions = sum(cc_session_counts)
    total_cc_messages = sum(
        sum(s.get("msg_count", 0) for s in day.get("cc_sessions", []))
        for day in days
    )
    avg_sleep = _safe_avg([s for s in sleep_hours if s])
    avg_steps = _safe_avg([s for s in steps if s])

    # ── Compare period deltas ──
    prev_active_secs = None
    prev_avg_rate = None
    prev_avg_sleep = None
    prev_avg_steps = None
    if compare_days:
        prev_active_secs = sum(day.get("active_secs", 0) for day in compare_days)
        prev_rates = []
        prev_sleeps = []
        prev_steps_list = []
        for day in compare_days:
            a, i = day.get("active_secs", 0), day.get("idle_secs", 0)
            t = a + i
            if t > 0:
                prev_rates.append(a / t * 100)
            g = day.get("garmin") or {}
            sl = (g.get("sleep") or {}).get("duration_min")
            if sl:
                prev_sleeps.append(sl / 60)
            st = (g.get("steps") or {}).get("total")
            if st and st > 0:
                prev_steps_list.append(st)
        prev_avg_rate = _safe_avg(prev_rates)
        prev_avg_sleep = _safe_avg(prev_sleeps)
        prev_avg_steps = _safe_avg(prev_steps_list)

    d["total_screen"] = _fmt_secs_hm(total_active_secs)
    d["total_screen_delta"] = _delta_str(total_active_secs, prev_active_secs)
    d["avg_active_rate"] = f"{avg_active_rate:.0f}" if avg_active_rate else "N/A"
    d["avg_rate_delta"] = _delta_str(avg_active_rate, prev_avg_rate)
    d["total_cc_sessions"] = total_cc_sessions
    d["total_cc_messages"] = total_cc_messages
    d["avg_sleep"] = f"{avg_sleep:.1f}h" if avg_sleep else "N/A"
    d["avg_sleep_delta"] = _delta_str(avg_sleep, prev_avg_sleep)
    d["avg_steps"] = f"{int(avg_steps):,}" if avg_steps else "N/A"
    d["avg_steps_delta"] = _delta_str(avg_steps, prev_avg_steps)
    total_workouts = sum(workout_counts)
    total_workout_min = sum(workout_mins)
    d["total_workouts"] = total_workouts
    d["total_workout_time"] = _fmt_hm(total_workout_min) if total_workout_min > 0 else "0"

    # ── Top Apps (aggregated, <5min → Other) ──
    top_apps = []
    other_secs = 0
    for app, secs in sorted(all_apps.items(), key=lambda x: -x[1]):
        if secs < 300:
            other_secs += secs
        else:
            top_apps.append({"name": app, "hours": round(secs / 3600, 1)})
    if other_secs > 0:
        top_apps.append({"name": "Other", "hours": round(other_secs / 3600, 1)})
    top_apps = top_apps[:15]

    # ── Correlations ──
    # Sleep(day N) vs Active Rate(day N+1)
    sleep_for_corr = sleep_hours[:-1] if len(sleep_hours) > 1 else []
    rate_next = active_rates[1:] if len(active_rates) > 1 else []
    r_sleep_rate = _pearson(sleep_for_corr, rate_next)

    # Steps vs Body Battery Max
    r_steps_bb = _pearson(steps, battery_max)

    # CC messages vs Programming hours
    cc_msg_daily = [
        sum(s.get("msg_count", 0) for s in day.get("cc_sessions", []))
        for day in days
    ]
    prog_hours = work_subs_all.get("Programming", [])
    r_cc_prog = _pearson(cc_msg_daily, prog_hours)

    correlations = []
    if r_sleep_rate is not None:
        correlations.append({"x": "Sleep (h)", "y": "Next-day Active Rate (%)", "r": r_sleep_rate})
    if r_steps_bb is not None:
        correlations.append({"x": "Steps", "y": "Body Battery Max", "r": r_steps_bb})
    if r_cc_prog is not None:
        correlations.append({"x": "CC Messages", "y": "Programming (h)", "r": r_cc_prog})

    # ── Weekday/Weekend split ──
    weekday_indices = []  # 0=Mon..6=Sun for JS
    wd_active, we_active = [], []
    wd_sleep, we_sleep = [], []
    wd_steps, we_steps = [], []
    wd_dw, we_dw = [], []
    for i, day in enumerate(days):
        dt = date.fromisoformat(day["date"])
        wd = dt.weekday()
        weekday_indices.append(wd)
        is_weekend = wd >= 5
        ah = active_hours[i]
        sh = sleep_hours[i]
        st_val = steps[i]
        dwh = deep_work_hours_list[i]
        wm = workout_mins[i]
        if is_weekend:
            if ah is not None: we_active.append(ah)
            if sh is not None: we_sleep.append(sh)
            if st_val is not None: we_steps.append(st_val)
            we_dw.append(dwh)
        else:
            if ah is not None: wd_active.append(ah)
            if sh is not None: wd_sleep.append(sh)
            if st_val is not None: wd_steps.append(st_val)
            wd_dw.append(dwh)

    weekday_weekend = {
        "weekday": {
            "screen_h": round(sum(wd_active) / len(wd_active), 1) if wd_active else None,
            "sleep_h": round(sum(wd_sleep) / len(wd_sleep), 1) if wd_sleep else None,
            "steps": round(sum(wd_steps) / len(wd_steps)) if wd_steps else None,
            "deep_work_h": round(sum(wd_dw) / len(wd_dw), 1) if wd_dw else None,
            "count": len([w for w in weekday_indices if w < 5]),
        },
        "weekend": {
            "screen_h": round(sum(we_active) / len(we_active), 1) if we_active else None,
            "sleep_h": round(sum(we_sleep) / len(we_sleep), 1) if we_sleep else None,
            "steps": round(sum(we_steps) / len(we_steps)) if we_steps else None,
            "deep_work_h": round(sum(we_dw) / len(we_dw), 1) if we_dw else None,
            "count": len([w for w in weekday_indices if w >= 5]),
        },
    }

    # ── Streaks ──
    def _streak(values, threshold):
        """Longest consecutive run of values >= threshold (skipping None)."""
        best, cur = 0, 0
        for v in values:
            if v is not None and v >= threshold:
                cur += 1
                best = max(best, cur)
            else:
                cur = 0
        # also return current (tail) streak
        tail = 0
        for v in reversed(values):
            if v is not None and v >= threshold:
                tail += 1
            else:
                break
        return {"best": best, "current": tail}

    streaks = {
        "steps_5k": _streak(steps, 5000),
        "sleep_7h": _streak(sleep_hours, 7.0),
        "cc_active": _streak(cc_session_counts, 1),
    }

    # ── Period Comparison (daily averages) ──
    curr_avg_screen = round(total_active_secs / 3600 / n, 1) if n > 0 else 0
    curr_avg_dw = round(sum(deep_work_hours_list) / n, 1) if n > 0 else 0
    curr_avg_cc_msgs = round(total_cc_messages / n, 1) if n > 0 else 0

    period_compare = {
        "current_label": f"{days[0]['label']}\u2013{days[-1]['label']}",
        "current": {
            "screen_h": curr_avg_screen,
            "active_rate": round(avg_active_rate, 1) if avg_active_rate else 0,
            "sleep_h": round(avg_sleep, 1) if avg_sleep else 0,
            "steps": round(avg_steps) if avg_steps else 0,
            "deep_work_h": curr_avg_dw,
            "cc_sessions": round(total_cc_sessions / n, 1) if n > 0 else 0,
            "cc_messages": round(curr_avg_cc_msgs),
            "workouts": total_workouts,
        },
        "previous": None,
        "previous_label": None,
    }

    if compare_days:
        cn = len(compare_days)
        p_total_active = sum(dd.get("active_secs", 0) for dd in compare_days)
        p_sleep, p_steps, p_dw, p_rates = [], [], [], []
        p_cc_sess, p_cc_msgs_t, p_workouts_t = 0, 0, 0

        for cd in compare_days:
            a_s, i_s = cd.get("active_secs", 0), cd.get("idle_secs", 0)
            t_s = a_s + i_s
            if t_s > 0:
                p_rates.append(a_s / t_s * 100)
            g_c = cd.get("garmin") or {}
            sl_m = (g_c.get("sleep") or {}).get("duration_min")
            if sl_m:
                p_sleep.append(sl_m / 60)
            sv_c = (g_c.get("steps") or {}).get("total")
            if sv_c and sv_c > 0:
                p_steps.append(sv_c)
            dw_b = cd.get("deep_work", [])
            p_dw.append(sum(b.get("duration_min", 0) for b in dw_b) / 60)
            cc_l = cd.get("cc_sessions", [])
            p_cc_sess += len(cc_l)
            p_cc_msgs_t += sum(s.get("msg_count", 0) for s in cc_l)
            p_workouts_t += len(g_c.get("activities") or [])

        period_compare["previous_label"] = f"{compare_days[0]['label']}\u2013{compare_days[-1]['label']}"
        period_compare["previous"] = {
            "screen_h": round(p_total_active / 3600 / cn, 1) if cn > 0 else 0,
            "active_rate": round(sum(p_rates) / len(p_rates), 1) if p_rates else 0,
            "sleep_h": round(sum(p_sleep) / len(p_sleep), 1) if p_sleep else 0,
            "steps": round(sum(p_steps) / len(p_steps)) if p_steps else 0,
            "deep_work_h": round(sum(p_dw) / cn, 1) if cn > 0 else 0,
            "cc_sessions": round(p_cc_sess / cn, 1) if cn > 0 else 0,
            "cc_messages": round(p_cc_msgs_t / cn) if cn > 0 else 0,
            "workouts": p_workouts_t,
        }

    # ── Goal Achievement ──
    sleep_valid = [s for s in sleep_hours if s is not None]
    steps_valid = [s for s in steps if s is not None]
    rates_valid = [r for r in active_rates if r is not None]

    def _goal(name, met, total):
        return {"name": name, "met": met, "total": total,
                "pct": round(met / total * 100) if total > 0 else 0}

    goal_achievement = [
        _goal("Sleep \u2265 7h", sum(1 for s in sleep_valid if s >= 7), len(sleep_valid)),
        _goal("Steps \u2265 5k", sum(1 for s in steps_valid if s >= 5000), len(steps_valid)),
        _goal("Deep Work \u2265 4h", sum(1 for h in deep_work_hours_list if h >= 4), n),
        _goal("Active \u2265 50%", sum(1 for r in rates_valid if r >= 50), len(rates_valid)),
    ]

    # ── Radar comparison (normalized: target = 100%) ──
    def _rnorm(val, cap):
        if val is None or val == 0:
            return 0
        return min(round(val / cap * 100), 100)

    radar = {
        "labels": ["Sleep", "Steps", "Deep Work", "Active Rate", "CC Productivity"],
        "current": [
            _rnorm(avg_sleep, 8),
            _rnorm(avg_steps, 8000),
            _rnorm(curr_avg_dw, 6),
            _rnorm(avg_active_rate, 60),
            _rnorm(curr_avg_cc_msgs, 300),
        ],
    }
    if period_compare["previous"]:
        p_r = period_compare["previous"]
        radar["previous"] = [
            _rnorm(p_r["sleep_h"], 8),
            _rnorm(p_r["steps"], 8000),
            _rnorm(p_r["deep_work_h"], 6),
            _rnorm(p_r["active_rate"], 60),
            _rnorm(p_r["cc_messages"], 300),
        ]

    # ── Build JSON blob for charts ──
    iso_dates = [day["date"] for day in days]
    chart_data = {
        "labels": labels,
        "dates": iso_dates,
        "weekday_indices": weekday_indices,
        "active_hours": active_hours,
        "active_rates": active_rates,
        "cat_work": cat_work,
        "cat_media": cat_media,
        "cat_comms": cat_comms,
        "cat_other": cat_other,
        "work_subs": dict(work_subs_all),
        "sleep_hours": sleep_hours,
        "battery_max": battery_max,
        "hr_resting": hr_resting,
        "stress_avg": stress_avg,
        "steps": steps,
        "cc_sessions": cc_session_counts,
        "cc_msg_rate": cc_msg_rates,
        "top_apps": top_apps,
        "sleep_pattern": sleep_patterns,
        "deep_work_blocks": deep_work_counts,
        "deep_work_hours": deep_work_hours_list,
        "hourly": hourly_matrix,
        "workout_counts": workout_counts,
        "workout_mins": workout_mins,
        "workout_types": dict(all_workout_types),
        "correlations": correlations,
        "weekday_weekend": weekday_weekend,
        "streaks": streaks,
        "period_compare": period_compare,
        "goal_achievement": goal_achievement,
        "radar": radar,
    }

    d["dashboard_json"] = json.dumps(chart_data, ensure_ascii=True)
    d["days_count"] = n
    return d


# ═══════════════════════════════════════════════════════
# Render
# ═══════════════════════════════════════════════════════

def render(start_date, end_date, output_path=None):
    """Main entry: collect → aggregate → render HTML."""
    date_range = f"{start_date.isoformat()} ~ {end_date.isoformat()}"
    print(f"Dashboard: {date_range}", file=sys.stderr)

    # Collect current period
    print("Collecting data...", file=sys.stderr)
    days = collect_range(start_date, end_date)

    # Collect compare period (same length, immediately before)
    period_len = (end_date - start_date).days + 1
    compare_end = start_date - timedelta(days=1)
    compare_start = compare_end - timedelta(days=period_len - 1)
    print(f"Collecting compare period ({compare_start} ~ {compare_end})...", file=sys.stderr)
    compare_days = collect_range(compare_start, compare_end)

    # Build template data
    data = build_dashboard_data(days, compare_days)
    data["date_range"] = date_range

    # Read & render template
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        template = f.read()

    html = _mustache(template, data)

    if not output_path:
        output_path = OUTPUT_PATH
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Dashboard saved: {output_path}", file=sys.stderr)
    return output_path


# ═══════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════

if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

    import argparse
    parser = argparse.ArgumentParser(description="Generate dashboard HTML")
    parser.add_argument("--start", type=str, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, help="End date (YYYY-MM-DD), default=today")
    parser.add_argument("--days", type=int, help="Last N days (alternative to --start)")
    parser.add_argument("--output", type=str, help="Output path")
    args = parser.parse_args()

    end = date.fromisoformat(args.end) if args.end else date.today()
    if args.days:
        start = end - timedelta(days=args.days - 1)
    elif args.start:
        start = date.fromisoformat(args.start)
    else:
        start = end - timedelta(days=6)  # default 7 days

    result = render(start, end, args.output)
    print(result)
