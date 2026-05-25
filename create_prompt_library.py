#!/usr/bin/env python3
"""
create_prompt_library.py
------------------------
Creates a 'Prompt Library' Notion database and populates it with
AI prompts extracted from your Business collection saves.

Usage:
    python3 ~/instagram-notion-sync/create_prompt_library.py
"""

import json
import sys
import time
from pathlib import Path

import requests

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"
PROMPTS_FILE = BASE_DIR / "prompts_extracted.json"
NOTION_VERSION = "2022-06-28"

TOPIC_COLORS = {
    "Market Research":      "blue",
    "Sales & Outreach":     "orange",
    "Content Creation":     "purple",
    "Paid Ads":             "yellow",
    "Video Creation":       "red",
    "Career & Job Search":  "green",
    "Design & Illustration":"pink",
    "Finance & Investment": "green",
    "Web & Dev":            "gray",
    "Productivity":         "brown",
    "Other":                "default",
}


def headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }


def create_prompt_library_db(token, parent_page_id, all_topics):
    topic_options = [
        {"name": t, "color": TOPIC_COLORS.get(t, "default")}
        for t in sorted(all_topics)
    ]
    payload = {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "icon": {"type": "emoji", "emoji": "🧠"},
        "title": [{"type": "text", "text": {"content": "Prompt Library"}}],
        "properties": {
            "Name":         {"title": {}},
            "Prompt":       {"rich_text": {}},
            "Topic": {
                "select": {
                    "options": topic_options
                }
            },
            "Use Case":     {"rich_text": {}},
            "Notes":        {"rich_text": {}},
            "Source Post":  {"url": {}},
            "Source Author":{"rich_text": {}},
            "Has Placeholders": {"checkbox": {}},
            "Prompts in Carousel": {"checkbox": {}},
        },
    }
    resp = requests.post(
        "https://api.notion.com/v1/databases",
        headers=headers(token),
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["id"]


def add_prompt_page(token, db_id, entry, prompt):
    has_placeholders = bool(
        "[" in prompt["prompt"] and "]" in prompt["prompt"]
    )
    is_carousel = "⚠️" in prompt["prompt"] or prompt.get("notes", "")

    properties = {
        "Name": {
            "title": [{"text": {"content": prompt["title"]}}]
        },
        "Prompt": {
            "rich_text": [{"text": {"content": prompt["prompt"][:2000]}}]
        },
        "Topic": {
            "select": {"name": prompt["topic"]}
        },
        "Use Case": {
            "rich_text": [{"text": {"content": prompt.get("use_case", "")}}]
        },
        "Source Author": {
            "rich_text": [{"text": {"content": entry["source_author"]}}]
        },
        "Has Placeholders": {"checkbox": has_placeholders},
        "Prompts in Carousel": {"checkbox": bool(is_carousel)},
    }

    if entry.get("source_url"):
        properties["Source Post"] = {"url": entry["source_url"]}

    notes = prompt.get("notes", "")
    if notes:
        properties["Notes"] = {
            "rich_text": [{"text": {"content": notes}}]
        }

    resp = requests.post(
        "https://api.notion.com/v1/pages",
        headers=headers(token),
        json={"parent": {"database_id": db_id}, "properties": properties},
        timeout=15,
    )
    resp.raise_for_status()


def main():
    if not CONFIG_FILE.exists():
        print("❌ config.json not found.")
        sys.exit(1)
    if not PROMPTS_FILE.exists():
        print("❌ prompts_extracted.json not found.")
        sys.exit(1)

    config = json.loads(CONFIG_FILE.read_text())
    token = config["notion_token"]
    parent_page_id = config["parent_page_id"]
    prompts_data = json.loads(PROMPTS_FILE.read_text())

    # Check if already exists
    if "prompt_library_id" in config:
        print(f"⚠️  Prompt Library already exists ({config['prompt_library_id'][:8]}...).")
        redo = input("Recreate it? (y/n): ").strip().lower()
        if redo != "y":
            print("Nothing changed.")
            return

    # Collect all topics + count prompts
    all_topics = set()
    total_prompts = 0
    for entry in prompts_data:
        for p in entry["prompts"]:
            all_topics.add(p["topic"])
            total_prompts += 1

    print(f"\n🧠 Prompt Library")
    print(f"   {total_prompts} prompts across {len(all_topics)} topics")
    print(f"   Topics: {', '.join(sorted(all_topics))}")
    print()

    # Create database
    print("Creating Prompt Library database...")
    db_id = create_prompt_library_db(token, parent_page_id, all_topics)
    print(f"  ✅ Created: {db_id}")

    config["prompt_library_id"] = db_id
    CONFIG_FILE.write_text(json.dumps(config, indent=2))

    # Populate
    print(f"\nAdding {total_prompts} prompts...")
    count = 0
    for entry in prompts_data:
        for prompt in entry["prompts"]:
            try:
                add_prompt_page(token, db_id, entry, prompt)
                count += 1
                print(f"  ✅ [{count}/{total_prompts}] {prompt['title']}")
                time.sleep(0.35)
            except requests.HTTPError as e:
                print(f"  ❌ Failed: {prompt['title']} — {e.response.text[:100]}")

    print(f"\n{'='*50}")
    print(f"✅ Prompt Library ready — {count} prompts added")
    print(f"   Organised by topic with placeholders flagged")
    print(f"   Carousel posts are flagged so you can visit the source")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
