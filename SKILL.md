---
name: daily-plan
description: >
  Daily plan management: view schedule, manage tasks, background notifications (Windows Toast + ntfy mobile push), execution logs, and diary generation with rich HTML visualizations.
  Trigger: /daily, schedule, what to do today, diary.
user-invocable: true
---

# Daily Plan - Daily Schedule & Diary System

Manage daily schedules, background Windows Toast + ntfy mobile push reminders, record daily execution, and generate rich HTML diary entries with Chart.js visualizations.

> **Trigger words**: /daily, /plan
> **Natural triggers**: today's schedule, what's next, remind me, diary...

---

## Usage

```
/daily              # Show today's schedule + current/next task
/daily start        # Start background reminder daemon (Toast + ntfy dual push)
/daily stop         # Stop background reminder
/daily status       # Check reminder process status
/daily edit         # Edit schedule (interactive)
/daily test         # Send a test notification
/daily review       # View this week's execution stats
/daily weekly       # Generate this week's weekly report (health + work trends)
```

---

## Execution Steps

### /daily (no args) -- Show Schedule

```bash
python "SKILL_DIR/scripts/show.py"
```

Outputs full schedule table, marking current task (>>>) and past tasks (.).

### /daily start -- Start Background Reminder

```bash
python "SKILL_DIR/scripts/daemon.py" start
```

Starts background daemon (pythonw windowless), checks schedule.json every minute.
- Pre-reminder 5 minutes before + on-time reminder per task
- Courses have independent lead times (configurable)
- Windows Toast + ntfy mobile push dual channel
- Auto-resets notification state daily

### /daily stop / status

```bash
python "SKILL_DIR/scripts/daemon.py" stop|status
```

### /daily edit -- Edit Schedule `[constraint: procedural]`

Read `SKILL_DIR/schedule.json`, let user describe changes, edit JSON directly.
**Required output**: After editing, show change summary (which day/block changed, before/after). No summary = unconfirmed change.

### /daily test -- Test Notifications

```bash
python "SKILL_DIR/scripts/reminder.py" --test
```

### /daily review -- Weekly Stats

Read `SKILL_DIR/progress.json`, compute this week's:
- Health task (exercise/walk/nap) execution rate
- Daily work highlights
- Skip/postpone reason summary
- Brief suggestions

---

## Logging (Natural Triggers)

User's casual execution feedback is **auto-recorded** to `SKILL_DIR/progress.json`:

| User says | Record |
|-----------|--------|
| "Just finished my walk" | status: done |
| "Didn't exercise today" | status: skipped |
| "Postponed walk, waiting for dinner" | status: late, note: waiting for dinner |
| "Took a nap" | status: done |

Each record:
```json
{"time": "actual_time", "task": "task_name", "status": "done|skipped|late", "note": "reason"}
```

status values:
- `done` -- completed on time or slightly late
- `late` -- noticeably postponed but completed
- `skipped` -- did not do today
- `pending` -- not yet time / not done yet
- `unknown` -- no feedback

---

## Diary Writing (/daily diary)

**Trigger**: `/daily diary` or "help me write today's diary"

**Diary path**: Configured in `config.json` -> `diary_dir`, structure: `YYYY-MM/YYYY-MM-DD.md`

**Two modes**:

- **Manual mode** (`/daily diary`): collect data -> ask questions -> generate diary
- **Auto mode** (`/daily diary --auto` or scheduled trigger): collect data -> **skip questions** -> pure data-driven diary
  - Habits show "not recorded today"
  - Today's output inferred from CC session titles
  - Reflection / Good Night generated purely from data

**Scheduled trigger**: Windows Task Scheduler, daily at 08:00 (writes **yesterday's** diary).
- Launcher script: `scripts/diary-launcher.bat`
- **Fallback logic**: If yesterday's diary already exists (manually written) -> skip
- If not -> auto mode generates yesterday's diary

**Writing flow**:
1. **Check if diary exists** `[constraint: boundary]`: Check diary path. If exists, skip. **Never overwrite existing diary**
2. **Run daily_report.py** `[constraint: procedural]`: Four-source auto integration (AW + Claude Code + progress.json + Garmin). **Gate: script must actually execute and return data; if no data sources available, inform user of degradation**
   ```bash
   python "SKILL_DIR/scripts/daily_report.py"
   ```
3. **Determine mode**:
   - `--auto` -> skip to Step 5 (generate directly)
   - Manual -> enter Q&A phase (Step 4)
4. **Show report summary** to user, then enter **Q&A phase**:

### Q&A Phase (Manual Mode Only)

Show key data summary (screen time, top3 apps, CC sessions, Garmin health data), then ask **all at once** (not one by one, skip with empty):

```
Diary supplement (answer what you can, say "just write" to skip all):

1. What were you mainly working on today? (Data shows XX, correct? Or something else?)
2. Anything you want to note down? (Say "none" if nothing)
3. How do you feel overall today? (A word or two, skip if you want)
```

**Q&A principles**:
- Health habits **no longer asked** -- all inferred from Garmin data (steps>3000=walk, activity>30min=exercise)
- Q1 includes data inference, user just confirms/corrects
- User says "just write/none/skip" -> all auto-processed
- **Only one round of questions**, no back-and-forth

5. **Generate diary by template**: `templates/diary_template.md`
6. **Read Good Night rules**: `references/good-night-rules.md`, generate good-night message
7. **Generate HTML diary** `[constraint: procedural]`:
   1. Prepare context JSON (LLM-generated content), save to temp file
   2. Call render script:
      ```bash
      python "SKILL_DIR/scripts/render_diary_html.py" <YYYY-MM-DD> <context.json>
      ```
   3. Script auto: collects daily_report data + fetches 5-day Garmin trends + fills `templates/diary_template.html` -> outputs HTML
   4. Also saves md version (with frontmatter for data queries) to same directory
   5. **Required output**: HTML file must be written to disk

   **context.json structure** (LLM fills):
   ```json
   {
     "title": "Diary title",
     "oneliner": "One-line summary",
     "tags": ["tool/xxx", "research/xxx"],
     "task_groups": [{"label": "Group name", "color": "amber|accent|purple|green|cyan|red|rose",
                      "items": [{"done": true, "text": "Task description"}]}],
     "outputs": [{"tag": "Label", "color": "amber", "desc": "Output description"}],
     "rest_fun": "Rest/fun description",
     "work_mode": "CC work mode description",
     "reflection_well": "What went well",
     "reflection_better": "What could be better",
     "reflection_tomorrow": "Tomorrow plan",
     "goodnight": "Good night message (separate paragraphs with blank lines)"
   }
   ```
   **Auto data** (collected by script, not in context): screen time, active rate, Garmin health metrics, sleep composition, 5-day trend charts, Deep Work distribution, Timeline, CC session stats, health warnings

### Data Sources (4)

| Source | Script | Provides |
|--------|--------|----------|
| ActivityWatch | `aw_client.py` | Active/idle, window tracking, categorized time (Work/Media/Comms), Active/Away |
| Claude Code | `cc_client.py` | Session titles, message counts |
| progress.json | direct read | Health habit records |
| Garmin Connect | `garmin_client.py` | HR/sleep/stress/Body Battery/steps/respiration/SpO2/HRV/VO2Max |

- **Integration strategy**: AW is sole screen data source (window tracking + categories + idle detection), CC provides work content, Garmin provides body data
- Any data source unavailable -> auto degrade, no interruption
- **Garmin credentials**: via environment variables `GARMIN_EMAIL` and `GARMIN_PASSWORD`, or `config.json`

### Diary Template Rules
- **No subjective scoring** (mood/energy/focus etc.)
- **Nested tags**: `type/project` (e.g. `research/paper-revision`, `tool/diary-system`)
- **Body**: Auto-fill body data table from Garmin (sleep/HR/stress/Battery/steps/sedentary) + details
- **Activity**: Show exercise records when available (type/duration/distance/calories/HR), "No exercise recorded today" when none
- **Outputs vs CC Activity**: Outputs show conclusions, CC table only shows session name + msg count (no duplication)
- **CC session title generation**: Sessions without custom-title need a 2-6 word summary inferred from `user_messages` content
- **HTML charts**: Sleep Composition stacked bar, HR & Stress dual-Y line, Deep Work donut, CC Sessions donut, Timeline colored blocks (all Chart.js rendered)
- **What could be better**: Max 2 items, give understanding not advice
- **Work Window**: Must reference daily_report's `Work Window` data (e.g. `07:23 -- 23:04`), never fabricate. If no data, don't mention specific times
- **Tomorrow**: Max 2 action items for tomorrow
- **Good Night**: Follow `references/good-night-rules.md`. **Minimum 700 words, no upper limit** -- write fully, don't cut short

### frontmatter numeric fields (for Dataview queries)
```yaml
screen_min: 603      # Total screen minutes
active_min: 389      # Active minutes
cc_sessions: 13      # Claude Code session count
cc_messages: 472     # Total messages
sleep_min: 431       # Sleep minutes (Garmin)
steps: 5389          # Steps (Garmin)
resting_hr: 56       # Resting heart rate (Garmin)
stress_avg: 49       # Stress average (Garmin)
battery_max: 82      # Body Battery max (Garmin)
```

---

## Weekly Report (/daily weekly)

**Trigger**: `/daily weekly` or "write weekly report"

**Path**: Configured in `config.json` -> `weekly_dir`, structure: `YYYY-WNN.html`

**Writing flow**:
1. **Run weekly_report.py**: Collect 7-day Garmin + diary data
2. **Use HTML template** to generate visual weekly report
3. **Save**: HTML + md (with frontmatter)

**Weekly focus**: Health > Work, charts primary, text complementary

## Monthly Report (/daily monthly)

**Trigger**: `/daily monthly` or "write monthly report"

**Path**: Configured in `config.json` -> `monthly_dir`, structure: `YYYY-MM.html`

**Writing flow**:
1. Collect all diary frontmatter + Garmin data for the month
2. **Use HTML template** to generate 30-day trend overview
3. **Save**: HTML + md

**Monthly content**: 30-day health trends (sleep/HR/stress/steps) + work trends + monthly score + 3-5 sentence review

---

## Daily Review (SessionStart Trigger)

At each day's **first session**, check progress.json:
1. If yesterday has unmarked tasks, ask user about yesterday's execution
2. Show today's schedule + weekly cumulative execution rate
3. If task skipped multiple consecutive days, gently remind

---

## File Structure

```
daily-plan/
  SKILL.md              # This file
  config.json           # User configuration (gitignored)
  config.example.json   # Configuration template
  schedule.json         # Schedule config (gitignored, by-weekday)
  schedule.example.json # Schedule template
  progress.json         # Execution log (gitignored, by-date)
  templates/
    diary_template.md     # Diary Markdown template
    diary_template.html   # Diary HTML visualization template (Mustache syntax)
    dashboard_template.html # Multi-day dashboard template
    weekly_template.md    # Weekly report template
  references/
    good-night-rules.md   # Good Night message generation rules
  scripts/
    aw_client.py        # ActivityWatch API client
    cc_client.py        # Claude Code JSONL session extraction
    garmin_client.py    # Garmin Connect health data client
    daily_report.py     # Four-source integration report (diary main entry)
    render_diary_html.py # HTML diary renderer (Mustache template + auto data collection)
    render_dashboard.py # Multi-day dashboard renderer
    weekly_report.py    # Weekly report data collection (7-day aggregate)
    reminder.py         # Toast + ntfy notification daemon
    show.py             # Schedule display
    daemon.py           # Process management
    checkin.py          # SessionStart check-in
    schedule_utils.py   # Shared schedule utilities
    diary-launcher.py   # Auto diary scheduled task launcher
    diary-launcher.bat  # Windows batch launcher
```

---

## Technical Details

- Python: configured in `config.json` -> `python_path` (default: `python`)
- ntfy channel: configured in `config.json` -> `ntfy_url` (self-hosted or ntfy.sh)
- Auto-start: startup folder shortcut -> pythonw reminder.py
- schedule.json changes take effect immediately (reloaded every minute)
- Course week calculation uses `semester_start` field in schedule.json
