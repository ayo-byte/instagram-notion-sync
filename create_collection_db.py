#!/usr/bin/env python3
"""
create_collection_db.py
-----------------------
Creates a Notion database for any named Instagram collection and updates config.json.

Usage:
    python3 ~/instagram-notion-sync/create_collection_db.py "Design"
    python3 ~/instagram-notion-sync/create_collection_db.py "Recipes"
    python3 ~/instagram-notion-sync/create_collection_db.py "Dance"
"""

import json
import sys
from pathlib import Path

import requests

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"
NOTION_VERSION = "2022-06-28"

EMOJIS = {
    "business": "💼", "design": "🎨", "recipes": "🍳", "dance": "💃",
    "beauty": "✨", "fitness": "💪", "travel": "✈️", "art": "🖼️",
    "fashion": "👗", "music": "🎵", "tech": "💻", "ai": "🤖",
}


def notion_headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }


def create_collection_database(token: str, parent_page_id: str, collection_name: str) -> str:
    emoji = EMOJIS.get(collection_name.lower().strip(), "📁")
    payload = {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "icon": {"type": "emoji", "emoji": emoji},
        "title": [{"type": "text", "text": {"content": f"Instagram Saves — {collection_name}"}}],
        "properties": {
            "Name": {"title": {}},
            "URL": {"url": {}},
            "Author": {"rich_text": {}},
            "Content Type": {
                "select": {
                    "options": [
                        {"name": "Post", "color": "blue"},
                        {"name": "Reel", "color": "purple"},
                        {"name": "Carousel", "color": "green"},
                        {"name": "Video", "color": "orange"},
                    ]
                }
            },
            "Collection": {
                "select": {
                    "options": [{"name": collection_name, "color": "yellow"}]
                }
            },
            "Saved Date": {"date": {}},
            "Post ID": {"rich_text": {}},
            "Processed": {"checkbox": {}},
            "Thumbnail URL": {"url": {}},
        },
    }

    resp = requests.post(
        "https://api.notion.com/v1/databases",
        headers=notion_headers(token),
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["id"]


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 create_collection_db.py \"CollectionName\"")
        print("Example: python3 create_collection_db.py \"Design\"")
        sys.exit(1)

    collection_name = sys.argv[1].strip()

    if not CONFIG_FILE.exists():
        print("❌ config.json not found. Run setup_notion.py first.")
        sys.exit(1)

    config = json.loads(CONFIG_FILE.read_text())
    token = config["notion_token"]
    parent_page_id = config["parent_page_id"]

    # Check if already exists
    collection_dbs = config.get("collection_databases", {})
    if collection_name in collection_dbs:
        print(f"⚠️  Database for '{collection_name}' already exists: {collection_dbs[collection_name]}")
        overwrite = input("Create a new one anyway? (y/n): ").strip().lower()
        if overwrite != "y":
            print("Nothing changed.")
            return

    print(f"Creating 'Instagram Saves — {collection_name}' database in Notion...")

    try:
        db_id = create_collection_database(token, parent_page_id, collection_name)
    except requests.HTTPError as e:
        print(f"❌ Failed: {e.response.text[:300]}")
        sys.exit(1)

    print(f"✅ Created database: {db_id}")

    # Save under collection_databases dict in config
    if "collection_databases" not in config:
        config["collection_databases"] = {}
    config["collection_databases"][collection_name] = db_id

    # Also keep business_database_id in sync for backwards compatibility
    if collection_name.lower() == "business":
        config["business_database_id"] = db_id

    CONFIG_FILE.write_text(json.dumps(config, indent=2))
    print(f"✅ config.json updated")
    print()
    print(f"Next — sync '{collection_name}' posts to Notion:")
    print(f"  python3 ~/instagram-notion-sync/instagram_sync.py --collection \"{collection_name}\" --dry-run")
    print(f"  python3 ~/instagram-notion-sync/instagram_sync.py --collection \"{collection_name}\"")


if __name__ == "__main__":
    main()
