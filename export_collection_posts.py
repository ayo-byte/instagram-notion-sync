#!/usr/bin/env python3
"""
export_collection_posts.py
--------------------------
Fetches posts from a named Instagram collection (with captions) and saves them
to a local JSON file so they can be analysed and tagged.

Captions are not stored in Notion, so this script fetches directly from
Instagram using your saved session cookies.

Usage:
    python3 export_collection_posts.py "Business"
    python3 export_collection_posts.py "Design"
"""

import json
import sys
import time
import random
from pathlib import Path
from typing import Optional

import requests

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"
COOKIES_FILE = BASE_DIR / "cookies.json"
NOTION_VERSION = "2022-06-28"

IG_BASE = "https://www.instagram.com/api/v1"
IG_APP_ID = "936619743392459"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)


def build_session(cookies: dict) -> requests.Session:
    session = requests.Session()
    for name, value in cookies.items():
        session.cookies.set(name, value, domain=".instagram.com")
    session.headers.update({
        "User-Agent": USER_AGENT,
        "X-IG-App-ID": IG_APP_ID,
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://www.instagram.com/",
        "Accept-Language": "en-US,en;q=0.9",
    })
    if "csrftoken" in cookies:
        session.headers["X-CSRFToken"] = cookies["csrftoken"]
    return session


def polite_sleep(min_s=2.0, max_s=4.0):
    time.sleep(random.uniform(min_s, max_s))


def notion_headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }


def get_notion_page_ids(token: str, db_id: str) -> dict:
    """Return a mapping of Instagram post_id → Notion page_id."""
    mapping = {}
    cursor = None
    while True:
        payload = {"page_size": 100}
        if cursor:
            payload["start_cursor"] = cursor
        resp = requests.post(
            f"https://api.notion.com/v1/databases/{db_id}/query",
            headers=notion_headers(token),
            json=payload,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        for page in data.get("results", []):
            props = page.get("properties", {})
            post_id_items = props.get("Post ID", {}).get("rich_text", [])
            post_id = post_id_items[0]["text"]["content"] if post_id_items else ""
            if post_id:
                mapping[post_id] = page["id"]
        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")
    return mapping


def fetch_collections(session: requests.Session) -> list[dict]:
    collections = []
    max_id = None
    while True:
        params = {"collection_types": '["ALL_MEDIA_AUTO_COLLECTION","MEDIA"]'}
        if max_id:
            params["max_id"] = max_id
        resp = session.get(f"{IG_BASE}/collections/list/", params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        for item in data.get("items", []):
            collections.append({
                "id": str(item.get("collection_id", "")),
                "name": item.get("collection_name", "").strip(),
            })
        if not data.get("more_available") or not data.get("next_max_id"):
            break
        max_id = data["next_max_id"]
        polite_sleep(1, 2)
    return collections


def parse_media(media: dict, collection_name: str) -> Optional[dict]:
    try:
        media_type = media.get("media_type", 1)
        product_type = media.get("product_type", "")
        if media_type == 1:
            content_type = "Post"
        elif media_type == 2:
            content_type = "Reel" if product_type == "clips" else "Video"
        elif media_type == 8:
            content_type = "Carousel"
        else:
            content_type = "Post"

        shortcode = media.get("code", "")
        url = f"https://www.instagram.com/p/{shortcode}/" if shortcode else ""
        user = media.get("user", {})
        author = user.get("username", "unknown")

        caption_data = media.get("caption")
        caption = ""
        if caption_data and isinstance(caption_data, dict):
            caption = caption_data.get("text", "")
        elif isinstance(caption_data, str):
            caption = caption_data

        return {
            "id": str(media.get("id", "")),
            "shortcode": shortcode,
            "url": url,
            "author": f"@{author}",
            "caption": caption,
            "content_type": content_type,
            "collection": collection_name,
        }
    except Exception:
        return None


def fetch_ig_collection(session: requests.Session, collection_id: str,
                         collection_name: str, max_pages: int = 100) -> list[dict]:
    posts = {}
    max_id = None
    page = 0
    print(f"Fetching '{collection_name}' from Instagram (max {max_pages} pages)...")
    while page < max_pages:
        params = {"collection_id": collection_id}
        if max_id:
            params["max_id"] = max_id
        try:
            resp = session.get(
                f"{IG_BASE}/feed/collection/{collection_id}/posts/",
                params=params, timeout=20,
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.HTTPError as e:
            print(f"  ⚠️  HTTP error: {e}")
            break

        items = data.get("items", [])
        page += 1
        print(f"  Page {page}: {len(items)} items")

        for item in items:
            media = item.get("media", item)
            parsed = parse_media(media, collection_name)
            if parsed and parsed["id"] not in posts:
                posts[parsed["id"]] = parsed

        if not data.get("more_available") or not data.get("next_max_id"):
            print("  ↳ All pages fetched.")
            break
        max_id = data["next_max_id"]
        polite_sleep(2, 4)

    return list(posts.values())


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 export_collection_posts.py \"CollectionName\"")
        print("Example: python3 export_collection_posts.py \"Business\"")
        sys.exit(1)

    collection_name = sys.argv[1].strip()

    for f, hint in [(CONFIG_FILE, "setup_notion.py"), (COOKIES_FILE, "extract_cookies.py")]:
        if not f.exists():
            print(f"❌ {f.name} not found. Run: python3 {hint}")
            sys.exit(1)

    config = json.loads(CONFIG_FILE.read_text())
    cookies_data = json.loads(COOKIES_FILE.read_text())
    cookies = cookies_data.get("cookies", {})

    if "sessionid" not in cookies:
        print("❌ No sessionid in cookies.json. Re-run: python3 extract_cookies.py")
        sys.exit(1)

    db_id = config.get("collection_databases", {}).get(collection_name)
    if not db_id and collection_name == "Business":
        db_id = config.get("business_database_id")
    if not db_id:
        print(f"❌ No Notion database for '{collection_name}'.")
        print(f"   Run: python3 create_collection_db.py \"{collection_name}\"")
        sys.exit(1)

    session = build_session(cookies)

    # Validate session
    try:
        resp = session.get(f"{IG_BASE}/feed/saved/posts/", params={"num_results": 1}, timeout=10)
        if resp.status_code in (401, 403):
            raise Exception(f"HTTP {resp.status_code}")
        print("✓ Instagram session valid")
    except Exception as e:
        print(f"❌ Session invalid: {e}. Re-run extract_cookies.py")
        sys.exit(1)

    # Find collection ID on Instagram
    print(f"Looking up '{collection_name}' collection...")
    collections = fetch_collections(session)
    col = next((c for c in collections if c["name"].lower() == collection_name.lower()), None)
    if not col:
        available = [c["name"] for c in collections]
        print(f"❌ Collection '{collection_name}' not found.")
        print(f"   Available: {available}")
        sys.exit(1)
    print(f"  Found: '{col['name']}' (id: {col['id']})")

    # Fetch posts from Instagram (with captions)
    posts = fetch_ig_collection(session, col["id"], collection_name)
    print(f"\n✓ Fetched {len(posts)} posts from Instagram")

    # Cross-reference with Notion to get notion_page_ids
    print("Cross-referencing with Notion to get page IDs...")
    id_map = get_notion_page_ids(config["notion_token"], db_id)
    matched = 0
    for post in posts:
        post["notion_page_id"] = id_map.get(post["id"], "")
        if post["notion_page_id"]:
            matched += 1
    print(f"  {matched}/{len(posts)} posts matched to Notion pages")

    output_file = BASE_DIR / f"{collection_name.lower().replace(' ', '_')}_posts.json"
    output_file.write_text(json.dumps(posts, indent=2, ensure_ascii=False))
    print(f"\n✅ Saved → {output_file.name}")
    print(f"\nNext step:")
    print(f"  python3 tag_collection_posts.py \"{collection_name}\"")


if __name__ == "__main__":
    main()
