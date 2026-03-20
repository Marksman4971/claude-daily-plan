"""
Claude Code Session Client - 从 JSONL 会话文件提取当天工作摘要

提取每个会话的标题和关键用户消息，用于日记生成。

直接运行可测试：
  python cc_client.py              # 今天的会话
  python cc_client.py 2026-03-14   # 指定日期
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

PROJECTS_DIR = os.path.expanduser(_CFG.get("cc_projects_dir", "~/.claude/projects"))


def _get_session_files_for_date(target_date):
    """Find all JSONL session files modified within target_date's window.

    Day boundary: 04:00 ~ next day 04:00 (user works past midnight).
    """
    from datetime import timedelta
    day_start = datetime(target_date.year, target_date.month, target_date.day, 4, 0, 0)
    day_end = day_start + timedelta(days=1)
    results = []

    for proj in os.listdir(PROJECTS_DIR):
        proj_path = os.path.join(PROJECTS_DIR, proj)
        if not os.path.isdir(proj_path):
            continue
        for f in os.listdir(proj_path):
            if not f.endswith(".jsonl"):
                continue
            fp = os.path.join(proj_path, f)
            mtime = os.path.getmtime(fp)
            mdt = datetime.fromtimestamp(mtime)
            if not (day_start <= mdt < day_end):
                continue
            results.append({
                "path": fp,
                "project": proj,
                "session_id": f.replace(".jsonl", ""),
                "size_kb": os.path.getsize(fp) // 1024,
            })

    return results


def _parse_session(filepath):
    """Parse a session JSONL file, extract title and user message summaries."""
    title = None
    user_messages = []
    assistant_tools = []
    msg_count = 0

    with open(filepath, "r", encoding="utf-8") as fh:
        for line in fh:
            try:
                d = json.loads(line.strip())
            except Exception:
                continue

            # Get custom title
            if d.get("type") == "custom-title":
                title = d.get("customTitle", title)

            # Count user messages and extract content
            # JSONL format: type='user' (not role='user'), content in message.content
            if d.get("type") == "user":
                msg = d.get("message", {})
                if isinstance(msg, dict):
                    content = msg.get("content", "")
                else:
                    content = str(msg)
                if isinstance(content, list):
                    texts = [
                        c.get("text", "")
                        for c in content
                        if isinstance(c, dict) and c.get("type") == "text"
                    ]
                    content = " ".join(texts)
                # Filter out system/hook messages and very short ones
                # Skip XML-like system injections (e.g. <system-reminder>) but allow user text starting with <
                if content and len(content) > 10 and not content.startswith("<system") and not content.startswith("<command"):
                    user_messages.append(content[:120])
                    msg_count += 1

            # Track tools used
            if d.get("type") == "assistant":
                msg = d.get("message", {})
                if isinstance(msg, dict):
                    content = msg.get("content", [])
                    if isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "tool_use":
                                tool = block.get("name", "")
                                if tool and tool not in assistant_tools:
                                    assistant_tools.append(tool)

    return {
        "title": title,
        "msg_count": msg_count,
        "user_messages": user_messages[:10],  # Keep first 10 for summary
        "tools_used": assistant_tools[:10],
    }


def _auto_title(user_messages, project):
    """Generate a short title (<=7 chars) from user messages."""
    if not user_messages:
        return project.split("--")[-1][:7] if project else "misc"
    # Take first 8 messages for broader context
    combined = " ".join(user_messages[:8])
    # Remove common prefixes and noise
    for prefix in ("/daily", "/sr", "/rag", "/paper", "请", "帮我", "你", "我们", "现在", "然后",
                    "可以", "写个", "新会话", "直接", "一下", "这个", "什么", "怎么", "如何", "能不能"):
        combined = combined.replace(prefix, " ")
    import re
    # Chinese phrases (2-4 chars)
    cn = re.findall(r'[\u4e00-\u9fff]{2,4}', combined)
    # English words (3+ chars, not common stopwords)
    en = [w for w in re.findall(r'[a-zA-Z_]{3,}', combined)
          if w.lower() not in ('the', 'this', 'that', 'and', 'for', 'with', 'not', 'can', 'you', 'are',
                               'have', 'has', 'was', 'were', 'been', 'will', 'would', 'could', 'should')]
    # Deduplicate preserving order
    seen = set()
    unique_cn = []
    for w in cn:
        if w not in seen:
            seen.add(w)
            unique_cn.append(w)
    unique_en = []
    for w in en:
        wl = w.lower()
        if wl not in seen:
            seen.add(wl)
            unique_en.append(w)
    # Build title: max 8 display-width chars (CJK=2, ASCII=1)
    def _display_width(s):
        return sum(2 if '\u4e00' <= c <= '\u9fff' else 1 for c in s)
    parts = []
    width = 0
    for w in (unique_cn[:3] + unique_en[:2]):
        ww = _display_width(w)
        if width + ww > 16:
            break
        parts.append(w)
        width += ww
    if parts:
        return " ".join(parts)
    # Fallback: truncate first message to ~8 CJK chars
    msg = user_messages[0]
    result = ""
    w = 0
    for c in msg:
        cw = 2 if '\u4e00' <= c <= '\u9fff' else 1
        if w + cw > 16:
            break
        result += c
        w += cw
    return result.strip()


def get_sessions(target_date):
    """Get all Claude Code sessions for a date.

    Returns list of dicts:
      {title, session_id, project, size_kb, msg_count, user_messages[], tools_used[]}
    Sorted by size (largest = most active first).
    """
    files = _get_session_files_for_date(target_date)
    sessions = []

    for f in files:
        parsed = _parse_session(f["path"])
        # Skip tiny/empty sessions
        if parsed["msg_count"] < 1 and f["size_kb"] < 5:
            continue
        # 标题：优先 custom-title，否则自动从消息内容提取
        if parsed["title"]:
            title = parsed["title"]
            needs_title = False
        else:
            title = _auto_title(parsed["user_messages"], f["project"])
            needs_title = True

        sessions.append({
            "title": title,
            "needs_title": needs_title,
            "session_id": f["session_id"],
            "project": f["project"],
            "size_kb": f["size_kb"],
            "msg_count": parsed["msg_count"],
            "user_messages": parsed["user_messages"],
            "tools_used": parsed["tools_used"],
        })

    return sorted(sessions, key=lambda x: -x["size_kb"])


def get_summary(target_date):
    """Get a concise text summary of today's Claude Code activity."""
    sessions = get_sessions(target_date)
    if not sessions:
        return "No Claude Code sessions today."

    total_msgs = sum(s["msg_count"] for s in sessions)
    total_size = sum(s["size_kb"] for s in sessions)
    lines = [
        f"Sessions: {len(sessions)} | Messages: {total_msgs} | Data: {total_size}KB",
    ]
    for s in sessions:
        if s["size_kb"] < 5:
            continue
        title = s["title"]
        msgs = s["msg_count"]
        size = s["size_kb"]
        # First user message as topic hint
        hint = ""
        if s["user_messages"]:
            hint = f" — {s['user_messages'][0][:60]}"
        lines.append(f"  [{title}] {msgs}msg {size}KB{hint}")

    return "\n".join(lines)


# === CLI test ===
if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    target = date.today()
    if len(sys.argv) > 1:
        target = date.fromisoformat(sys.argv[1])

    print(f"=== Claude Code Sessions ({target}) ===\n")
    print(get_summary(target))
    print()

    sessions = get_sessions(target)
    for s in sessions:
        if s["size_kb"] < 5:
            continue
        print(f"--- {s['title']} ({s['size_kb']}KB, {s['msg_count']}msgs) ---")
        for msg in s["user_messages"][:5]:
            print(f"  > {msg}")
        if s["tools_used"]:
            print(f"  Tools: {', '.join(s['tools_used'][:8])}")
        print()
