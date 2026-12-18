#!/usr/bin/env python3
"""
Send a Markdown summary to a Discord channel via Webhook, automatically
splitting into <=1900-character chunks to respect Discord's 2000-char limit.
"""

import json
import os
import sys
import time
import urllib.request
from pathlib import Path


def chunk_text(text: str, max_len: int = 1900) -> list[str]:
    chunks: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        if len(line) > max_len:
            if current:
                chunks.append(current)
                current = ""
            for i in range(0, len(line), max_len):
                chunks.append(line[i : i + max_len])
            continue
        if len(current) + len(line) > max_len:
            chunks.append(current)
            current = line
        else:
            current += line
    if current:
        chunks.append(current)
    return chunks


def post_webhook(webhook_url: str, content: str) -> None:
    payload = json.dumps({"content": content}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "YouTube-Summaries-Bot/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        if resp.status not in (200, 204):
            raise RuntimeError(f"Discord webhook returned HTTP {resp.status}")


def main() -> int:
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook_url:
        print("DISCORD_WEBHOOK_URL secret is not set; skipping Discord notification.")
        return 0

    if len(sys.argv) < 2:
        print("Usage: notify_discord.py <summary_markdown_path>", file=sys.stderr)
        return 1

    summary_path = Path(sys.argv[1])
    text = summary_path.read_text(encoding="utf-8").strip()
    chunks = chunk_text(text)
    for idx, chunk in enumerate(chunks):
        post_webhook(webhook_url, chunk)
        if idx < len(chunks) - 1:
            time.sleep(0.5)

    print(f"Sent {len(chunks)} message(s) to Discord.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
