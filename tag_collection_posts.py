#!/usr/bin/env python3
"""
tag_collection_posts.py
-----------------------
Reads the exported posts JSON (from export_collection_posts.py) and:
  1. Adds 'Topics' (multi-select) and 'Tools Mentioned' (text) columns to the collection's Notion DB
  2. Tags every post with detected topics and tools
  3. Creates / updates a shared 'Tools Directory' Notion database

Usage:
    python3 tag_collection_posts.py "Business"
    python3 tag_collection_posts.py "Design"

Run export_collection_posts.py first to generate the input file.
"""

import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"
NOTION_VERSION = "2022-06-28"

# ── Topic detection rules ─────────────────────────────────────────────────────
# Each key becomes a multi-select tag in Notion.
# Add or remove topics to suit your needs.

TOPIC_RULES = {
    "SEO": [r"\bseo\b", r"search engine optim", r"keyword research", r"backlink",
            r"rank on google", r"google ranking", r"organic search", r"domain authority"],
    "AEO / GEO": [r"\baeo\b", r"\bgeo\b", r"answer engine", r"generative engine optim",
                  r"ai search result", r"ai overview", r"optimis.*for ai search"],
    "Content Marketing": [r"content market", r"content strateg", r"content creation tip",
                           r"content calendar", r"content plan", r"repurpos.*content"],
    "Social Media Marketing": [r"social media market", r"instagram market", r"instagram growth",
                                r"grow on instagram", r"tiktok market", r"linkedin market",
                                r"social media strateg", r"social media tip"],
    "Email Marketing": [r"email market", r"email list", r"newsletter", r"cold email",
                        r"email campaign", r"email sequence", r"open rate"],
    "Paid Ads": [r"facebook ad", r"meta ad", r"google ad", r"paid ad", r"\bppc\b",
                 r"tiktok ad", r"instagram ad", r"retarget", r"ad spend"],
    "Funnels & Conversion": [r"\bfunnel\b", r"sales funnel", r"conversion rate", r"\bcro\b",
                              r"landing page.*convert", r"lead magnet", r"upsell"],
    "Copywriting": [r"copywriting", r"copywriter", r"sales copy", r"\bcta\b",
                    r"persuasive.*writ", r"write.*hook"],
    "Distribution": [r"\bdistribution\b", r"content distribution", r"go viral",
                     r"viral content", r"audience growth strateg", r"platform distribut"],
    "Affiliate Marketing": [r"affiliate market", r"affiliate program", r"affiliate link",
                             r"earn.*commission", r"referral program"],
    "Personal Branding": [r"personal brand", r"build.*brand", r"thought leader",
                           r"position yourself.*expert", r"authority in your niche"],
    "Lead Generation": [r"lead gen", r"generate leads", r"cold outreach", r"prospecting"],
    "Sales": [r"sales strateg", r"close.*deal", r"sales call", r"sales script",
              r"objection.*handl", r"discovery call", r"sales process"],
    "AI Tools & Automation": [r"\bchatgpt\b", r"gpt-4", r"\bclaude ai\b", r"claude\.ai",
                               r"\bgemini\b", r"midjourney", r"prompt engineer",
                               r"\bllm\b", r"ai agent", r"ai tool", r"automat.*with ai",
                               r"ai.*automat", r"ai workflow", r"ai.*business"],
    "Freelancing & Agency": [r"freelanc", r"start.*agency", r"run.*agency", r"client.*acquisition",
                              r"client.*onboard", r"retainer", r"service business"],
    "Passive Income & Monetisation": [r"passive income", r"monetis", r"monetiz",
                                       r"make money online", r"side hustle",
                                       r"digital product", r"sell.*course", r"info product"],
    "Productivity & Tools": [r"productivity tip", r"time management", r"workflow.*tool",
                              r"automation tool", r"zapier", r"make\.com", r"n8n"],
    "Startup & Entrepreneurship": [r"startup", r"entrepreneur", r"\bfounder\b",
                                    r"bootstrapp", r"build.*startup", r"business model",
                                    r"\bmvp\b", r"product.market fit"],
    "Finance & Investment": [r"personal finance", r"invest.*stock", r"financial freedom",
                              r"net worth", r"trading strateg", r"wealth building"],
    "Hiring & HR": [r"negotiate.*salary", r"job offer", r"resume tip", r"cv tip",
                    r"interview tip", r"job search strateg", r"hiring tip"],
    "Design": [r"\bui\b.*\bux\b", r"\bux\b.*\bui\b", r"graphic design", r"brand design",
               r"color palette", r"typography", r"logo design", r"figma", r"design trend"],
    "Video & Editing": [r"video edit", r"reel.*tip", r"short.*form.*video", r"youtube.*strateg",
                        r"capcut", r"premiere pro", r"davinci"],
}

TOPIC_COLORS = {
    "SEO": "gray", "AEO / GEO": "purple", "Content Marketing": "purple",
    "Social Media Marketing": "red", "Email Marketing": "green",
    "Paid Ads": "yellow", "Funnels & Conversion": "orange",
    "Copywriting": "pink", "Distribution": "orange", "Affiliate Marketing": "brown",
    "Personal Branding": "pink", "Lead Generation": "blue", "Sales": "red",
    "AI Tools & Automation": "purple", "Freelancing & Agency": "blue",
    "Passive Income & Monetisation": "yellow", "Productivity & Tools": "brown",
    "Startup & Entrepreneurship": "blue", "Finance & Investment": "green",
    "Hiring & HR": "gray", "Design": "pink", "Video & Editing": "red",
}

# ── Tool detection ────────────────────────────────────────────────────────────
TOOL_PATTERNS = {
    "ChatGPT":              r"\bchatgpt\b",
    "Claude (Anthropic)":   r"\bclaude\.ai\b|\bclaude ai\b|anthropic.*claude",
    "Gemini":               r"\bgemini\b",
    "Perplexity":           r"\bperplexity\b",
    "Midjourney":           r"\bmidjourney\b",
    "DALL-E":               r"\bdall-?e\b",
    "Runway":               r"\brunway\.?ml\b|\brunway ai\b",
    "ElevenLabs":           r"\belevenlabs\b",
    "Heygen":               r"\bheygen\b",
    "Synthesia":            r"\bsynthesia\b",
    "OpusClip":             r"\bopusclip\b",
    "Descript":             r"\bdescript\b",
    "Canva":                r"\bcanva\b",
    "Adobe Firefly":        r"adobe firefly",
    "Adobe Illustrator":    r"adobe illustrator",
    "Adobe Premiere":       r"adobe premiere|premiere pro",
    "After Effects":        r"after effects",
    "DaVinci Resolve":      r"davinci resolve",
    "Final Cut Pro":        r"final cut pro",
    "CapCut":               r"\bcapcut\b",
    "InShot":               r"\binshot\b",
    "Figma":                r"\bfigma\b",
    "Notion":               r"\bnotion\b",
    "Airtable":             r"\bairtable\b",
    "ClickUp":              r"\bclickup\b",
    "Zapier":               r"\bzapier\b",
    "Make.com":             r"\bmake\.com\b",
    "n8n":                  r"\bn8n\b",
    "Mailchimp":            r"\bmailchimp\b",
    "ConvertKit":           r"\bconvertkit\b",
    "Beehiiv":              r"\bbeehiiv\b",
    "Substack":             r"\bsubstack\b",
    "HubSpot":              r"\bhubspot\b",
    "ActiveCampaign":       r"\bactivecampaign\b",
    "Shopify":              r"\bshopify\b",
    "Webflow":              r"\bwebflow\b",
    "WordPress":            r"\bwordpress\b",
    "Stripe":               r"\bstripe\b",
    "Gumroad":              r"\bgumroad\b",
    "Lemon Squeezy":        r"lemon squeezy",
    "Replit":               r"\breplit\b",
    "Cursor":               r"\bcursor\b(?=.*code|.*ai|.*ide)",
    "Gamma":                r"\bgamma\.app\b|\bgamma\b(?=.*present|.*slide)",
    "Bolt":                 r"\bbolt\.new\b",
    "v0":                   r"\bv0\.dev\b",
    "Hugging Face":         r"hugging.?face|huggingface",
    "Surfer SEO":           r"surfer.?seo",
    "Ahrefs":               r"\bahrefs\b",
    "SEMrush":              r"\bsemrush\b",
    "Slack":                r"\bslack\b",
    "Discord":              r"\bdiscord\b",
    "Loom":                 r"\bloom\b",
    "Calendly":             r"\bcalendly\b",
    "Typeform":             r"\btypeform\b",
    "Linktree":             r"\blinktree\b",
}

# Also extract .com/.io/.ai/.app domain mentions
DOMAIN_RE = re.compile(r'\b([a-zA-Z0-9][a-zA-Z0-9\-]{2,30}\.(com|io|ai|co|app|dev|org|net))\b')
SKIP_DOMAINS = {
    "instagram.com", "youtube.com", "tiktok.com", "facebook.com", "twitter.com",
    "x.com", "linkedin.com", "pinterest.com", "google.com", "apple.com",
    "gmail.com", "icloud.com", "bit.ly",
}

TOOL_CATEGORIES = {
    "ChatGPT": "AI", "Claude (Anthropic)": "AI", "Gemini": "AI",
    "Perplexity": "AI", "Midjourney": "AI", "DALL-E": "AI",
    "Runway": "AI", "ElevenLabs": "AI", "Heygen": "AI",
    "Synthesia": "AI", "OpusClip": "AI", "Descript": "AI", "Hugging Face": "AI",
    "Canva": "Design", "Adobe Firefly": "Design", "Adobe Illustrator": "Design",
    "Figma": "Design",
    "Adobe Premiere": "Video", "After Effects": "Video", "DaVinci Resolve": "Video",
    "Final Cut Pro": "Video", "CapCut": "Video", "InShot": "Video",
    "Notion": "Productivity", "Airtable": "Productivity", "ClickUp": "Productivity",
    "Zapier": "Productivity", "Make.com": "Productivity", "n8n": "Productivity",
    "Slack": "Productivity", "Discord": "Productivity", "Loom": "Productivity",
    "Mailchimp": "Marketing", "ConvertKit": "Marketing", "Beehiiv": "Marketing",
    "Substack": "Marketing", "HubSpot": "Marketing", "ActiveCampaign": "Marketing",
    "Surfer SEO": "Marketing", "Ahrefs": "Marketing", "SEMrush": "Marketing",
    "Shopify": "Finance", "Stripe": "Finance", "Gumroad": "Finance",
    "Lemon Squeezy": "Finance",
    "Replit": "Dev", "Cursor": "Dev", "Gamma": "Dev", "Bolt": "Dev",
    "v0": "Dev", "Webflow": "Dev", "WordPress": "Dev",
    "Calendly": "Productivity", "Typeform": "Productivity", "Linktree": "Marketing",
}


def headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }


def extract_topics(caption: str) -> list[str]:
    text = caption.lower()
    return [t for t, patterns in TOPIC_RULES.items()
            if any(re.search(p, text) for p in patterns)]


def extract_tools(caption: str) -> list[str]:
    found = set()
    for name, pattern in TOOL_PATTERNS.items():
        if re.search(pattern, caption, re.I):
            found.add(name)
    for match in DOMAIN_RE.findall(caption):
        domain = match[0].lower()
        if domain not in SKIP_DOMAINS and len(domain) >= 6:
            found.add(domain)
    return sorted(found)


def add_db_properties(token, db_id, all_topics):
    options = [{"name": t, "color": TOPIC_COLORS.get(t, "default")} for t in sorted(all_topics)]
    resp = requests.patch(
        f"https://api.notion.com/v1/databases/{db_id}",
        headers=headers(token),
        json={"properties": {
            "Topics": {"multi_select": {"options": options}},
            "Tools Mentioned": {"rich_text": {}},
        }},
        timeout=15,
    )
    resp.raise_for_status()


def tag_page(token, page_id, topics, tools):
    properties = {}
    if topics:
        properties["Topics"] = {"multi_select": [{"name": t} for t in topics]}
    if tools:
        properties["Tools Mentioned"] = {"rich_text": [{"text": {"content": ", ".join(tools)[:2000]}}]}
    if not properties:
        return
    resp = requests.patch(
        f"https://api.notion.com/v1/pages/{page_id}",
        headers=headers(token),
        json={"properties": properties},
        timeout=15,
    )
    resp.raise_for_status()


def ensure_tools_directory(token, parent_page_id, config) -> str:
    """Create Tools Directory if it doesn't exist, return its ID."""
    if "tools_directory_id" in config:
        return config["tools_directory_id"]

    payload = {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "icon": {"type": "emoji", "emoji": "🧰"},
        "title": [{"type": "text", "text": {"content": "Tools Directory"}}],
        "properties": {
            "Name":     {"title": {}},
            "URL":      {"url": {}},
            "Mentions": {"number": {}},
            "Category": {
                "select": {"options": [
                    {"name": "AI",              "color": "purple"},
                    {"name": "Design",          "color": "pink"},
                    {"name": "Video",           "color": "red"},
                    {"name": "Productivity",    "color": "blue"},
                    {"name": "Marketing",       "color": "orange"},
                    {"name": "Dev",             "color": "gray"},
                    {"name": "Finance",         "color": "green"},
                    {"name": "Website / Tool",  "color": "yellow"},
                ]}
            },
            "Example Post": {"url": {}},
            "Source Collection": {"rich_text": {}},
        },
    }
    resp = requests.post("https://api.notion.com/v1/databases", headers=headers(token),
                         json=payload, timeout=15)
    resp.raise_for_status()
    db_id = resp.json()["id"]
    config["tools_directory_id"] = db_id
    CONFIG_FILE.write_text(json.dumps(config, indent=2))
    return db_id


KNOWN_URLS = {
    "ChatGPT": "https://chatgpt.com", "Claude (Anthropic)": "https://claude.ai",
    "Gemini": "https://gemini.google.com", "Perplexity": "https://perplexity.ai",
    "Midjourney": "https://midjourney.com", "Canva": "https://canva.com",
    "Figma": "https://figma.com", "Notion": "https://notion.so",
    "Airtable": "https://airtable.com", "Zapier": "https://zapier.com",
    "Make.com": "https://make.com", "n8n": "https://n8n.io",
    "Slack": "https://slack.com", "HubSpot": "https://hubspot.com",
    "Beehiiv": "https://beehiiv.com", "Shopify": "https://shopify.com",
    "Stripe": "https://stripe.com", "Replit": "https://replit.com",
    "Cursor": "https://cursor.com", "ElevenLabs": "https://elevenlabs.io",
    "Loom": "https://loom.com", "Discord": "https://discord.com",
    "Webflow": "https://webflow.com", "CapCut": "https://capcut.com",
    "Gumroad": "https://gumroad.com",
}


def add_tool_entry(token, db_id, tool_name, mention_count, example_url, collection_name):
    tool_url = KNOWN_URLS.get(tool_name)
    if not tool_url and "." in tool_name:
        tool_url = f"https://{tool_name}"

    properties = {
        "Name": {"title": [{"text": {"content": tool_name}}]},
        "Mentions": {"number": mention_count},
        "Category": {"select": {"name": TOOL_CATEGORIES.get(tool_name, "Website / Tool")}},
        "Source Collection": {"rich_text": [{"text": {"content": collection_name}}]},
    }
    if tool_url:
        properties["URL"] = {"url": tool_url}
    if example_url:
        properties["Example Post"] = {"url": example_url}

    resp = requests.post(
        "https://api.notion.com/v1/pages",
        headers=headers(token),
        json={"parent": {"database_id": db_id}, "properties": properties},
        timeout=15,
    )
    resp.raise_for_status()


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 tag_collection_posts.py \"CollectionName\"")
        sys.exit(1)

    collection_name = sys.argv[1].strip()
    input_file = BASE_DIR / f"{collection_name.lower().replace(' ', '_')}_posts.json"

    if not input_file.exists():
        print(f"❌ {input_file.name} not found.")
        print(f"   Run first: python3 export_collection_posts.py \"{collection_name}\"")
        sys.exit(1)

    if not CONFIG_FILE.exists():
        print("❌ config.json not found.")
        sys.exit(1)

    config = json.loads(CONFIG_FILE.read_text())
    token = config["notion_token"]
    parent_page_id = config["parent_page_id"]

    db_id = config.get("collection_databases", {}).get(collection_name)
    if not db_id and collection_name == "Business":
        db_id = config.get("business_database_id")
    if not db_id:
        print(f"❌ No Notion database for '{collection_name}'.")
        sys.exit(1)

    posts = json.loads(input_file.read_text())
    print(f"\nAnalysing {len(posts)} posts from '{collection_name}'...")

    # Analyse all captions
    all_topics = set()
    all_tools = defaultdict(list)
    results = []

    for post in posts:
        caption = post.get("caption", "")
        topics = extract_topics(caption)
        tools = extract_tools(caption)
        for t in topics:
            all_topics.add(t)
        for tool in tools:
            all_tools[tool].append(post.get("url", ""))
        results.append({**post, "topics": topics, "tools": tools})

    tagged = [r for r in results if r["topics"] or r["tools"]]
    print(f"  {len(tagged)} posts have topics or tools detected")
    print(f"  Topics found: {', '.join(sorted(all_topics)) or 'none'}")
    print(f"  Unique tools: {len(all_tools)}")

    if not tagged:
        print("\n⚠️  Nothing to tag. Captions may be empty — check the export file.")
        return

    # Step 1: Add columns to collection DB
    print(f"\nStep 1: Adding Topics + Tools columns to '{collection_name}' database...")
    add_db_properties(token, db_id, all_topics)
    print("  ✅ Done")

    # Step 2: Tag each post
    print(f"\nStep 2: Tagging {len(tagged)} posts...")
    success = 0
    for post in results:
        if not post["topics"] and not post["tools"]:
            continue
        if not post.get("notion_page_id"):
            continue
        try:
            tag_page(token, post["notion_page_id"], post["topics"], post["tools"])
            success += 1
            if success % 25 == 0:
                print(f"  ...{success} tagged")
            time.sleep(0.35)
        except requests.HTTPError as e:
            print(f"  ⚠️  Failed on {post['url']}: {e.response.text[:80]}")

    print(f"  ✅ Tagged {success} posts")

    # Step 3: Tools Directory
    print(f"\nStep 3: Updating Tools Directory...")
    tools_db_id = ensure_tools_directory(token, parent_page_id, config)

    added = 0
    for tool, urls in sorted(all_tools.items(), key=lambda x: -len(x[1])):
        try:
            add_tool_entry(token, tools_db_id, tool, len(urls), urls[0], collection_name)
            added += 1
            time.sleep(0.35)
        except requests.HTTPError as e:
            print(f"  ⚠️  Failed on {tool}: {e.response.text[:80]}")

    print(f"  ✅ Added {added} tools to directory")
    print(f"\n{'='*50}")
    print(f"✅ '{collection_name}' tagging complete")
    print(f"   Group by Topics in Notion: click Group → Topics")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
