#!/usr/bin/env python3
"""
Check a YouTube channel for newly uploaded videos and summarize them via Gemini API.
- Zero external dependencies (Python 3.11+ stdlib only).
- Exits immediately ($0 Gemini cost) if outside the configured PT window or if no new video exists.
- Model order: gemini-4-hydrogen (default) -> gemini-3.8-flash (fallback).
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

PT_TZ = ZoneInfo("America/Los_Angeles")
DEFAULT_MODELS = ["gemini-4-hydrogen", "gemini-3.8-flash"]
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

PROMPT_TEMPLATE = """You are summarizing a Mandarin Chinese US stock market analysis YouTube video (by @RhinoFinance / 视野环球财经) into accurate, structured English.

CRITICAL ACCURACY RULES:
- Pay extreme attention to Chinese numeric units! In Mandarin, 1 亿 = 100 million ($0.1B), NOT 1 billion. Always cross-check spoken numbers with on-screen tables/charts and verify arithmetic consistency.
- Pay close attention to actual names mentioned (e.g., US officials, CEOs, companies—do NOT guess outdated names).
- Give STRICTLY chronological, NON-OVERLAPPING timestamps (MM:SS - MM:SS) matching the exact moments each new topic/stock begins, covering from 00:00 all the way to the exact end of the video.

OUTPUT FORMAT (optimized for Discord readability — keep it scannable, no walls of text):
1. Start with:
   `## Overview (MM:SS total)`
   - **Topic:** 1-line summary of what's covered
   - **Thesis:** 2–3 concise sentences on the speaker's core market view
2. Then list each topic/stock chronologically (including market recap, macro, earnings, flows, indices SPX/SPY/QQQ, and EVERY individual stock discussed):
   Leave a blank line, then use a Discord H2 header:
   `## MM:SS – MM:SS | Section Title`
   Under each header, write 2–4 short, scannable bullet points (`- **Label:** ...`), max 1–2 lines per bullet. Include exact numbers, support/resistance levels, and the speaker's takeaway. Do NOT use `###`, `####`, `---` horizontal rules, or deeply nested sub-bullets.

Stay 100% faithful to the audio and visuals in the video."""


def set_github_output(key: str, value: str) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as f:
        if "\n" in value:
            delimiter = "EOF_SUMMARY_DELIM"
            f.write(f"{key}<<{delimiter}\n{value}\n{delimiter}\n")
        else:
            f.write(f"{key}={value}\n")


def in_pacific_window(start_hour: int = 16, end_hour: int = 21) -> bool:
    now_pt = datetime.now(PT_TZ)
    # Allow Mon-Fri between 16:00 and 21:15 PT (covers 4:00 PM - 9:00 PM PT inclusive)
    if now_pt.weekday() >= 5:  # Sat=5, Sun=6
        return False
    if now_pt.hour < start_hour:
        return False
    if now_pt.hour > end_hour:
        return False
    if now_pt.hour == end_hour and now_pt.minute > 15:
        return False
    return True


def fetch_rss_videos(channel_id: str, max_age_hours: int = 36) -> list[dict]:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
    }
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    videos = []
    for entry in root.findall("atom:entry", ns):
        vid_el = entry.find("yt:videoId", ns)
        title_el = entry.find("atom:title", ns)
        pub_el = entry.find("atom:published", ns)
        if vid_el is None or title_el is None or pub_el is None:
            continue
        pub_dt = datetime.fromisoformat(pub_el.text.replace("Z", "+00:00"))
        if pub_dt >= cutoff:
            videos.append(
                {
                    "video_id": vid_el.text.strip(),
                    "title": title_el.text.strip(),
                    "published": pub_dt.isoformat(),
                    "url": f"https://www.youtube.com/watch?v={vid_el.text.strip()}",
                }
            )
    return videos


def fetch_html_videos(channel_id: str) -> list[dict]:
    """Fallback if YouTube RSS returns 503/429: parse ytInitialData from /videos."""
    url = f"https://www.youtube.com/channel/{channel_id}/videos"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        html = resp.read().decode("utf-8", errors="replace")

    m = re.search(r"var ytInitialData\s*=\s*(\{.*?\});</script>", html)
    if not m:
        raise RuntimeError("Could not locate ytInitialData on YouTube channel page")
    data = json.loads(m.group(1))

    videos = []
    tabs = (
        data.get("contents", {})
        .get("twoColumnBrowseResultsRenderer", {})
        .get("tabs", [])
    )
    for tab in tabs:
        items = (
            tab.get("tabRenderer", {})
            .get("content", {})
            .get("richGridRenderer", {})
            .get("contents", [])
        )
        for item in items[:5]:
            content = item.get("richItemRenderer", {}).get("content", {})
            vid = None
            title = ""
            pub_text = ""

            if "lockupViewModel" in content:
                lv = content["lockupViewModel"]
                vid = lv.get("contentId")
                lmeta = lv.get("metadata", {}).get("lockupMetadataViewModel", {})
                title = lmeta.get("title", {}).get("content", "").strip()
                rows = (
                    lmeta.get("metadata", {})
                    .get("contentMetadataViewModel", {})
                    .get("metadataRows", [])
                )
                parts_text = []
                for row in rows:
                    for part in row.get("metadataParts", []):
                        label = part.get("accessibilityLabel") or part.get("text", {}).get("content", "")
                        if label:
                            parts_text.append(label.lower())
                pub_text = " ".join(parts_text)
            elif "videoRenderer" in content:
                vr = content["videoRenderer"]
                vid = vr.get("videoId")
                title_runs = vr.get("title", {}).get("runs", [])
                title = "".join(r.get("text", "") for r in title_runs).strip()
                pub_text = vr.get("publishedTimeText", {}).get("simpleText", "").lower()

            if not vid or not title:
                continue
            # Only treat recent uploads (seconds/minutes/hours or <= 1 day ago) as new
            is_recent = bool(
                re.search(
                    r"\b(\d+\s*(seconds?|minutes?|hours?|secs?|mins?|hrs?|s|m|h)\s+ago|1\s+day\s+ago|1d\s+ago)\b",
                    pub_text,
                )
            )
            if is_recent or not pub_text:
                videos.append(
                    {
                        "video_id": vid,
                        "title": title,
                        "published": datetime.now(timezone.utc).isoformat(),
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                )
    return videos


def get_recent_videos(channel_id: str) -> list[dict]:
    try:
        vids = fetch_rss_videos(channel_id)
        print(f"RSS check succeeded: {len(vids)} recent video(s) found.")
        return vids
    except Exception as rss_err:
        print(f"RSS check failed ({rss_err}); trying channel /videos HTML fallback...")
        vids = fetch_html_videos(channel_id)
        print(f"HTML fallback succeeded: {len(vids)} recent video(s) found.")
        return vids


def stream_gemini_summary(video_url: str, api_key: str, model: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "file_data": {"file_uri": video_url},
                        "video_metadata": {"fps": 0.3},
                    },
                    {"text": PROMPT_TEMPLATE},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "mediaResolution": "MEDIA_RESOLUTION_LOW",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    chunks = []
    finish_reason = None
    with urllib.request.urlopen(req, timeout=180) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if not data_str or data_str == "[DONE]":
                continue
            obj = json.loads(data_str)
            for cand in obj.get("candidates", []):
                if cand.get("finishReason"):
                    finish_reason = cand["finishReason"]
                for part in cand.get("content", {}).get("parts", []):
                    if "text" in part and not part.get("thought"):
                        chunks.append(part["text"])
    text = "".join(chunks).strip()
    if not text:
        raise RuntimeError(f"Model {model} returned empty summary")
    if finish_reason != "STOP":
        raise RuntimeError(
            f"Model {model} stream ended without finishing (finishReason={finish_reason}, {len(text)} chars)"
        )
    problem = check_summary_complete(text)
    if problem:
        raise RuntimeError(f"Model {model} summary looks incomplete: {problem}")
    return text


def _to_seconds(ts: str) -> int:
    parts = [int(x) for x in ts.split(":")]
    secs = 0
    for x in parts:
        secs = secs * 60 + x
    return secs


def check_summary_complete(text: str) -> "str | None":
    """Return a reason if the summary looks cut off, else None.

    The last section must end near the video's total length (from the Overview
    header) and must have at least one bullet under it.
    """
    total_m = re.search(r"^##\s*Overview\s*\((\d+(?::\d+)+)\s*total\)", text, re.MULTILINE)
    sections = list(
        re.finditer(r"^##\s*(\d+(?::\d+)+)\s*[–-]\s*(\d+(?::\d+)+)\s*\|.*$", text, re.MULTILINE)
    )
    if not sections:
        return None  # unexpected format: don't reject, finishReason already checked
    last = sections[-1]
    body = text[last.end():]
    if not re.search(r"^\s*-\s+\S", body, re.MULTILINE):
        return f"last section '{last.group(0).strip()}' has no bullets"
    if total_m:
        total = _to_seconds(total_m.group(1))
        end = _to_seconds(last.group(2))
        if total - end > 90:
            return f"last section ends at {last.group(2)} but video is {total_m.group(1)}"
    return None


def summarize_with_fallback(video_url: str, api_key: str, models: list[str]) -> tuple[str, str]:
    errors = []
    # Try each model twice: a cut-off stream is often a one-off.
    for model in [m for m in models for _ in range(2)]:
        try:
            print(f"Attempting summary with model: {model} ...")
            summary = stream_gemini_summary(video_url, api_key, model)
            print(f"Successfully summarized with {model} ({len(summary)} chars).")
            return summary, model
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:500]
            msg = f"{model}: HTTP {e.code} - {body}"
            print(msg)
            errors.append(msg)
        except Exception as e:
            msg = f"{model}: {type(e).__name__}: {e}"
            print(msg)
            errors.append(msg)
    raise RuntimeError("All models failed:\n" + "\n".join(errors))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel-id", required=True)
    parser.add_argument("--channel-dir", required=True)
    parser.add_argument(
        "--models",
        default=",".join(DEFAULT_MODELS),
        help="Comma-separated model fallback list",
    )
    args = parser.parse_args()

    force_run = os.environ.get("FORCE_RUN", "").lower() in ("1", "true", "yes")
    if not force_run and not in_pacific_window():
        now_pt = datetime.now(PT_TZ).strftime("%Y-%m-%d %H:%M %Z")
        print(f"Outside 5:00 PM - 9:00 PM PT weekday window ({now_pt}). Exiting.")
        set_github_output("has_new_video", "false")
        return 0

    channel_dir = Path(args.channel_dir)
    state_path = channel_dir / "state.json"
    summaries_dir = channel_dir / "summaries"
    summaries_dir.mkdir(parents=True, exist_ok=True)

    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        state = {"processed_video_ids": []}

    processed = set(state.get("processed_video_ids", []))
    recent_videos = get_recent_videos(args.channel_id)

    new_videos = [v for v in recent_videos if v["video_id"] not in processed]
    if not new_videos:
        print("No new video found. Exiting with $0 Gemini cost.")
        set_github_output("has_new_video", "false")
        return 0

    # Process the newest unseen video first
    target = new_videos[0]
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: GEMINI_API_KEY environment variable is not set.", file=sys.stderr)
        return 1

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    summary_text, model_used = summarize_with_fallback(target["url"], api_key, models)

    today_pt = datetime.now(PT_TZ).strftime("%Y-%m-%d")
    out_file = summaries_dir / f"{today_pt}_{target['video_id']}.md"

    md_content = (
        f"# {target['title']}\n\n"
        f"- **Video:** {target['url']}\n"
        f"- **Published (UTC):** {target['published']}\n"
        f"- **Summarized (PT):** {datetime.now(PT_TZ).strftime('%Y-%m-%d %I:%M %p %Z')}\n"
        f"- **Model Used:** `{model_used}`\n\n"
        f"---\n\n"
        f"{summary_text}\n"
    )
    out_file.write_text(md_content, encoding="utf-8")

    state["processed_video_ids"].append(target["video_id"])
    state["processed_video_ids"] = state["processed_video_ids"][-100:]
    state["last_updated"] = datetime.now(timezone.utc).isoformat()
    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    set_github_output("has_new_video", "true")
    set_github_output("video_id", target["video_id"])
    set_github_output("video_title", target["title"])
    set_github_output("video_url", target["url"])
    set_github_output("model_used", model_used)
    set_github_output("summary_path", str(out_file))
    set_github_output("summary_body", md_content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
