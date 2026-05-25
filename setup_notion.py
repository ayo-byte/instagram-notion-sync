#!/usr/bin/env python3
"""
setup_notion.py
---------------
Interactive setup wizard that:
1. Validates your Notion integration token
2. Asks which parent page to create the databases under
3. Creates the "Instagram Saves" database
4. Creates the "Content Ideas" database
5. Writes config.json

Usage:
    python setup_notion.py
"""

import json
import sys
from pathlib import Path

import requests

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"
NOTION_VERSION = "2022-06-28"


def notion_headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }


def validate_token(token: str) -> dict:
    """Validate the token and return the bot user info."""
    resp = requests.get(
        "https://api.notion.com/v1/users/me",
        headers=notion_headers(token),
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


def search_pages(token: str) -> list[dict]:
    """Search for pages the integration has access to."""
    resp = requests.post(
        "https://api.notion.com/v1/search",
        headers=notion_headers(token),
        json={"filter": {"value": "page", "property": "object"}, "page_size": 50},
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    pages = []
    for result in data.get("results", []):
        title_prop = result.get("properties", {}).get("title", {})
        title_items = title_prop.get("title", [])
        title = "".join(t.get("plain_text", "") for t in title_items) if title_items else "Untitled"
        pages.append({"id": result["id"], "title": title})
    return pages


def create_saves_database(token: str, parent_page_id: str) -> str:
    """Create the Instagram Saves database and return its ID."""
    payload = {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "icon": {"type": "emoji", "emoji": "📸"},
        "title": [{"type": "text", "text": {"content": "Instagram Saves"}}],
        "properties": {
            "Name": {"title": {}},
            "URL": {"url": {}},
            "Author": {
                "rich_text": {}
            },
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
                    "options": [
                        {"name": "All Posts", "color": "gray"},
                    ]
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


def create_ideas_database(token: str, parent_page_id: str) -> str:
    """Create the Content Ideas database and return its ID."""
    payload = {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "icon": {"type": "emoji", "emoji": "💡"},
        "title": [{"type": "text", "text": {"content": "Content Ideas"}}],
        "properties": {
            "Name": {"title": {}},
            "Hook Variations": {"rich_text": {}},
            "Outline": {"rich_text": {}},
            "Instagram Breakdown": {"rich_text": {}},
            "TikTok Breakdown": {"rich_text": {}},
            "YouTube Breakdown": {"rich_text": {}},
            "Source URL": {"url": {}},
            "Source Author": {"rich_text": {}},
            "Status": {
                "select": {
                    "options": [
                        {"name": "Draft", "color": "gray"},
                        {"name": "Approved", "color": "green"},
                        {"name": "In Production", "color": "yellow"},
                        {"name": "Published", "color": "blue"},
                        {"name": "Rejected", "color": "red"},
                    ]
                }
            },
            "Platform": {
                "multi_select": {
                    "options": [
                        {"name": "Instagram", "color": "pink"},
                        {"name": "TikTok", "color": "red"},
                        {"name": "YouTube", "color": "red"},
                    ]
                }
            },
            "Created Date": {"date": {}},
            "Source Save ID": {"rich_text": {}},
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
    print("=" * 60)
    print("  Instagram → Notion Setup Wizard")
    print("=" * 60)
    print()

    # ── Step 1: Notion token ──────────────────────────────────────
    print("Step 1: Notion Integration Token")
    print("-" * 40)
    print("1. Go to https://www.notion.so/my-integrations")
    print("2. Click '+ New integration'")
    print("3. Name it 'Instagram Sync', set type to 'Internal'")
    print("4. Copy the 'Internal Integration Secret'")
    print()

    token = input("Paste your Notion token (secret_...): ").strip()
    if not token.startswith("secret_") and not token.startswith("ntn_"):
        print("⚠️  That doesn't look like a valid Notion token (should start with 'secret_' or 'ntn_')")
        proceed = input("Continue anyway? (y/n): ").strip().lower()
        if proceed != "y":
            sys.exit(1)

    print("Validating token...")
    try:
        user_info = validate_token(token)
        bot_name = user_info.get("name", "your bot")
        print(f"✅ Connected as: {bot_name}")
    except requests.HTTPError as e:
        print(f"❌ Token validation failed: {e}")
        print("Make sure you copied the full token correctly.")
        sys.exit(1)

    print()

    # ── Step 2: Parent page ───────────────────────────────────────
    print("Step 2: Choose a Parent Page")
    print("-" * 40)
    print("The databases will be created inside a Notion page.")
    print()
    print("IMPORTANT: You must first share that page with your integration:")
    print("  - Open the page in Notion")
    print("  - Click '...' → 'Connections' → Add your integration")
    print()

    print("Searching for accessible pages...")
    try:
        pages = search_pages(token)
    except Exception as e:
        print(f"⚠️  Could not search pages: {e}")
        pages = []

    if pages:
        print(f"\nFound {len(pages)} accessible page(s):")
        for i, page in enumerate(pages[:20], 1):
            print(f"  {i}. {page['title']} ({page['id'][:8]}...)")
        print()
        choice = input("Enter number to use that page, or press Enter to type a page ID manually: ").strip()

        if choice.isdigit() and 1 <= int(choice) <= len(pages):
            parent_page_id = pages[int(choice) - 1]["id"]
            parent_name = pages[int(choice) - 1]["title"]
        else:
            parent_page_id = input("Paste the parent page ID: ").strip().replace("-", "")
            parent_name = "your page"
    else:
        print("No pages found. Make sure you've shared a page with your integration.")
        parent_page_id = input("Paste the parent page ID: ").strip().replace("-", "")
        parent_name = "your page"

    print()

    # ── Step 3: Create databases ──────────────────────────────────
    print("Step 3: Creating Databases")
    print("-" * 40)

    print("Creating 'Instagram Saves' database...")
    try:
        saves_db_id = create_saves_database(token, parent_page_id)
        print(f"  ✅ Created: {saves_db_id}")
    except requests.HTTPError as e:
        print(f"  ❌ Failed: {e.response.text[:300]}")
        print("  Make sure the page is shared with your integration.")
        sys.exit(1)

    print("Creating 'Content Ideas' database...")
    try:
        ideas_db_id = create_ideas_database(token, parent_page_id)
        print(f"  ✅ Created: {ideas_db_id}")
    except requests.HTTPError as e:
        print(f"  ❌ Failed: {e.response.text[:300]}")
        sys.exit(1)

    print()

    # ── Step 4: Write config ──────────────────────────────────────
    print("Step 4: Saving Config")
    print("-" * 40)

    config = {
        "notion_token": token,
        "saves_database_id": saves_db_id,
        "ideas_database_id": ideas_db_id,
        "parent_page_id": parent_page_id,
        "setup_complete": True,
        "setup_date": __import__("datetime").datetime.now().isoformat(),
    }

    CONFIG_FILE.write_text(json.dumps(config, indent=2))
    print(f"  ✅ Config saved to {CONFIG_FILE}")
    print()

    # ── Done ──────────────────────────────────────────────────────
    print("=" * 60)
    print("  Setup Complete! 🎉")
    print("=" * 60)
    print()
    print("Next steps:")
    print("  1. Extract Instagram cookies:")
    print("     python extract_cookies.py")
    print()
    print("  2. Test the sync:")
    print("     python instagram_sync.py --dry-run")
    print()
    print("  3. Run a real sync:")
    print("     python instagram_sync.py")
    print()
    print("  4. Install automatic twice-daily sync:")
    print("     bash install.sh")
    print()


if __name__ == "__main__":
    main()
