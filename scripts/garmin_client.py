"""
Garmin Connect Client - Fetch daily health data from Garmin Connect

Used by daily_report.py as a data source.

Supports: steps/heart rate/stress/Body Battery/sleep/respiration/SpO2/HRV/VO2Max

直接运行可测试：
  python garmin_client.py              # 今天
  python garmin_client.py 2026-03-19   # 指定日期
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

# Credentials from env vars or config
GARMIN_EMAIL = os.environ.get("GARMIN_EMAIL", _CFG.get("garmin_email", ""))
GARMIN_PASSWORD = os.environ.get("GARMIN_PASSWORD", _CFG.get("garmin_password", ""))
IS_CN = _CFG.get("garmin_is_cn", False)

_api = None
_login_failed = False


def _get_api():
    """Lazy login, reuse session. Won't retry after a failed login in the same process."""
    global _api, _login_failed
    if _api is None and not _login_failed:
        try:
            from garminconnect import Garmin
            _api = Garmin(email=GARMIN_EMAIL, password=GARMIN_PASSWORD, is_cn=IS_CN)
            _api.login()
        except Exception:
            _api = None
            _login_failed = True
    return _api


def is_available():
    """Check if Garmin Connect is reachable."""
    return _get_api() is not None


def _safe_get(data, *keys, default=None):
    """Safely traverse nested dict."""
    for k in keys:
        if isinstance(data, dict):
            data = data.get(k)
        else:
            return default
    return data if data is not None else default


def get_health_data(target_date):
    """Fetch all available health data for a given date.

    Returns dict with keys: steps, heart_rate, stress, body_battery,
    sleep, respiration, spo2, hrv, vo2max. Each key is a dict or None.
    """
    api = _get_api()
    if not api:
        return None

    ds = target_date.isoformat()
    result = {}

    # 1. Daily Stats (步数/卡路里/距离)
    try:
        stats = api.get_stats(ds)
        result["steps"] = {
            "total": stats.get("totalSteps", 0),
            "distance_km": round((stats.get("totalDistanceMeters", 0) or 0) / 1000, 2),
            "calories_total": stats.get("totalKilocalories", 0),
            "calories_active": stats.get("activeKilocalories", 0),
            "active_min": (stats.get("highlyActiveSeconds", 0) or 0) // 60
                          + (stats.get("activeSeconds", 0) or 0) // 60,
            "sedentary_min": (stats.get("sedentarySeconds", 0) or 0) // 60,
        }
    except Exception:
        result["steps"] = None

    # 2. Heart Rate
    try:
        hr = api.get_heart_rates(ds)
        result["heart_rate"] = {
            "resting": hr.get("restingHeartRate"),
            "min": hr.get("minHeartRate"),
            "max": hr.get("maxHeartRate"),
            "avg_7day_resting": hr.get("lastSevenDaysAvgRestingHeartRate"),
        }
    except Exception:
        result["heart_rate"] = None

    # 3. Stress + 4. Body Battery (单次 API 调用)
    try:
        stress = api.get_stress_data(ds)
        result["stress"] = {
            "avg": stress.get("avgStressLevel"),
            "max": stress.get("maxStressLevel"),
        }
        # Body Battery 从同一个 stress response 中提取
        bb_values = stress.get("bodyBatteryValuesArray", [])
        if bb_values:
            levels = [v[2] for v in bb_values if len(v) > 2 and isinstance(v[2], (int, float)) and v[2] is not None]
            if levels:
                result["body_battery"] = {
                    "max": max(levels),
                    "min": min(levels),
                    "start": levels[0],
                    "end": levels[-1],
                }
            else:
                result["body_battery"] = None
        else:
            result["body_battery"] = None
    except Exception:
        result["stress"] = None
        result["body_battery"] = None

    # 5. Sleep
    try:
        sleep = api.get_sleep_data(ds)
        sd = sleep.get("dailySleepDTO", {})
        sleep_sec = sd.get("sleepTimeSeconds", 0) or 0
        result["sleep"] = {
            "duration_min": sleep_sec // 60,
            "deep_min": (sd.get("deepSleepSeconds", 0) or 0) // 60,
            "light_min": (sd.get("lightSleepSeconds", 0) or 0) // 60,
            "rem_min": (sd.get("remSleepSeconds", 0) or 0) // 60,
            "awake_min": (sd.get("awakeSleepSeconds", 0) or 0) // 60,
            "score": _safe_get(sd, "sleepScores", "overall", "value"),
        }
    except Exception:
        result["sleep"] = None

    # 6. Respiration
    try:
        resp = api.get_respiration_data(ds)
        result["respiration"] = {
            "avg_waking": resp.get("avgWakingRespirationValue"),
            "avg_sleep": resp.get("avgSleepRespirationValue"),
            "lowest": resp.get("lowestRespirationValue"),
            "highest": resp.get("highestRespirationValue"),
        }
    except Exception:
        result["respiration"] = None

    # 7. SpO2 (sleep oximetry)
    try:
        spo2 = api.get_spo2_data(ds)
        avg = spo2.get("averageSpO2") or spo2.get("avgSleepSpO2")
        lowest = spo2.get("lowestSpO2")
        if avg or lowest:
            result["spo2"] = {"avg": avg, "lowest": lowest}
        else:
            result["spo2"] = None
    except Exception:
        result["spo2"] = None

    # 8. HRV (睡眠期间)
    try:
        hrv = api.get_hrv_data(ds)
        hrv_summary = hrv.get("hrvSummary") if hrv else None
        if hrv_summary and hrv_summary.get("lastNightAvg"):
            result["hrv"] = {
                "night_avg": hrv_summary.get("lastNightAvg"),
                "status": hrv_summary.get("status"),
                "baseline_low": _safe_get(hrv_summary, "baseline", "lowUpper"),
                "baseline_balanced": _safe_get(hrv_summary, "baseline", "balancedLow"),
            }
        else:
            result["hrv"] = None
    except Exception:
        result["hrv"] = None

    # 9. VO2Max / Training Status
    try:
        ts = api.get_training_status(ds)
        vo2 = _safe_get(ts, "mostRecentVO2Max", "generic", "vo2MaxValue")
        result["vo2max"] = vo2
    except Exception:
        result["vo2max"] = None

    # 10. Activities (运动记录)
    try:
        activities = api.get_activities_by_date(ds, ds)
        if activities:
            result["activities"] = []
            for a in activities:
                act = {
                    "name": a.get("activityName", ""),
                    "type": _safe_get(a, "activityType", "typeKey", default="unknown"),
                    "duration_min": int(a.get("duration", 0)) // 60,
                    "distance_km": round((a.get("distance", 0) or 0) / 1000, 2),
                    "calories": int(a.get("calories", 0) or 0),
                    "avg_hr": a.get("averageHR"),
                    "max_hr": a.get("maxHR"),
                    "start_time": a.get("startTimeLocal", ""),
                }
                result["activities"].append(act)
        else:
            result["activities"] = []
    except Exception:
        result["activities"] = []

    return result


def get_sleep_timing(target_date):
    """Get sleep start/end times as HH:MM strings.

    Returns {sleep_start: "23:45", sleep_end: "07:30"} or None.
    """
    api = _get_api()
    if not api:
        return None
    ds = target_date.isoformat()
    try:
        sleep = api.get_sleep_data(ds)
        sd = sleep.get("dailySleepDTO", {})
        start_ms = sd.get("sleepStartTimestampGMT")
        end_ms = sd.get("sleepEndTimestampGMT")
        if start_ms and end_ms:
            start_dt = datetime.fromtimestamp(start_ms / 1000)
            end_dt = datetime.fromtimestamp(end_ms / 1000)
            return {
                "sleep_start": start_dt.strftime("%H:%M"),
                "sleep_end": end_dt.strftime("%H:%M"),
            }
    except Exception:
        pass
    return None


def render_text(data):
    """Render Garmin data as human-readable text block."""
    if not data:
        return "  Garmin: unavailable"

    lines = ["  Garmin Health"]
    lines.append("  " + "-" * 42)

    # Steps
    s = data.get("steps")
    if s:
        lines.append(f"  Steps     {s['total']:>6,}  |  Distance  {s['distance_km']:.1f} km")
        lines.append(f"  Calories  {s['calories_total']:>6,.0f}  |  Active    {s['active_min']} min  |  Sedentary {s['sedentary_min']} min")

    # Heart Rate
    hr = data.get("heart_rate")
    if hr:
        lines.append(f"  HR        rest {hr['resting']}  |  min {hr['min']}  |  max {hr['max']}  (7d avg: {hr['avg_7day_resting']})")

    # Stress
    st = data.get("stress")
    if st:
        lines.append(f"  Stress    avg {st['avg']}  |  max {st['max']}")

    # Body Battery
    bb = data.get("body_battery")
    if bb:
        lines.append(f"  Battery   {bb['start']} -> {bb['end']}  |  max {bb['max']}  |  min {bb['min']}")

    # Sleep
    sl = data.get("sleep")
    if sl and sl["duration_min"] > 0:
        h, m = sl["duration_min"] // 60, sl["duration_min"] % 60
        score_str = f"  score {sl['score']}" if sl.get("score") else ""
        lines.append(f"  Sleep     {h}h{m:02d}m  |  deep {sl['deep_min']}m  light {sl['light_min']}m  REM {sl['rem_min']}m  awake {sl['awake_min']}m{score_str}")

    # Respiration
    rp = data.get("respiration")
    if rp:
        lines.append(f"  Resp      waking {rp['avg_waking']}  |  sleep {rp['avg_sleep']}  |  range {rp['lowest']}-{rp['highest']} /min")

    # SpO2
    sp = data.get("spo2")
    if sp:
        lines.append(f"  SpO2      avg {sp['avg']}%  |  lowest {sp['lowest']}%")

    # HRV
    hv = data.get("hrv")
    if hv:
        lines.append(f"  HRV       night avg {hv['night_avg']} ms  |  status: {hv['status']}")

    # VO2Max
    vo2 = data.get("vo2max")
    if vo2:
        lines.append(f"  VO2Max    {vo2}")

    # Activities
    acts = data.get("activities", [])
    if acts:
        lines.append("")
        lines.append("  Activities")
        lines.append("  " + "-" * 42)
        for a in acts:
            hr_str = ""
            if a.get("avg_hr"):
                hr_str = f"  HR avg {a['avg_hr']} / max {a['max_hr']}"
            dist_str = f"  {a['distance_km']:.1f}km" if a['distance_km'] > 0 else ""
            lines.append(f"  {a['start_time'][:16]}  {a['name']} ({a['type']})")
            lines.append(f"    {a['duration_min']}min{dist_str}  {a['calories']}cal{hr_str}")

    lines.append("")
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

    print(f"Fetching Garmin data for {target}...")
    data = get_health_data(target)

    if as_json:
        print(json.dumps(data, ensure_ascii=True, indent=2, default=str))
    else:
        print(render_text(data))
