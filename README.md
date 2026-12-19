# YouTube Summaries

Automated timestamped summaries for YouTube channels using **GitHub Actions** and the **Gemini API**, triggered by a scheduler on a Mac mini and delivered to Discord.

## Structure

```text
youtube-summaries/
├── .github/workflows/
│   └── rhinofinance.yml       # Manual (workflow_dispatch) trigger, fired by the Mac mini
├── scripts/
│   ├── summarize_channel.py   # Free RSS/HTML check + Gemini API summarizer
│   └── notify_discord.py      # Posts the summary to Discord
└── channels/
    └── rhinofinance/
        ├── state.json         # Tracks already-summarized video IDs
        └── summaries/         # Saved Markdown summaries
```

## How It Works
1. **Trigger:** A launchd job on the Mac mini (`com.trading.youtube-trigger`, script `~/Trading/youtube-trigger/trigger.sh`) calls the GitHub API every 15 minutes, Mon-Fri 4:00-9:15 PM Pacific, to start the workflow via `workflow_dispatch` with `force_run=false`. GitHub's own cron was dropped because it delayed or skipped runs. Its log is `~/Trading/youtube-trigger/logs/trigger.log`. The script and the launchd job are kept in the private [mac-mini-setup](https://github.com/chan1cyrus2/mac-mini-setup) repo, which also restores them on a new Mac (`./install.sh`).
2. **Time window:** `summarize_channel.py` also enforces the 4:00-9:15 PM PT weekday window (PST/PDT aware). A manual run from the Actions tab defaults to `force_run=true`, which bypasses it.
3. **Free new-video check:** Checks the channel's public YouTube RSS feed (with HTML fallback) against `state.json`. If no new video is found, it exits immediately with **$0 Gemini API cost**.
4. **Model fallback:** Calls Gemini with `gemini-4-hydrogen`, then falls back to `gemini-3.8-flash`, `gemini-3.5-flash` and `gemini-3.5-flash-lite` (`0.3 fps`, `MEDIA_RESOLUTION_LOW`, 180 s timeout).
5. **Output:** Commits the Markdown summary and updated state to `channels/<name>/` and posts the summary to Discord.

## Setup
1. Repository secrets (**Settings → Secrets and variables → Actions**): `GEMINI_API_KEY` and `DISCORD_WEBHOOK_YT_SUMMARY`.
2. Mac mini trigger: a fine-grained GitHub token (this repo only, **Actions: Read and write**) stored in the login Keychain under service `youtube-summaries-dispatch`. Test with `~/Trading/youtube-trigger/trigger.sh --now`.
