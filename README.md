# Instagram Saves → Notion

Automatically sync your Instagram saved posts into Notion databases — organised by collection, tagged by topic, with a tools directory built from what creators mention.

Built by [@jogerdts](https://instagram.com/jogerdts). Open source — contributions welcome.

---

## What it does

- **Syncs** your Instagram saves to a Notion database (twice daily, automatically)
- **Supports collections** — sync any named collection (Business, Design, Recipes, etc.) into its own table
- **Tags posts by topic** — AI Tools, SEO, Email Marketing, Distribution, and more
- **Extracts tools** — builds a deduplicated Tools Directory from tools mentioned in captions
- **Extracts prompts** — collects AI prompts from captions into a Prompt Library

---

## Before you start

You need:

1. **A Mac** (the scheduler uses macOS launchd — Windows/Linux users can run scripts manually)
2. **Python 3.10+** — check with `python3 --version` in Terminal
3. **An Instagram account** with saved posts
4. **A free Notion account** and an integration token (explained below)

---

## Setup (do this once)

### Step 1 — Download

```bash
git clone https://github.com/jogerdts/instagram-notion-sync.git
cd instagram-notion-sync
```

Or download the ZIP from GitHub and unzip it.

### Step 2 — Install dependencies

```bash
pip3 install -r requirements.txt
```

If you get a permissions error, add `--break-system-packages` to the end.

### Step 3 — Create a Notion integration

1. Go to [notion.so/my-integrations](https://www.notion.so/my-integrations)
2. Click **+ New integration** → name it `Instagram Sync` → type: **Internal**
3. Save and copy the **Internal Integration Secret** (starts with `secret_` or `ntn_`)

### Step 4 — Share a Notion page with your integration

1. In Notion, create a new blank page (e.g. "Instagram Saves")
2. Click `···` top-right → **Connections** → find and add your integration
3. Leave this page open — the setup wizard will find it automatically

### Step 5 — Run the setup wizard

```bash
python3 setup_notion.py
```

Paste your token when asked. The wizard finds your Notion pages, lets you pick one, and creates the databases automatically.

### Step 6 — Extract your Instagram cookies

Instagram doesn't have a public API for saves, so this tool uses your browser session. Your cookies stay on your machine and go directly to Instagram — nowhere else.

```bash
python3 extract_cookies.py
```

Auto-detects Chrome or Safari. Saves to `cookies.json`.

> **Note:** Cookies expire every few weeks. When the sync stops working, just re-run this.

### Step 7 — Test with a dry run

```bash
python3 instagram_sync.py --dry-run
```

Should show "Session valid" and list posts it would sync. If so, you're ready.

### Step 8 — Run the first real sync

```bash
python3 instagram_sync.py
```

Fetches your 5 most recent pages (~105 posts) and writes them to Notion. Check your page — **Instagram Saves** should now be populated.

### Step 9 — Set up automatic syncing (twice daily)

```bash
bash install.sh
```

Installs a background job that runs at **8 AM and 8 PM** every day. Your Mac needs to be on at those times.

---

## Syncing a specific collection

Each Instagram collection can get its own Notion table.

```bash
# 1. Create the database (replace "Business" with your collection name)
python3 create_collection_db.py "Business"

# 2. Sync it
python3 instagram_sync.py --collection "Business"
```

The collection name must match exactly what it's called on Instagram. Run `python3 instagram_sync.py --collections` to see all your collection names.

**Add it to the automatic schedule:** open `sync_all.sh`, add a line like:

```bash
run_sync "Business" --collection "Business" --max-pages 5
```

Then re-run `bash install.sh` to reload.

---

## Tag posts by topic + extract tools

After syncing a collection, analyse the captions to tag posts by topic and extract tools mentioned.

```bash
# Step 1: Fetch captions from Instagram (needed for analysis)
python3 export_collection_posts.py "Business"

# Step 2: Tag posts in Notion + build Tools Directory
python3 tag_collection_posts.py "Business"
```

This adds two columns to your Notion database:
- **Topics** — colour-coded tags (SEO, AI Tools, Email Marketing, etc.)
- **Tools Mentioned** — tools named in the caption

And creates a shared **Tools Directory** database with every tool found across your saves.

To organise your database by topic in Notion: click **Group** → **Topics**.

---

## Extract AI prompts into a Prompt Library

```bash
python3 create_prompt_library.py
```

Finds posts with ChatGPT/Claude/AI prompts in the caption and creates a **Prompt Library** Notion database — with the prompt text, topic, use case, and a link back to the source post. Posts where prompts are in the carousel images (not the caption) are flagged so you can visit the original.

---

## File overview

| File | What it does |
|---|---|
| `setup_notion.py` | One-time setup wizard |
| `extract_cookies.py` | Gets your Instagram session from Chrome or Safari |
| `instagram_sync.py` | Main sync — fetches saves and writes to Notion |
| `create_collection_db.py` | Creates a Notion database for a named collection |
| `export_collection_posts.py` | Fetches captions from Instagram for analysis |
| `tag_collection_posts.py` | Tags posts by topic, extracts tools into Notion |
| `create_prompt_library.py` | Builds a Prompt Library database in Notion |
| `sync_all.sh` | Runs all syncs — called automatically by launchd |
| `install.sh` | Installs / updates the automatic schedule |
| `requirements.txt` | Python dependencies |

Private files (created during setup, never committed to git):

| File | Contents |
|---|---|
| `config.json` | Your Notion token and database IDs |
| `cookies.json` | Your Instagram session cookies |
| `state.json` | Which posts have already been synced |

---

## Useful commands

```bash
# Run all syncs right now
bash sync_all.sh

# Dry run — preview without writing to Notion
python3 instagram_sync.py --dry-run

# List your Instagram collection names
python3 instagram_sync.py --collections

# Re-sync everything from scratch
python3 instagram_sync.py --force-all

# Watch the sync log live
tail -f sync.log

# Uninstall the automatic schedule
bash install.sh uninstall
```

---

## Troubleshooting

**"Session invalid"** — cookies expired. Run `python3 extract_cookies.py` again.

**Notion writes failing** — your integration may have lost access to the page. Open the page in Notion → `···` → Connections → re-add your integration.

**Collection not found** — names are exact-match. Run `--collections` to see the right names.

**Sync disconnects partway through** — Instagram rate-limits long sessions. Wait 30 min and try again. The state file tracks what's already synced so it picks up where it left off.

---

## Contributing

PRs welcome. High-value additions:

- Windows / Linux scheduler support (Task Scheduler / cron)
- Firefox cookie extraction
- OCR to extract prompts from carousel images
- Better topic detection rules
- Web UI

One thing per PR please.

---

## Disclaimer

This tool uses Instagram's internal web API through your existing browser session — the same requests your browser makes when you browse Instagram. It doesn't use any private credentials beyond what you already log in with. Instagram may change their API at any time, which could break this tool.
