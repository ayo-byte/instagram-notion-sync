#!/usr/bin/env python3
"""
extract_cookies.py
------------------
Extracts the Instagram `sessionid` cookie from Chrome or Safari on macOS.
Saves the result to cookies.json for use by instagram_sync.py.

Usage:
    python extract_cookies.py                # auto-detect Chrome → Safari
    python extract_cookies.py --browser chrome
    python extract_cookies.py --browser safari
    python extract_cookies.py --manual       # paste cookie string manually
"""

import argparse
import json
import os
import sqlite3
import shutil
import sys
import tempfile
from pathlib import Path
from datetime import datetime


COOKIES_OUTPUT = Path(__file__).parent / "cookies.json"

# ─── Chrome ──────────────────────────────────────────────────────────────────

CHROME_COOKIE_PATHS = [
    Path.home() / "Library/Application Support/Google/Chrome/Default/Cookies",
    Path.home() / "Library/Application Support/Google/Chrome/Profile 1/Cookies",
    Path.home() / "Library/Application Support/Chromium/Default/Cookies",
    Path.home() / "Library/Application Support/BraveSoftware/Brave-Browser/Default/Cookies",
    Path.home() / "Library/Application Support/Microsoft Edge/Default/Cookies",
]

CHROME_KEYCHAIN_SERVICE = "Chrome Safe Storage"
CHROME_KEYCHAIN_SERVICES = [
    "Chrome Safe Storage",
    "Chromium Safe Storage",
    "Brave Safe Storage",
    "Microsoft Edge Safe Storage",
]


def _get_chrome_encryption_key():
    """Retrieve Chrome's AES encryption key from macOS Keychain."""
    import subprocess
    import base64
    import hashlib
    from Crypto.Cipher import AES

    for service in CHROME_KEYCHAIN_SERVICES:
        try:
            result = subprocess.run(
                ["security", "find-generic-password", "-w", "-a", "Chrome", "-s", service],
                capture_output=True, text=True
            )
            if result.returncode == 0:
                password = result.stdout.strip().encode("utf-8")
                # PBKDF2 key derivation (same as Chrome's implementation)
                key = hashlib.pbkdf2_hmac(
                    "sha1",
                    password,
                    b"saltysalt",
                    iterations=1003,
                    dklen=16,
                )
                return key
        except Exception:
            continue
    return None


def _decrypt_chrome_cookie(encrypted_value: bytes, key: bytes) -> str:
    """Decrypt a Chrome AES-CBC encrypted cookie value."""
    try:
        from Crypto.Cipher import AES
        # Chrome cookies start with "v10" prefix on macOS
        if encrypted_value[:3] == b"v10":
            iv = b" " * 16
            encrypted_value = encrypted_value[3:]
            cipher = AES.new(key, AES.MODE_CBC, IV=iv)
            decrypted = cipher.decrypt(encrypted_value)
            # Remove PKCS7 padding
            padding_length = decrypted[-1]
            return decrypted[:-padding_length].decode("utf-8")
    except Exception as e:
        pass
    return ""


def extract_from_chrome() -> dict:
    """Extract Instagram cookies from Chrome's SQLite cookie store."""
    cookie_path = None
    for path in CHROME_COOKIE_PATHS:
        if path.exists():
            cookie_path = path
            break

    if not cookie_path:
        raise FileNotFoundError(
            "Chrome cookie database not found. Is Chrome installed?\n"
            "Checked paths:\n" + "\n".join(str(p) for p in CHROME_COOKIE_PATHS)
        )

    print(f"📂 Found Chrome cookies at: {cookie_path}")

    # Copy the database (Chrome may have it locked)
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = tmp.name
    shutil.copy2(cookie_path, tmp_path)

    try:
        encryption_key = _get_chrome_encryption_key()
        if not encryption_key:
            print("⚠️  Could not retrieve Chrome encryption key from Keychain.")
            print("   You may be prompted by macOS to allow access — please click Allow.")

        conn = sqlite3.connect(tmp_path)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT name, encrypted_value, host_key, path, expires_utc, is_secure
            FROM cookies
            WHERE host_key LIKE '%instagram.com%'
        """)

        cookies = {}
        for name, encrypted_value, host, path, expires, secure in cursor.fetchall():
            if encryption_key and encrypted_value:
                value = _decrypt_chrome_cookie(encrypted_value, encryption_key)
            else:
                # Try plain text (older Chrome versions)
                value = encrypted_value.decode("utf-8", errors="ignore") if encrypted_value else ""

            if value:
                cookies[name] = value

        conn.close()
        return cookies

    finally:
        os.unlink(tmp_path)


# ─── Safari ──────────────────────────────────────────────────────────────────

def extract_from_safari() -> dict:
    """Extract Instagram cookies from Safari's binary cookie store."""
    cookie_file = Path.home() / "Library/Cookies/Cookies.binarycookies"

    if not cookie_file.exists():
        raise FileNotFoundError("Safari cookie file not found at ~/Library/Cookies/Cookies.binarycookies")

    print(f"📂 Found Safari cookies at: {cookie_file}")

    # Parse Safari's binary cookie format
    with open(cookie_file, "rb") as f:
        data = f.read()

    if data[:4] != b"cook":
        raise ValueError("Not a valid Safari cookie file")

    import struct

    num_pages = struct.unpack(">I", data[4:8])[0]
    page_sizes = []
    offset = 8
    for _ in range(num_pages):
        page_sizes.append(struct.unpack(">I", data[offset:offset+4])[0])
        offset += 4

    cookies = {}
    for page_size in page_sizes:
        page_data = data[offset:offset+page_size]
        offset += page_size

        if page_data[:4] != b"\x00\x00\x01\x00":
            continue

        num_cookies = struct.unpack("<I", page_data[4:8])[0]
        cookie_offsets = []
        for i in range(num_cookies):
            cookie_offsets.append(struct.unpack("<I", page_data[8+i*4:12+i*4])[0])

        for cookie_offset in cookie_offsets:
            try:
                cd = page_data[cookie_offset:]
                # cookie_size = struct.unpack("<I", cd[0:4])[0]
                url_offset = struct.unpack("<I", cd[16:20])[0]
                name_offset = struct.unpack("<I", cd[20:24])[0]
                path_offset = struct.unpack("<I", cd[24:28])[0]
                value_offset = struct.unpack("<I", cd[28:32])[0]

                def read_str(d, off):
                    end = d.index(b"\x00", off)
                    return d[off:end].decode("utf-8", errors="ignore")

                domain = read_str(cd, url_offset)
                name = read_str(cd, name_offset)
                value = read_str(cd, value_offset)

                if "instagram.com" in domain and value:
                    cookies[name] = value
            except Exception:
                continue

    return cookies


# ─── Manual entry ─────────────────────────────────────────────────────────────

def extract_manual() -> dict:
    """Prompt user to paste cookie values manually."""
    print("\n📋 Manual cookie entry")
    print("=" * 50)
    print("To find your Instagram sessionid:")
    print("1. Open Instagram.com in Chrome/Safari")
    print("2. Open DevTools (Cmd+Option+I)")
    print("3. Go to Application → Cookies → https://www.instagram.com")
    print("4. Find 'sessionid' and copy its value")
    print()

    sessionid = input("Paste your sessionid value: ").strip()
    if not sessionid:
        raise ValueError("No sessionid provided")

    csrftoken = input("Paste your csrftoken value (optional, press Enter to skip): ").strip()

    cookies = {"sessionid": sessionid}
    if csrftoken:
        cookies["csrftoken"] = csrftoken

    return cookies


# ─── Main ────────────────────────────────────────────────────────────────────

def save_cookies(cookies: dict):
    """Save extracted cookies to cookies.json."""
    required = {"sessionid"}
    missing = required - set(cookies.keys())
    if missing:
        raise ValueError(
            f"Missing required Instagram cookies: {missing}\n"
            "Make sure you're logged into Instagram in your browser."
        )

    output = {
        "extracted_at": datetime.now().isoformat(),
        "cookies": cookies,
        "important_cookies": {
            k: cookies[k] for k in ["sessionid", "csrftoken", "ds_user_id", "ig_did", "mid"]
            if k in cookies
        }
    }

    COOKIES_OUTPUT.write_text(json.dumps(output, indent=2))
    print(f"\n✅ Cookies saved to {COOKIES_OUTPUT}")
    print(f"   Found {len(cookies)} Instagram cookies")
    print(f"   sessionid: {cookies['sessionid'][:20]}...")
    if "ds_user_id" in cookies:
        print(f"   User ID: {cookies['ds_user_id']}")


def main():
    parser = argparse.ArgumentParser(description="Extract Instagram cookies from your browser")
    parser.add_argument("--browser", choices=["chrome", "safari", "manual"], default=None)
    parser.add_argument("--manual", action="store_true", help="Enter cookies manually")
    args = parser.parse_args()

    # Check for PyCryptodome
    try:
        from Crypto.Cipher import AES
        has_crypto = True
    except ImportError:
        has_crypto = False
        if args.browser == "chrome" or args.browser is None:
            print("⚠️  PyCryptodome not installed. Chrome cookie decryption may not work.")
            print("   Run: pip install pycryptodome")

    if args.manual:
        cookies = extract_manual()
    elif args.browser == "chrome":
        cookies = extract_from_chrome()
    elif args.browser == "safari":
        cookies = extract_from_safari()
    else:
        # Auto-detect: try Chrome first, then Safari, then manual
        print("🔍 Auto-detecting browser cookies...")
        for browser_name, extractor in [("Chrome", extract_from_chrome), ("Safari", extract_from_safari)]:
            try:
                print(f"   Trying {browser_name}...")
                cookies = extractor()
                if "sessionid" in cookies:
                    print(f"   ✓ Found Instagram session in {browser_name}")
                    break
            except Exception as e:
                print(f"   ✗ {browser_name}: {e}")
        else:
            print("\n⚠️  Could not auto-extract cookies. Falling back to manual entry.")
            cookies = extract_manual()

    save_cookies(cookies)


if __name__ == "__main__":
    main()
