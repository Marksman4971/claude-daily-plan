"""
ActivityWatch API Client - 从 ActivityWatch 获取电脑使用数据

供 report.py / diary 等模块调用。

直接运行可测试：
  python aw_client.py              # 今天的数据
  python aw_client.py 2026-03-09   # 指定日期
"""
import sys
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

import urllib.request
import urllib.error
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from collections import defaultdict

AW_BASE = "http://localhost:5600/api/0"
HOSTNAME = _CFG.get("aw_hostname", "my-hostname")
BUCKET_WINDOW = f"aw-watcher-window_{HOSTNAME}"
BUCKET_AFK = f"aw-watcher-afk_{HOSTNAME}"

# UTC+8
LOCAL_TZ = timezone(timedelta(hours=8))

# 进程名 -> 友好名称
PROCESS_NAMES = {
    "Code.exe": "Visual Studio Code",
    "msedge.exe": "Edge",
    "chrome.exe": "Chrome",
    "firefox.exe": "Firefox",
    "WINWORD.EXE": "Word",
    "EXCEL.EXE": "Excel",
    "POWERPNT.EXE": "PowerPoint",
    "Zotero.exe": "Zotero",
    "Acrobat.exe": "Adobe Acrobat",
    "AcroRd32.exe": "Adobe Acrobat",
    "Typora.exe": "Typora",
    "Obsidian.exe": "Obsidian",
    "Weixin.exe": "WeChat",
    "WeChat.exe": "WeChat",
    "QQ.exe": "QQ",
    "explorer.exe": "File Manager",
    "WindowsTerminal.exe": "Windows Terminal",
    "cmd.exe": "CMD",
    "powershell.exe": "PowerShell",
    "pwsh.exe": "PowerShell",
    "Clash for Windows.exe": "Clash",
    "clash-verge.exe": "Clash Verge",
    "Spotify.exe": "Spotify",
    "potplayer.exe": "PotPlayer",
    "PotPlayerMini64.exe": "PotPlayer",
    "vlc.exe": "VLC",
    "Notion.exe": "Notion",
    "ONENOTE.EXE": "OneNote",
    "Teams.exe": "Teams",
    "Telegram.exe": "Telegram",
    "aw-qt.exe": "ActivityWatch",
}


def _api_get(path):
    """GET request to AW API, returns parsed JSON or None."""
    try:
        url = f"{AW_BASE}{path}"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        return None


def is_available():
    """Check if ActivityWatch API is reachable."""
    info = _api_get("/info")
    return info is not None


def _date_range_params(target_date):
    """Build start/end query params for a local date (UTC+8).

    Day boundary: 04:00 ~ next day 04:00 (user works past midnight).
    """
    start_local = datetime(target_date.year, target_date.month, target_date.day, 4, 0, 0, tzinfo=LOCAL_TZ)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    end_utc = end_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    return start_utc, end_utc


def get_window_events(target_date):
    """Get all window events for a date. Returns list of dicts with app, title, duration."""
    start, end = _date_range_params(target_date)
    start_enc = urllib.parse.quote(start, safe=":-")
    end_enc = urllib.parse.quote(end, safe=":-")
    events = _api_get(f"/buckets/{BUCKET_WINDOW}/events?start={start_enc}&end={end_enc}&limit=-1")
    if not events:
        return []
    return [
        {
            "app": e["data"].get("app", ""),
            "title": e["data"].get("title", ""),
            "duration": e.get("duration", 0),
            "timestamp": e.get("timestamp", ""),
        }
        for e in events
    ]


def get_afk_events(target_date):
    """Get AFK events for a date. Returns list of dicts with status, duration."""
    start, end = _date_range_params(target_date)
    start_enc = urllib.parse.quote(start, safe=":-")
    end_enc = urllib.parse.quote(end, safe=":-")
    events = _api_get(f"/buckets/{BUCKET_AFK}/events?start={start_enc}&end={end_enc}&limit=-1")
    if not events:
        return []
    return [
        {
            "status": e["data"].get("status", ""),
            "duration": e.get("duration", 0),
            "timestamp": e.get("timestamp", ""),
        }
        for e in events
    ]


def get_active_time(target_date):
    """Get active/idle time totals in seconds. Returns (active_secs, idle_secs).

    Deduplicates AFK events by timestamp (AW sometimes creates duplicate entries).
    """
    afk = get_afk_events(target_date)
    # Deduplicate: keep only one event per unique timestamp
    seen = set()
    unique = []
    for e in afk:
        key = e["timestamp"]
        if key not in seen:
            seen.add(key)
            unique.append(e)
    active = sum(e["duration"] for e in unique if e["status"] == "not-afk")
    idle = sum(e["duration"] for e in unique if e["status"] == "afk")
    return active, idle


def _friendly_name(process_name):
    """Convert process name to friendly app name."""
    return PROCESS_NAMES.get(process_name, process_name.replace(".exe", ""))


def get_app_usage(target_date):
    """Aggregate app usage for a date. Returns dict {app_name: duration_seconds}."""
    events = get_window_events(target_date)
    apps = defaultdict(float)
    for e in events:
        name = _friendly_name(e["app"])
        apps[name] += e["duration"]
    # Round to int and filter out tiny entries
    return {k: int(v) for k, v in apps.items() if v >= 1}


def get_timeline(target_date):
    """Get timeline of app usage blocks (for diary). Returns sorted list of raw events."""
    events = get_window_events(target_date)
    timeline = []
    for e in events:
        if e["duration"] < 10:
            continue
        ts = e["timestamp"]
        try:
            dt = datetime.fromisoformat(ts).astimezone(LOCAL_TZ)
            timeline.append({
                "time": dt.strftime("%H:%M"),
                "app": _friendly_name(e["app"]),
                "title": e["title"],
                "duration": int(e["duration"]),
            })
        except (ValueError, TypeError):
            continue
    timeline.sort(key=lambda x: x["time"])
    return timeline


def _gap_minutes(t1, t2):
    """Minutes between two HH:MM strings."""
    try:
        h1, m1 = map(int, t1.split(":"))
        h2, m2 = map(int, t2.split(":"))
        return (h2 * 60 + m2) - (h1 * 60 + m1)
    except Exception:
        return 999


def get_merged_timeline(target_date, merge_gap=300, min_block=30):
    """Get merged timeline blocks, same format as manic_client.get_timeline().

    Merge rule: same app + gap <= merge_gap seconds -> merge into one block.
    Only returns blocks >= min_block seconds (default 5 min).

    Returns list of {start_time, end_time, app, duration, contexts[]}.
    """
    events = get_window_events(target_date)
    if not events:
        return []

    # Convert to local time and sort chronologically
    parsed = []
    for e in events:
        if e["duration"] < 5:
            continue
        try:
            dt = datetime.fromisoformat(e["timestamp"]).astimezone(LOCAL_TZ)
            parsed.append({
                "dt": dt,
                "start_time": dt.strftime("%H:%M"),
                "app": _friendly_name(e["app"]),
                "title": e.get("title", ""),
                "duration": int(e["duration"]),
            })
        except (ValueError, TypeError):
            continue

    parsed.sort(key=lambda x: x["dt"])

    # Extract context from window title (everything before last " - AppName")
    def _ctx(title):
        parts = [p.strip() for p in title.split(" - ")]
        return " - ".join(parts[:-1]) if len(parts) >= 2 else title

    # Merge consecutive same-app events
    blocks = []
    current = None
    for e in parsed:
        can_merge = False
        if current and current["app"] == e["app"]:
            current_end = current["_end_dt"]
            gap = (e["dt"] - current_end).total_seconds()
            if gap <= merge_gap:
                can_merge = True

        if can_merge:
            current["duration"] += e["duration"]
            current["_end_dt"] = e["dt"] + timedelta(seconds=e["duration"])
            current["end_time"] = current["_end_dt"].strftime("%H:%M")
            ctx = _ctx(e["title"])
            if ctx and ctx not in current["contexts"]:
                current["contexts"].append(ctx)
        else:
            if current and current["duration"] >= min_block:
                del current["_end_dt"]
                blocks.append(current)
            end_dt = e["dt"] + timedelta(seconds=e["duration"])
            ctx = _ctx(e["title"])
            current = {
                "start_time": e["start_time"],
                "end_time": end_dt.strftime("%H:%M"),
                "app": e["app"],
                "duration": e["duration"],
                "contexts": [ctx] if ctx else [],
                "_end_dt": end_dt,
            }

    if current and current["duration"] >= min_block:
        del current["_end_dt"]
        blocks.append(current)

    # Second pass: merge consecutive same-app blocks separated by short interruptions
    if len(blocks) >= 2:
        merged = [blocks[0]]
        for b in blocks[1:]:
            prev = merged[-1]
            if prev["app"] == b["app"]:
                # Same app — check gap between prev end and current start
                gap_min = _gap_minutes(prev["end_time"], b["start_time"])
                if gap_min <= 10:  # 10-min tolerance for second pass
                    # Merge: extend prev block
                    prev["end_time"] = b["end_time"]
                    prev["duration"] += b["duration"]
                    for ctx in b.get("contexts", []):
                        if ctx and ctx not in prev["contexts"]:
                            prev["contexts"].append(ctx)
                    continue
            merged.append(b)
        blocks = merged

    return blocks


def get_usage_periods(target_date):
    """Get Active/Away periods (replaces manic_client.get_usage_periods).

    Returns list of {start_time, end_time, is_active, duration} in HH:MM format.
    """
    afk = get_afk_events(target_date)
    if not afk:
        return []
    periods = []
    for e in afk:
        if e["duration"] < 10:
            continue
        try:
            dt = datetime.fromisoformat(e["timestamp"]).astimezone(LOCAL_TZ)
            end_dt = dt + timedelta(seconds=e["duration"])
            periods.append({
                "start_time": dt.strftime("%H:%M"),
                "end_time": end_dt.strftime("%H:%M"),
                "is_active": e["status"] == "not-afk",
                "duration": int(e["duration"]),
            })
        except (ValueError, TypeError):
            continue
    periods.sort(key=lambda x: x["start_time"])
    return periods


def get_categorized_time(target_date):
    """Get time breakdown by AW categories (configured in Settings).

    Returns dict:
    {
        'Work': {'total': 28000, 'subs': {'Programming': 15000, 'Research': 5000, ...}},
        'Media': {'total': 600, 'subs': {'Video': 600}},
        'Comms': {'total': 4000, 'subs': {'IM': 4000}},
        'Uncategorized': {'total': 300, 'subs': {}},
    }
    """
    import re as _re

    # 1. Fetch category rules from AW settings
    settings = _api_get("/settings")
    if not settings:
        return {}
    classes = settings.get("classes", [])
    if not classes:
        return {}

    # Build compiled rules sorted by depth (deepest first for priority)
    rules = []
    for c in classes:
        r = c.get("rule", {})
        if r.get("type") != "regex" or not r.get("regex"):
            continue
        flags = _re.IGNORECASE if r.get("ignore_case") else 0
        try:
            rx = _re.compile(r["regex"], flags)
        except _re.error:
            continue
        name = c.get("name", [])
        depth = len(name)
        rules.append({"name": name, "depth": depth, "rx": rx})
    rules.sort(key=lambda x: -x["depth"])  # deepest first

    # 2. Fetch window events
    events = get_window_events(target_date)
    if not events:
        return {}

    # 3. Categorize each event (deepest matching rule wins)
    cat_totals = {}  # "Work" -> total secs
    sub_totals = {}  # ("Work", "Programming") -> total secs

    for e in events:
        title = e.get("title", "")
        app = e.get("app", "")
        dur = e.get("duration", 0)
        match_text = f"{title} {app}"

        matched = None
        for rule in rules:
            if rule["rx"].search(match_text):
                matched = rule["name"]
                break

        if not matched:
            matched = ["Uncategorized"]

        top = matched[0]
        cat_totals[top] = cat_totals.get(top, 0) + dur

        if len(matched) >= 2:
            sub = matched[1]
            key = (top, sub)
            sub_totals[key] = sub_totals.get(key, 0) + dur

    # 4. Build result
    result = {}
    for cat, total in sorted(cat_totals.items(), key=lambda x: -x[1]):
        subs = {}
        for (c, s), dur in sub_totals.items():
            if c == cat:
                subs[s] = int(dur)
        result[cat] = {"total": int(total), "subs": subs}

    return result


def _load_category_rules():
    """Load and compile AW category rules from settings."""
    import re as _re
    settings = _api_get("/settings")
    if not settings:
        return []
    classes = settings.get("classes", [])
    rules = []
    for c in classes:
        r = c.get("rule", {})
        if r.get("type") != "regex" or not r.get("regex"):
            continue
        flags = _re.IGNORECASE if r.get("ignore_case") else 0
        try:
            rx = _re.compile(r["regex"], flags)
        except _re.error:
            continue
        name = c.get("name", [])
        depth = len(name)
        rules.append({"name": name, "depth": depth, "rx": rx})
    rules.sort(key=lambda x: -x["depth"])
    return rules


def _classify_event(event, rules):
    """Classify a single event. Returns category path list e.g. ["Work", "Programming"]."""
    title = event.get("title", "")
    app = event.get("app", "")
    match_text = f"{title} {app}"
    for rule in rules:
        if rule["rx"].search(match_text):
            return rule["name"]
    return ["Uncategorized"]


def get_deep_work_blocks(target_date, min_minutes=45):
    """Detect sustained deep work blocks (Work>Programming or Work>Research).

    Returns list of {start: "HH:MM", end: "HH:MM", duration_min: int, category: str}.
    """
    rules = _load_category_rules()
    if not rules:
        return []
    events = get_window_events(target_date)
    if not events:
        return []

    classified = []
    for e in events:
        if e["duration"] < 5:
            continue
        try:
            dt = datetime.fromisoformat(e["timestamp"]).astimezone(LOCAL_TZ)
            cat = _classify_event(e, rules)
            if len(cat) >= 2 and cat[0] == "Work" and cat[1] in ("Programming", "Research"):
                classified.append({
                    "dt": dt,
                    "duration": e["duration"],
                    "category": cat[1],
                })
        except (ValueError, TypeError):
            continue

    if not classified:
        return []
    classified.sort(key=lambda x: x["dt"])

    blocks = []
    cur = None
    for e in classified:
        if cur:
            gap = (e["dt"] - cur["end_dt"]).total_seconds()
            if gap <= 300:
                cur["end_dt"] = e["dt"] + timedelta(seconds=e["duration"])
                cur["duration"] += e["duration"]
                continue
        if cur and cur["duration"] >= min_minutes * 60:
            blocks.append({
                "start": cur["start_dt"].strftime("%H:%M"),
                "end": cur["end_dt"].strftime("%H:%M"),
                "duration_min": int(cur["duration"]) // 60,
                "category": cur["category"],
            })
        cur = {
            "start_dt": e["dt"],
            "end_dt": e["dt"] + timedelta(seconds=e["duration"]),
            "duration": e["duration"],
            "category": e["category"],
        }

    if cur and cur["duration"] >= min_minutes * 60:
        blocks.append({
            "start": cur["start_dt"].strftime("%H:%M"),
            "end": cur["end_dt"].strftime("%H:%M"),
            "duration_min": int(cur["duration"]) // 60,
            "category": cur["category"],
        })

    return blocks


def get_hourly_activity(target_date):
    """Per-hour active (not-afk) seconds. Returns dict {0: secs, ..., 23: secs}."""
    afk = get_afk_events(target_date)
    hours = {h: 0 for h in range(24)}
    seen = set()
    for e in afk:
        if e["status"] != "not-afk":
            continue
        key = e["timestamp"]
        if key in seen:
            continue
        seen.add(key)
        try:
            dt = datetime.fromisoformat(e["timestamp"]).astimezone(LOCAL_TZ)
            remaining = e["duration"]
            while remaining > 0:
                hour = dt.hour
                next_hour = dt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                secs_this_hour = min(remaining, (next_hour - dt).total_seconds())
                hours[hour] += secs_this_hour
                remaining -= secs_this_hour
                dt = next_hour
        except (ValueError, TypeError):
            continue
    return {h: int(s) for h, s in hours.items()}


# === CLI test ===
if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    target = date.today()
    if len(sys.argv) > 1:
        target = date.fromisoformat(sys.argv[1])

    print(f"=== ActivityWatch Data ({target}) ===\n")

    if not is_available():
        print("[ERROR] ActivityWatch API not reachable at localhost:5600")
        sys.exit(1)

    print("[OK] API connected\n")

    active, idle = get_active_time(target)
    total = active + idle
    print(f"Active: {int(active) // 3600}h {(int(active) % 3600) // 60}m")
    print(f"Idle:   {int(idle) // 3600}h {(int(idle) % 3600) // 60}m")
    if total > 0:
        print(f"Rate:   {active / total * 100:.0f}%")
    print()

    apps = get_app_usage(target)
    total_app = sum(apps.values())
    if apps:
        print(f"--- App Usage (total {total_app // 3600}h {(total_app % 3600) // 60}m) ---")
        for app, dur in sorted(apps.items(), key=lambda x: -x[1])[:15]:
            if dur < 60:
                continue
            h, m = dur // 3600, (dur % 3600) // 60
            pct = dur / total_app * 100 if total_app > 0 else 0
            print(f"  {app:35s} {h:2d}h {m:02d}m ({pct:4.1f}%)")
    else:
        print("No app data found for this date.")
