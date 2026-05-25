#!/usr/bin/env python3
"""
instagram_sync.py
-----------------
Fetches all Instagram saved posts (across all collections) and syncs
new ones into a Notion database. Runs twice daily via macOS launchd.

Usage:
    python instagram_sync.py                  # normal sync
    python instagram_sync.py --dry-run        # fetch only, don't write to Notion
    python instagram_sync.py --force-all      # ignore state, re-sync everything
    python instagram_sync.py --collections    # list available collections and exit
"""

import argparse
import json
import logging
import sys
import time
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests

# ─── Config ──────────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"
COOKIES_FILE = BASE_DIR / "cookies.json"
STATE_FILE = BASE_DIR / "state.json"
LOG_FILE = BASE_DIR / "sync.log"

# ─── Logging ─────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)

# ─── Instagram API ────────────────────────────────────────────────────────────

IG_BASE = "https://www.instagram.com/api/v1"

# Instagram Web App ID (stable public value)
IG_APP_ID = "936619743392459"

# Realistic browser user agent
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)


def build_session(cookies: dict) -> requests.Session:
    """Build a requests session that looks like a real Instagram browser session."""
    session = requests.Session()

    # Set cookies
    for name, value in cookies.items():
        session.cookies.set(name, value, domain=".instagram.com")

    session.headers.update({
        "User-Agent": USER_AGENT,
        "X-IG-App-ID": IG_APP_ID,
        "X-ASBD-ID": "198387",
        "X-IG-WWW-Claim": "0",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://www.instagram.com/",
        "Origin": "https://www.instagram.com",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    })

    if "csrftoken" in cookies:
        session.headers["X-CSRFToken"] = cookies["csrftoken"]

    return session


def polite_sleep(min_s=1.0, max_s=3.0):
    """Random sleep to avoid rate limiting."""
    time.sleep(random.uniform(min_s, max_s))


def fetch_collections(session: requests.Session) -> list[dict]:
    """Fetch all user-created Instagram collections."""
    collections = []
    max_id = None

    while True:
        params = {
            "collection_types": '["ALL_MEDIA_AUTO_COLLECTION","MEDIA"]',
        }
        if max_id:
            params["max_id"] = max_id

        resp = session.get(f"{IG_BASE}/collections/list/", params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        items = data.get("items", [])
        for item in items:
            collections.append({
                "id": str(item.get("collection_id", "")),
                "name": item.get("collection_name", ""),
                "type": item.get("collection_type", ""),
                "media_count": item.get("collection_media_count", 0),
            })

        if not data.get("more_available") or not data.get("next_max_id"):
            break
        max_id = data["next_max_id"]
        polite_sleep()

    log.info(f"Found {len(collections)} collections")
    return collections


def _parse_media_item(media: dict, collection_name: str) -> Optional[dict]:
    """Parse a single Instagram media item into our normalized format."""
    try:
        media_type_num = media.get("media_type", 1)
        product_type = media.get("product_type", "")

        if media_type_num == 1:
            content_type = "Post"
        elif media_type_num == 2:
            content_type = "Reel" if product_type == "clips" else "Video"
        elif media_type_num == 8:
            content_type = "Carousel"
        else:
            content_type = "Post"

        # Build post URL
        shortcode = media.get("code", "")
        url = f"https://www.instagram.com/p/{shortcode}/" if shortcode else ""

        # Author info
        user = media.get("user", {})
        author = user.get("username", "unknown")
        author_display = user.get("full_name", author)

        # Caption
        caption_data = media.get("caption")
        caption = ""
        if caption_data and isinstance(caption_data, dict):
            caption = caption_data.get("text", "")
        elif isinstance(caption_data, str):
            caption = caption_data

        # Timestamp
        taken_at = media.get("taken_at", 0)
        saved_date = datetime.fromtimestamp(taken_at, tz=timezone.utc).isoformat() if taken_at else None

        # Thumbnail
        thumbnail_url = ""
        image_versions = media.get("image_versions2", {})
        candidates = image_versions.get("candidates", [])
        if candidates:
            # Pick a reasonably sized thumbnail (not the largest)
            sorted_candidates = sorted(candidates, key=lambda x: x.get("width", 0))
            mid_idx = len(sorted_candidates) // 2
            thumbnail_url = sorted_candidates[mid_idx].get("url", "")

        return {
            "id": str(media.get("id", "")),
            "shortcode": shortcode,
            "url": url,
            "author": author,
            "author_display": author_display,
            "caption": caption[:2000],  # Notion text limit
            "content_type": content_type,
            "collection": collection_name,
            "saved_date": saved_date,
            "thumbnail_url": thumbnail_url,
            "likes": media.get("like_count", 0),
        }
    except Exception as e:
        log.warning(f"Failed to parse media item {media.get('id', '?')}: {e}")
        return None


def fetch_all_saves(session: requests.Session, collections: list[dict], known_ids: set = None, max_pages: int = 5) -> list[dict]:
    """
    Fetch recent saved posts from the 'All Posts' feed.

    Stops as soon as it hits a post it has already seen (known_ids), or
    after max_pages pages. Every saved post appears in this feed regardless
    of which collection it belongs to, so we don't need to fetch collections
    individually — that causes rate-limit drops.
    """
    all_posts = {}

    log.info(f"Fetching saved posts (max {max_pages} pages)...")
    max_id = None
    page = 0

    while page < max_pages:
        params = {}
        if max_id:
            params["max_id"] = max_id

        try:
            resp = session.get(f"{IG_BASE}/feed/saved/posts/", params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
        except requests.HTTPError as e:
            log.error(f"HTTP error fetching saved feed: {e}")
            break

        items = data.get("items", [])
        page += 1
        log.info(f"  Page {page}/{max_pages}: {len(items)} items")

        hit_known = False
        for item in items:
            media = item.get("media", item)
            parsed = _parse_media_item(media, "All Posts")
            if parsed:
                if known_ids and parsed["id"] in known_ids:
                    log.info("  ↳ Reached already-synced posts — stopping early.")
                    hit_known = True
                    break
                if parsed["id"] not in all_posts:
                    all_posts[parsed["id"]] = parsed

        if hit_known:
            break
        if not data.get("more_available") or not data.get("next_max_id"):
            log.info("  ↳ No more pages available.")
            break
        max_id = data["next_max_id"]
        polite_sleep(2, 4)

    posts = list(all_posts.values())
    log.info(f"Total unique saved posts found: {len(posts)}")
    return posts


def find_collection_id(session: requests.Session, name: str) -> Optional[str]:
    """Find a collection ID by name (case-insensitive)."""
    collections = fetch_collections(session)
    name_lower = name.lower()
    for c in collections:
        if c["name"].strip().lower() == name_lower:
            return c["id"]
    log.error(f"Collection '{name}' not found. Available: {[c['name'] for c in collections]}")
    return None


def fetch_collection_posts(session: requests.Session, collection_id: str, collection_name: str,
                           known_ids: set = None, max_pages: int = 50) -> list[dict]:
    """
    Fetch posts from a specific Instagram collection by ID.

    Stops early if a known post is encountered, otherwise fetches up to max_pages.
    max_pages defaults to 50 (about 1050 posts) — enough for a first-time full sync.
    """
    all_posts = {}
    max_id = None
    page = 0

    log.info(f"Fetching '{collection_name}' collection (max {max_pages} pages)...")

    while page < max_pages:
        params = {"collection_id": collection_id}
        if max_id:
            params["max_id"] = max_id

        try:
            resp = session.get(f"{IG_BASE}/feed/collection/{collection_id}/posts/",
                               params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
        except requests.HTTPError as e:
            log.error(f"HTTP error fetching collection: {e}")
            break

        items = data.get("items", [])
        page += 1
        log.info(f"  Page {page}/{max_pages}: {len(items)} items")

        hit_known = False
        for item in items:
            media = item.get("media", item)
            parsed = _parse_media_item(media, collection_name)
            if parsed:
                if known_ids and parsed["id"] in known_ids:
                    log.info("  ↳ Reached already-synced posts — stopping early.")
                    hit_known = True
                    break
                if parsed["id"] not in all_posts:
                    all_posts[parsed["id"]] = parsed

        if hit_known:
            break
        if not data.get("more_available") or not data.get("next_max_id"):
            log.info("  ↳ No more pages available.")
            break
        max_id = data["next_max_id"]
        polite_sleep(2, 4)

    posts = list(all_posts.values())
    log.info(f"Total unique posts found in '{collection_name}': {len(posts)}")
    return posts


# ─── Notion API ──────────────────────────────────────────────────────────────

NOTION_VERSION = "2022-06-28"


def notion_headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }


def notion_create_page(token: str, database_id: str, post: dict) -> dict:
    """Create a new page in the Notion Saves database."""
    # Title is the post shortcode — unique, short, unambiguous
    title = post["shortcode"] or post["id"]

    properties = {
        "Name": {
            "title": [{"text": {"content": title}}]
        },
        "URL": {
            "url": post["url"] or None
        },
        "Author": {
            "rich_text": [{"text": {"content": f"@{post['author']}"}}]
        },
        "Content Type": {
            "select": {"name": post["content_type"]}
        },
        "Collection": {
            "select": {"name": post["collection"]}
        },
        "Post ID": {
            "rich_text": [{"text": {"content": post["id"]}}]
        },
        "Processed": {
            "checkbox": False
        },
    }

    # Optional date
    if post.get("saved_date"):
        properties["Saved Date"] = {
            "date": {"start": post["saved_date"]}
        }

    # Optional thumbnail as page cover
    payload = {
        "parent": {"database_id": database_id},
        "properties": properties,
    }

    if post.get("thumbnail_url"):
        payload["cover"] = {
            "type": "external",
            "external": {"url": post["thumbnail_url"]}
        }

    resp = requests.post(
        "https://api.notion.com/v1/pages",
        headers=notion_headers(token),
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def notion_query_existing_ids(token: str, database_id: str) -> set[str]:
    """Query Notion to get all Post IDs already in the database."""
    existing = set()
    cursor = None

    while True:
        payload = {
            "filter": {
                "property": "Post ID",
                "rich_text": {"is_not_empty": True}
            },
            "page_size": 100,
        }
        if cursor:
            payload["start_cursor"] = cursor

        resp = requests.post(
            f"https://api.notion.com/v1/databases/{database_id}/query",
            headers=notion_headers(token),
            json=payload,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()

        for page in data.get("results", []):
            props = page.get("properties", {})
            post_id_prop = props.get("Post ID", {})
            rich_texts = post_id_prop.get("rich_text", [])
            if rich_texts:
                existing.add(rich_texts[0]["text"]["content"])

        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")

    return existing


# ─── State file ──────────────────────────────────────────────────────────────

def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"synced_ids": [], "last_sync": None, "total_synced": 0}


def save_state(state: dict):
    STATE_FILE.write_text(json.dumps(state, indent=2))


# ─── Main ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Sync Instagram saves to Notion")
    parser.add_argument("--dry-run", action="store_true", help="Fetch only, don't write to Notion")
    parser.add_argument("--force-all", action="store_true", help="Re-sync all saves, ignoring state")
    parser.add_argument("--collections", action="store_true", help="List collections and exit")
    parser.add_argument("--limit", type=int, default=0, help="Only process N new posts (for testing)")
    parser.add_argument("--max-pages", type=int, default=5, help="Max pages to fetch per run, 21 posts/page (default 5)")
    parser.add_argument("--business", action="store_true", help="(Deprecated) Shorthand for --collection Business")
    parser.add_argument("--collection", type=str, default=None, help="Sync a named collection to its own Notion database (e.g. --collection \"Design\")")
    args = parser.parse_args()

    # Load config
    if not CONFIG_FILE.exists():
        log.error(f"Config file not found: {CONFIG_FILE}")
        log.error("Run setup_notion.py first to create your config.")
        sys.exit(1)

    config = json.loads(CONFIG_FILE.read_text())
    notion_token = config["notion_token"]
    saves_db_id = config["saves_database_id"]

    # ── Named collection sync mode ────────────────────────────────────────────
    # --business is kept for backwards compatibility, maps to --collection Business
    collection_name = args.collection or ("Business" if args.business else None)

    if collection_name:
        collection_dbs = config.get("collection_databases", {})
        # Also check legacy business_database_id
        if collection_name == "Business" and "business_database_id" in config:
            collection_dbs.setdefault("Business", config["business_database_id"])

        col_db_id = collection_dbs.get(collection_name)
        if not col_db_id:
            log.error(f"No Notion database found for collection '{collection_name}'.")
            log.error(f"Run: python3 create_collection_db.py \"{collection_name}\"")
            sys.exit(1)

        log.info("=" * 60)
        log.info(f"Instagram → Notion '{collection_name}' Sync starting")
        log.info(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE'}")
        log.info("=" * 60)

        # Load cookies + build session
        if not COOKIES_FILE.exists():
            log.error("Cookies file not found. Run: python extract_cookies.py")
            sys.exit(1)
        cookies_data = json.loads(COOKIES_FILE.read_text())
        cookies = cookies_data.get("cookies", {})
        if "sessionid" not in cookies:
            log.error("No sessionid in cookies.json. Re-run: python extract_cookies.py")
            sys.exit(1)

        session = build_session(cookies)

        # Validate session
        try:
            resp = session.get(f"{IG_BASE}/feed/saved/posts/", params={"num_results": 1}, timeout=10)
            if resp.status_code in (401, 403):
                raise Exception(f"HTTP {resp.status_code}")
            log.info(f"✓ Session valid")
        except Exception as e:
            log.error(f"Session validation failed: {e}")
            sys.exit(1)

        # Find collection ID by name
        col_ig_id = find_collection_id(session, collection_name)
        if not col_ig_id:
            sys.exit(1)

        # Load collection-specific synced IDs from state
        state = load_state()
        state_key = f"synced_ids_{collection_name.lower().replace(' ', '_')}"
        col_synced_set = set(state.get(state_key, [])) if not args.force_all else set()

        # First-time sync: use many pages; ongoing: --max-pages flag (default 5 stops early fast)
        max_col_pages = args.max_pages if args.max_pages != 5 else 100
        try:
            col_posts = fetch_collection_posts(session, col_ig_id, collection_name,
                                               known_ids=col_synced_set,
                                               max_pages=max_col_pages)
        except Exception as e:
            log.error(f"Failed to fetch '{collection_name}' collection: {e}")
            sys.exit(1)

        # Check Notion for already-synced posts
        if not args.dry_run and not args.force_all:
            try:
                notion_col_ids = notion_query_existing_ids(notion_token, col_db_id)
                col_synced_set |= notion_col_ids
                log.info(f"  {len(notion_col_ids)} posts already in Notion")
            except Exception as e:
                log.warning(f"Could not query Notion for existing posts: {e}")

        new_col_posts = [p for p in col_posts if p["id"] not in col_synced_set]
        log.info(f"New '{collection_name}' posts to sync: {len(new_col_posts)}")

        if args.limit:
            new_col_posts = new_col_posts[:args.limit]

        if not new_col_posts:
            log.info(f"✓ '{collection_name}' collection already up to date.")
            return

        if args.dry_run:
            log.info(f"\n[DRY RUN] Would create these '{collection_name}' Notion pages:")
            for p in new_col_posts:
                log.info(f"  • @{p['author']} | {p['content_type']} | {p['url']}")
            return

        # Sync to Notion
        success_count = 0
        fail_count = 0
        for i, post in enumerate(new_col_posts, 1):
            log.info(f"[{i}/{len(new_col_posts)}] Syncing @{post['author']} — {post['content_type']}...")
            try:
                notion_create_page(notion_token, col_db_id, post)
                col_synced_set.add(post["id"])
                success_count += 1
                polite_sleep(0.5, 1.5)
            except requests.HTTPError as e:
                log.error(f"  Failed: {e.response.text[:200]}")
                fail_count += 1
            except Exception as e:
                log.error(f"  Unexpected error: {e}")
                fail_count += 1

        state[state_key] = list(col_synced_set)
        state[f"last_sync_{collection_name.lower().replace(' ', '_')}"] = datetime.now(timezone.utc).isoformat()
        save_state(state)

        log.info("=" * 60)
        log.info(f"✅ '{collection_name}' sync complete: {success_count} added, {fail_count} failed")
        log.info("=" * 60)
        return

    # Load cookies
    if not COOKIES_FILE.exists():
        log.error(f"Cookies file not found: {COOKIES_FILE}")
        log.error("Run: python extract_cookies.py")
        sys.exit(1)

    cookies_data = json.loads(COOKIES_FILE.read_text())
    cookies = cookies_data.get("cookies", {})

    if "sessionid" not in cookies:
        log.error("No sessionid in cookies.json. Re-run: python extract_cookies.py")
        sys.exit(1)

    log.info("=" * 60)
    log.info("Instagram → Notion Sync starting")
    log.info(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE'}")
    log.info("=" * 60)

    session = build_session(cookies)

    # Verify session is valid
    try:
        resp = session.get(f"{IG_BASE}/feed/saved/posts/", params={"num_results": 1}, timeout=10)
        if resp.status_code in (401, 403):
            raise Exception(f"HTTP {resp.status_code}")
        resp.raise_for_status()
        log.info(f"✓ Session valid (user: {cookies.get('ds_user_id', 'unknown')})")
    except Exception as e:
        log.error(f"Session validation failed: {e}")
        log.error("Your sessionid cookie may have expired. Re-run: python extract_cookies.py")
        sys.exit(1)

    # List collections mode
    if args.collections:
        cols = fetch_collections(session)
        print("\n📁 Your Instagram Collections:")
        print("-" * 40)
        for c in cols:
            print(f"  [{c['id']}] {c['name']} ({c['media_count']} items)")
        return

    # Load state for deduplication (needed before fetch for early-exit logic)
    state = load_state()
    synced_set = set(state["synced_ids"]) if not args.force_all else set()

    # Fetch recent saves (no need to fetch collections individually)
    try:
        all_posts = fetch_all_saves(session, [], known_ids=synced_set, max_pages=args.max_pages)
    except Exception as e:
        log.error(f"Failed to fetch Instagram data: {e}")
        sys.exit(1)

    if not all_posts:
        log.info("No saved posts found.")
        return

    # Also check Notion directly for any posts that might have been added manually
    if not args.dry_run and not args.force_all:
        log.info("Checking Notion for already-synced posts...")
        try:
            notion_ids = notion_query_existing_ids(notion_token, saves_db_id)
            synced_set |= notion_ids
            log.info(f"  {len(notion_ids)} posts already in Notion")
        except Exception as e:
            log.warning(f"Could not query Notion for existing posts: {e}")

    # Filter to new posts only
    new_posts = [p for p in all_posts if p["id"] not in synced_set]
    log.info(f"New posts to sync: {len(new_posts)} (out of {len(all_posts)} total)")

    if args.limit:
        new_posts = new_posts[:args.limit]
        log.info(f"Limiting to {args.limit} posts (--limit flag)")

    if not new_posts:
        log.info("✓ Everything already synced. Nothing to do.")
        state["last_sync"] = datetime.now(timezone.utc).isoformat()
        save_state(state)
        return

    if args.dry_run:
        log.info("\n[DRY RUN] Would create these Notion pages:")
        for p in new_posts:
            log.info(f"  • @{p['author']} | {p['content_type']} | {p['collection']} | {p['url']}")
        return

    # Sync to Notion
    success_count = 0
    fail_count = 0

    for i, post in enumerate(new_posts, 1):
        log.info(f"[{i}/{len(new_posts)}] Syncing @{post['author']} — {post['content_type']}...")
        try:
            notion_create_page(notion_token, saves_db_id, post)
            synced_set.add(post["id"])
            success_count += 1
            polite_sleep(0.5, 1.5)  # Respect Notion rate limits
        except requests.HTTPError as e:
            log.error(f"  Failed to create Notion page: {e.response.text[:200]}")
            fail_count += 1
        except Exception as e:
            log.error(f"  Unexpected error: {e}")
            fail_count += 1

    # Save updated state
    state["synced_ids"] = list(synced_set)
    state["last_sync"] = datetime.now(timezone.utc).isoformat()
    state["total_synced"] = state.get("total_synced", 0) + success_count
    save_state(state)

    log.info("=" * 60)
    log.info(f"✅ Sync complete: {success_count} new posts added, {fail_count} failed")
    log.info(f"   Total ever synced: {state['total_synced']}")
    log.info("=" * 60)


if __name__ == "__main__":
    main()
