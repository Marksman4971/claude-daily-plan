# Claude Daily Plan -- AI-Powered Personal Diary System

A Claude Code skill that automatically generates rich HTML diaries by combining data from [ActivityWatch](https://activitywatch.net/) (screen time), [Garmin Connect](https://connect.garmin.com/) (health metrics), and Claude Code sessions (AI work activity). Features interactive dashboards, health trend charts, and AI-written personalized reflections.

## Features

- **Automated Data Collection** -- Pulls from 4 data sources (ActivityWatch, Claude Code, Garmin Connect, progress.json) with graceful degradation when any source is unavailable
- **Rich HTML Diaries** -- Beautiful dark-theme diary pages with Chart.js visualizations: sleep composition, HR/stress trends, deep work donut charts, app usage timeline
- **Interactive Dashboard** -- Multi-day overview with period-over-period comparison, correlations, heatmaps, goal achievement rings, and radar charts
- **Health Monitoring** -- Garmin integration tracks sleep, heart rate, stress, Body Battery, steps, respiration, SpO2, HRV, and VO2Max with automatic health warnings
- **Smart Reminders** -- Background daemon with Windows Toast + ntfy mobile push notifications, supporting schedule blocks and course reminders with week-based scheduling
- **AI Bedtime Reflections** -- Psychology-informed personalized Good Night messages that cross-reference work data with health metrics
- **Weekly Reports** -- 7-day aggregated health and productivity trends
- **Session Check-in** -- Automatic review of yesterday's unfinished tasks and weekly health habit tracking

## Prerequisites

- **Python 3.10+** with packages: `garminconnect`, `winotify` (optional, for Toast notifications), `requests` (optional, for ntfy push)
- **ActivityWatch** running locally (default `localhost:5600`)
- **Claude Code** CLI installed
- **Garmin Connect account** (optional, for health data)

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/your-username/claude-daily-plan.git

# 2. Copy to Claude Code skills directory
cp -r claude-daily-plan ~/.claude/skills/daily-plan

# 3. Create your config
cd ~/.claude/skills/daily-plan
cp config.example.json config.json
# Edit config.json with your settings

# 4. Create your schedule
cp schedule.example.json schedule.json
# Edit schedule.json with your daily blocks

# 5. Install Python dependencies
pip install garminconnect winotify requests
```

## Configuration

### config.json

Copy `config.example.json` to `config.json` and customize:

| Key | Description | Default |
|-----|-------------|---------|
| `python_path` | Path to Python executable | `"python"` |
| `diary_dir` | Directory for daily diary files | `"~/Documents/diary/daily"` |
| `dashboard_path` | Path for dashboard HTML output | `"~/Documents/diary/dashboard.html"` |
| `ntfy_url` | ntfy server URL for mobile push | `""` (disabled) |
| `aw_hostname` | ActivityWatch hostname (check AW settings) | `"your-hostname"` |
| `cc_projects_dir` | Claude Code projects directory | `"~/.claude/projects"` |
| `garmin_is_cn` | Use Garmin China server | `false` |
| `timezone_offset_hours` | UTC offset for your timezone | `8` |

### Garmin Credentials

Set via environment variables (recommended) or config.json:

```bash
export GARMIN_EMAIL="your-email@example.com"
export GARMIN_PASSWORD="your-password"
```

## Usage

```
/daily              # Show today's schedule + current/next task
/daily start        # Start background reminder daemon
/daily stop         # Stop background reminder
/daily status       # Check if reminder is running
/daily edit         # Interactively edit schedule
/daily test         # Send test notification
/daily diary        # Generate today's diary (manual mode with Q&A)
/daily diary --auto # Generate diary automatically (no Q&A)
/daily review       # Weekly execution statistics
/daily weekly       # Generate weekly health + work report
```

## Data Sources

```
+------------------+     +------------------+     +------------------+
| ActivityWatch    |     | Claude Code      |     | Garmin Connect   |
| (Screen Time)    |     | (AI Sessions)    |     | (Health Metrics) |
+--------+---------+     +--------+---------+     +--------+---------+
         |                         |                         |
         v                         v                         v
    +-----------+            +-----------+            +-----------+
    | aw_client |            | cc_client |            |garmin_client|
    +-----------+            +-----------+            +-----------+
         |                         |                         |
         +------------+------------+------------+------------+
                      |                         |
                      v                         v
              +---------------+         +---------------+
              | daily_report  |         | progress.json |
              +-------+-------+         +-------+-------+
                      |                         |
                      +------------+------------+
                                   |
                      +------------+------------+
                      |                         |
                      v                         v
             +------------------+      +------------------+
             |render_diary_html |      |render_dashboard  |
             +------------------+      +------------------+
                      |                         |
                      v                         v
              diary_YYYY-MM-DD.html    dashboard.html
```

## Architecture

- **Scripts** (`scripts/`): Python modules for data collection, rendering, and notification management
- **Templates** (`templates/`): Mustache-syntax HTML templates with Chart.js for visualization
- **References** (`references/`): AI personality rules for the Good Night bedtime reflection
- **Config** (`config.json`): User-specific paths, credentials, and preferences

## Contributing

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes
4. Push to the branch
5. Open a Pull Request

## License

This project is licensed under the MIT License -- see the [LICENSE](LICENSE) file for details.
