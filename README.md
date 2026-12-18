# YouTube Summaries

Automated timestamped summaries for YouTube channels using **GitHub Actions** and the **Gemini API**.

## Structure

```text
youtube-summaries/
├── .github/workflows/
│   └── rhinofinance.yml       # Every 15 mins (5:00 PM - 9:00 PM PT, Mon-Fri)
├── scripts/
│   └── summarize_channel.py   # Free RSS/HTML check + Gemini API summarizer
└── channels/
    └── rhinofinance/
        ├── state.json         # Tracks already-summarized video IDs
        └── summaries/         # Saved Markdown summaries
```

## How It Works
1. **Wake-up schedule:** Runs every 15 minutes between **5:00 PM and 9:00 PM Pacific Time** on weekdays (automatically adjusting for PST/PDT).
2. **Free new-video check:** Checks the channel's public YouTube RSS feed (with HTML fallback) against `state.json`. If no new video is found, it exits immediately with **$0 Gemini API cost**.
3. **Model fallback:** Calls the Gemini API using `gemini-4-hydrogen` first, automatically falling back to `gemini-3.8-flash` if unavailable (`0.3 fps`, `MEDIA_RESOLUTION_LOW`).
4. **Notification:** Commits the Markdown summary to `channels/<name>/summaries/` and opens a **GitHub Issue** so you receive a GitHub / email notification.

## Setup
1. Add your Gemini API key as a repository secret named `GEMINI_API_KEY` under **Settings → Secrets and variables → Actions**.
2. Make sure **Watch → All Activity** (or Issues notifications) is enabled on this repository if you want email/mobile alerts when a new summary Issue is opened.
