"""
Agent 10 — Multi-Platform Uploader
YouTube : official Data API v3 (OAuth2 — requires client_secrets.json)
TikTok  : Playwright browser automation
Instagram: Playwright browser automation
Facebook : Playwright browser automation
"""

import asyncio
import json
import os
import pickle
from pathlib import Path
from typing import List, Optional


# ── YouTube ───────────────────────────────────────────────────────────────────

def upload_youtube(
    video_path: str,
    title: str,
    description: str,
    tags: List[str],
    thumbnail_path: Optional[str] = None,
    category_id: str = "28",           # 28 = Science & Technology
    privacy: str = "public",
    credentials_path: Optional[str] = None,
    token_path: Optional[str] = None,
) -> Optional[str]:
    """
    Upload a video to YouTube via Data API v3.

    First run opens a browser for OAuth2 consent (run from terminal, not headless).
    Subsequent runs reuse the saved token.

    client_secrets.json: Download from Google Cloud Console →
      APIs & Services → Credentials → OAuth 2.0 Client ID → Desktop app

    Returns YouTube video URL, or None on failure.
    """
    try:
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        raise ImportError(
            "Missing YouTube deps.\n"
            "Run: pip install google-api-python-client google-auth-oauthlib"
        )

    base_dir          = Path(video_path).parent
    credentials_path  = credentials_path or os.environ.get(
        "YOUTUBE_CLIENT_SECRETS",
        str(Path(__file__).parent.parent / "youtube_client_secrets.json"),
    )
    token_path        = token_path or str(
        Path(__file__).parent.parent / "youtube_token.pickle"
    )

    SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
    creds  = None

    if Path(token_path).exists():
        with open(token_path, "rb") as f:
            creds = pickle.load(f)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not Path(credentials_path).exists():
                print(
                    f"[Uploader] YouTube: client_secrets not found at {credentials_path}\n"
                    "  → Download from: console.cloud.google.com → APIs & Services → Credentials\n"
                    "  → Set YOUTUBE_CLIENT_SECRETS env var or place as youtube_client_secrets.json"
                )
                return None
            flow  = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
            creds = flow.run_local_server(port=0)

        with open(token_path, "wb") as f:
            pickle.dump(creds, f)

    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title":       title[:100],
            "description": description[:5000],
            "tags":        [t.lstrip("#") for t in tags[:500]],
            "categoryId":  category_id,
        },
        "status": {
            "privacyStatus":          privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media   = MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            pct = int(status.progress() * 100)
            print(f"[Uploader] YouTube: {pct}%")

    video_id = response["id"]

    if thumbnail_path and Path(thumbnail_path).exists():
        youtube.thumbnails().set(
            videoId   = video_id,
            media_body= MediaFileUpload(thumbnail_path),
        ).execute()
        print("[Uploader] YouTube: thumbnail uploaded")

    url = f"https://www.youtube.com/watch?v={video_id}"
    print(f"[Uploader] YouTube: ✓ {url}")
    return url


# ── Session helpers ───────────────────────────────────────────────────────────

_SESSION_DIR = Path.home() / ".creator_brain_sessions"

def _session_path(platform: str) -> Path:
    _SESSION_DIR.mkdir(exist_ok=True)
    return _SESSION_DIR / f"{platform}_session.json"


# ── TikTok (Playwright) ───────────────────────────────────────────────────────

def _load_cookie_file(platform: str) -> Optional[list]:
    """
    Load cookies exported from Cookie-Editor browser extension.
    Looks for <platform>_cookies.json in the creator_brain root directory.
    """
    base = Path(__file__).parent.parent
    cookie_file = base / f"{platform}_cookies.json"
    if cookie_file.exists():
        try:
            with open(cookie_file) as f:
                cookies = json.load(f)
            print(f"[Uploader] {platform}: loaded {len(cookies)} cookies from {cookie_file.name}")
            return cookies
        except Exception as e:
            print(f"[Uploader] {platform}: failed to load cookies — {e}")
    return None


async def _add_cookies_to_context(ctx, cookies: list, domain: str):
    """Add Cookie-Editor exported cookies to a Playwright context."""
    pw_cookies = []
    for c in cookies:
        cookie = {
            "name":   c.get("name", ""),
            "value":  c.get("value", ""),
            "domain": c.get("domain", domain),
            "path":   c.get("path", "/"),
        }
        if "sameSite" in c and c["sameSite"] in ("Strict", "Lax", "None"):
            cookie["sameSite"] = c["sameSite"]
        if "expirationDate" in c:
            cookie["expires"] = float(c["expirationDate"])
        if "httpOnly" in c:
            cookie["httpOnly"] = bool(c["httpOnly"])
        if "secure" in c:
            cookie["secure"] = bool(c["secure"])
        if cookie["name"] and cookie["value"]:
            pw_cookies.append(cookie)
    if pw_cookies:
        await ctx.add_cookies(pw_cookies)


async def _tiktok_login(page, email: str, password: str) -> bool:
    """Perform TikTok email login. Returns True on success."""
    from playwright.async_api import TimeoutError as PWTimeout
    try:
        await page.click("text=Use phone / email / username", timeout=8000)
        await page.wait_for_timeout(1000)
        try:
            await page.click("text=Log in with email or username", timeout=4000)
            await page.wait_for_timeout(800)
        except Exception:
            pass
        await page.fill("input[name='username']", email)
        await page.fill("input[type='password']", password)
        await page.click("button:has-text('Log in')", timeout=8000)
        await page.wait_for_load_state("networkidle", timeout=20000)
        # Confirm we left the login page
        return "login" not in page.url.lower()
    except PWTimeout:
        return False


async def _upload_tiktok_async(
    video_path: str,
    caption: str,
    email: str,
    password: str,
) -> bool:
    from playwright.async_api import async_playwright, TimeoutError as PWTimeout

    session_file = _session_path("tiktok")
    UA = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)

        # Load saved session if exists
        ctx_kwargs = dict(user_agent=UA)
        if session_file.exists():
            ctx_kwargs["storage_state"] = str(session_file)
            print("[Uploader] TikTok: loading saved session")

        ctx  = await browser.new_context(**ctx_kwargs)

        # Inject Cookie-Editor cookies if provided
        cookie_list = _load_cookie_file("tiktok")
        if cookie_list and not session_file.exists():
            await _add_cookies_to_context(ctx, cookie_list, ".tiktok.com")

        page = await ctx.new_page()

        try:
            await page.goto("https://www.tiktok.com/upload", timeout=30000)
            await page.wait_for_load_state("networkidle", timeout=20000)
            await page.wait_for_timeout(2000)

            # Login if redirected
            if "login" in page.url.lower():
                if cookie_list:
                    print("[Uploader] TikTok: cookies loaded but still on login page — cookies may be expired")
                    return False
                print("[Uploader] TikTok: logging in...")
                ok = await _tiktok_login(page, email, password)
                if not ok:
                    body = await page.inner_text("body")
                    if "Maximum number of attempts" in body:
                        print("[Uploader] TikTok: rate-limited — wait 30min and retry")
                    else:
                        print("[Uploader] TikTok: login failed")
                    return False

                # Save session
                await ctx.storage_state(path=str(session_file))
                print("[Uploader] TikTok: session saved")

                await page.goto("https://www.tiktok.com/upload", timeout=30000)
                await page.wait_for_load_state("networkidle", timeout=20000)
                await page.wait_for_timeout(3000)

            if "login" in page.url.lower():
                print("[Uploader] TikTok: still on login page — cannot upload")
                return False

            # Upload file
            file_input = page.locator("input[type='file']").first
            await file_input.set_input_files(video_path, timeout=15000)
            await page.wait_for_timeout(8000)

            # Caption
            cap_box = page.locator("[data-e2e='caption-input']").first
            if await cap_box.count():
                await cap_box.click()
                await page.keyboard.press("Control+a")
                await page.keyboard.type(caption[:150])

            # Post button
            post_btn = page.locator("[data-e2e='post-button']").first
            if not await post_btn.count():
                # fallback selector
                post_btn = page.locator("button:has-text('Post')").first
            if await post_btn.count():
                await post_btn.click()
                await page.wait_for_timeout(10000)
                print("[Uploader] TikTok: ✓ submitted")
                return True
            else:
                print("[Uploader] TikTok: post button not found")
                return False

        except PWTimeout as e:
            print(f"[Uploader] TikTok: timeout — {e}")
            return False
        except Exception as e:
            print(f"[Uploader] TikTok: error — {e}")
            return False
        finally:
            await browser.close()


def upload_tiktok(
    video_path: str,
    caption: str,
    email: Optional[str] = None,
    password: Optional[str] = None,
) -> bool:
    """Upload a video to TikTok via browser automation."""
    try:
        from playwright.async_api import async_playwright  # noqa: F401
    except ImportError:
        raise ImportError("Run: pip install playwright && playwright install chromium")

    email    = email    or os.environ.get("TIKTOK_EMAIL",    "")
    password = password or os.environ.get("TIKTOK_PASSWORD", "")
    if not email or not password:
        print("[Uploader] TikTok: TIKTOK_EMAIL / TIKTOK_PASSWORD not set — skipping")
        return False

    return asyncio.run(_upload_tiktok_async(video_path, caption, email, password))


# ── Instagram (Playwright) ────────────────────────────────────────────────────

async def _ig_login(page, email: str, password: str) -> bool:
    """Perform Instagram login. Returns True on success."""
    from playwright.async_api import TimeoutError as PWTimeout
    try:
        await page.goto("https://www.instagram.com/accounts/login/", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)
        await page.fill("input[name='email']",    email)
        await page.fill("input[name='pass']",     password)
        await page.click("[role='button']:has-text('Log in')")
        await page.wait_for_load_state("networkidle", timeout=20000)
        # Dismiss "Save login info" / notification prompts
        for txt in ["Not Now", "Not now", "Skip", "Later"]:
            try:
                await page.click(f"button:has-text('{txt}')", timeout=4000)
                await page.wait_for_timeout(800)
            except Exception:
                pass
        return "login" not in page.url.lower()
    except PWTimeout:
        return False


async def _upload_instagram_async(
    video_path: str,
    caption: str,
    email: str,
    password: str,
) -> bool:
    from playwright.async_api import async_playwright, TimeoutError as PWTimeout

    session_file = _session_path("instagram")
    UA = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)

        ctx_kwargs = dict(user_agent=UA, viewport={"width": 1280, "height": 800})
        if session_file.exists():
            ctx_kwargs["storage_state"] = str(session_file)
            print("[Uploader] Instagram: loading saved session")

        ctx  = await browser.new_context(**ctx_kwargs)

        # Inject Cookie-Editor cookies if provided
        ig_cookies = _load_cookie_file("instagram")
        if ig_cookies and not session_file.exists():
            await _add_cookies_to_context(ctx, ig_cookies, ".instagram.com")

        page = await ctx.new_page()

        try:
            # Check if already logged in
            await page.goto("https://www.instagram.com/", timeout=30000)
            await page.wait_for_load_state("networkidle", timeout=15000)
            await page.wait_for_timeout(2000)

            if "login" in page.url.lower() or await page.query_selector("input[name='email']"):
                if ig_cookies:
                    print("[Uploader] Instagram: cookies loaded but still on login — cookies may be expired")
                    return False
                print("[Uploader] Instagram: logging in...")
                ok = await _ig_login(page, email, password)
                if not ok:
                    print("[Uploader] Instagram: login failed")
                    return False
                await ctx.storage_state(path=str(session_file))
                print("[Uploader] Instagram: session saved")
                await page.goto("https://www.instagram.com/", timeout=30000)
                await page.wait_for_load_state("networkidle", timeout=15000)
                await page.wait_for_timeout(2000)

            # Click Create / New post
            new_post = page.locator("a[href='/create/select/'], svg[aria-label='New post']").first
            if not await new_post.count():
                new_post = page.locator("[aria-label='New post']").first
            await new_post.click(timeout=10000)
            await page.wait_for_timeout(1500)

            # Select Reel if option shown
            try:
                await page.click("button:has-text('Reel')", timeout=5000)
                await page.wait_for_timeout(1000)
            except Exception:
                pass

            # Upload file
            await page.set_input_files("input[type='file']", video_path, timeout=10000)
            await page.wait_for_timeout(5000)

            # Click through creation steps (Crop → Next → Next)
            for _ in range(3):
                try:
                    await page.click("button:has-text('Next')", timeout=6000)
                    await page.wait_for_timeout(1500)
                except Exception:
                    break

            # Caption
            cap_box = page.locator("textarea[aria-label='Write a caption...'], [aria-label='Write a caption...']").first
            if await cap_box.count():
                await cap_box.click()
                await page.keyboard.type(caption[:2200])

            # Share
            await page.click("button:has-text('Share')", timeout=12000)
            await page.wait_for_timeout(8000)
            print("[Uploader] Instagram: ✓ submitted")
            return True

        except PWTimeout as e:
            print(f"[Uploader] Instagram: timeout — {e}")
            return False
        except Exception as e:
            print(f"[Uploader] Instagram: error — {e}")
            return False
        finally:
            await browser.close()


def upload_instagram(
    video_path: str,
    caption: str,
    email: Optional[str] = None,
    password: Optional[str] = None,
) -> bool:
    """Upload a Reel to Instagram via browser automation."""
    try:
        from playwright.async_api import async_playwright  # noqa: F401
    except ImportError:
        raise ImportError("Run: pip install playwright && playwright install chromium")

    email    = email    or os.environ.get("INSTAGRAM_EMAIL",    "")
    password = password or os.environ.get("INSTAGRAM_PASSWORD", "")
    if not email or not password:
        print("[Uploader] Instagram: INSTAGRAM_EMAIL / INSTAGRAM_PASSWORD not set — skipping")
        return False

    return asyncio.run(_upload_instagram_async(video_path, caption, email, password))


# ── Facebook (Playwright) ─────────────────────────────────────────────────────

async def _upload_facebook_async(
    video_path: str,
    caption: str,
    email: str,
    password: str,
) -> bool:
    from playwright.async_api import async_playwright, TimeoutError as PWTimeout

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx     = await browser.new_context()
        page    = await ctx.new_page()

        try:
            await page.goto("https://www.facebook.com/", timeout=30000)

            await page.fill("#email", email)
            await page.fill("#pass",  password)
            await page.click("button[name='login']")
            await page.wait_for_load_state("networkidle", timeout=20000)

            # Navigate to Reels creation
            await page.goto("https://www.facebook.com/reels/create", timeout=20000)
            await page.wait_for_load_state("networkidle")
            await page.wait_for_timeout(2000)

            # Upload file
            file_input = page.locator("input[type='file']").first
            if await file_input.count():
                await file_input.set_input_files(video_path)
                await page.wait_for_timeout(6000)

            # Caption
            cap_box = page.locator("[data-editor-id]").first
            if await cap_box.count():
                await cap_box.click()
                await page.keyboard.type(caption[:2200])
            else:
                # Try generic text area
                cap_box = page.locator("div[contenteditable='true']").first
                if await cap_box.count():
                    await cap_box.click()
                    await page.keyboard.type(caption[:2200])

            # Publish
            publish_btn = page.locator("[aria-label='Publish']").first
            if await publish_btn.count():
                await publish_btn.click()
                await page.wait_for_timeout(8000)
                print("[Uploader] Facebook: ✓ submitted")
                return True
            else:
                print("[Uploader] Facebook: publish button not found")
                return False

        except PWTimeout as e:
            print(f"[Uploader] Facebook: timeout — {e}")
            return False
        except Exception as e:
            print(f"[Uploader] Facebook: error — {e}")
            return False
        finally:
            await browser.close()


def upload_facebook(
    video_path: str,
    caption: str,
    email: Optional[str] = None,
    password: Optional[str] = None,
) -> bool:
    """Upload a Reel to Facebook via browser automation."""
    try:
        from playwright.async_api import async_playwright  # noqa: F401
    except ImportError:
        raise ImportError("Run: pip install playwright && playwright install chromium")

    email    = email    or os.environ.get("FACEBOOK_EMAIL",    "")
    password = password or os.environ.get("FACEBOOK_PASSWORD", "")
    if not email or not password:
        print("[Uploader] Facebook: FACEBOOK_EMAIL / FACEBOOK_PASSWORD not set — skipping")
        return False

    return asyncio.run(_upload_facebook_async(video_path, caption, email, password))
