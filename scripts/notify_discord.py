#!/usr/bin/env python3
"""
Send a Markdown summary to a Discord channel via Webhook, automatically
splitting into <=1900-character chunks to respect Discord's 2000-char limit.
"""

import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path


def format_for_discord(text: str) -> str:
    """Normalize Markdown so it renders cleanly in Discord."""
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        # Discord does not render '---' horizontal rules
        if stripped == "---":
            continue
        # Discord only renders #, ##, ### (not ####); normalize ### / #### to ##
        m = re.match(r"^(#{3,6})\s+(.*)$", line)
        if m:
            line = f"## {m.group(2)}"
        # Suppress giant link-preview embeds inside metadata lines if needed
        lines.append(line)
    # Collapse 3+ consecutive blank lines into 2
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return cleaned + "\n"


def chunk_text(text: str, max_len: int = 1900) -> list[str]:
    """Split on ## section boundaries first so a section is never cut mid-bullet."""
    sections = re.split(r"(?=^## )", text, flags=re.MULTILINE)
    chunks: list[str] = []
    current = ""

    for sec in sections:
        if not sec.strip():
            continue
        if len(current) + len(sec) <= max_len:
            current += sec
            continue
        if current.strip():
            chunks.append(current.strip())
            current = ""
        if len(sec) <= max_len:
            current = sec
        else:
            # Fallback: split oversized single section by lines
            for line in sec.splitlines(keepends=True):
                if len(line) > max_len:
                    if current.strip():
                        chunks.append(current.strip())
                        current = ""
                    for i in range(0, len(line), max_len):
                        chunks.append(line[i : i + max_len])
                elif len(current) + len(line) > max_len:
                    chunks.append(current.strip())
                    current = line
                else:
                    current += line
    if current.strip():
        chunks.append(current.strip())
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
    raw_text = summary_path.read_text(encoding="utf-8").strip()
    text = format_for_discord(raw_text)
    chunks = chunk_text(text)
    for idx, chunk in enumerate(chunks):
        post_webhook(webhook_url, chunk)
        if idx < len(chunks) - 1:
            time.sleep(0.5)

    print(f"Sent {len(chunks)} message(s) to Discord.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
