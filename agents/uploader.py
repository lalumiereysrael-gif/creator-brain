"""
Agent 10 — Multi-Platform Uploader
YouTube : official Data API v3 (OAuth2 — requires client_secrets.json)
TikTok  : Playwright browser automation
Instagram: Playwright browser automation
Facebook : Playwright browser automation
"""

import asyncio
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


# ── TikTok (Playwright) ───────────────────────────────────────────────────────

async def _upload_tiktok_async(
    video_path: str,
    caption: str,
    email: str,
    password: str,
) -> bool:
    from playwright.async_api import async_playwright, TimeoutError as PWTimeout

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx     = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )
        page = await ctx.new_page()

        try:
            # TikTok web upload
            await page.goto(
                "https://www.tiktok.com/upload", wait_until="networkidle", timeout=30000
            )

            # Login if redirected
            if "login" in page.url.lower():
                # Try email login
                await page.click("text=Use phone / email / username", timeout=8000)
                await page.click("text=Log in with email or username", timeout=8000)
                await page.fill("input[name='username']", email)
                await page.fill("input[type='password']", password)
                await page.click("button[type='submit']", timeout=8000)
                await page.wait_for_load_state("networkidle", timeout=20000)
                await page.goto(
                    "https://www.tiktok.com/upload", wait_until="networkidle", timeout=30000
                )

            # Upload file
            file_input = page.locator("input[type='file']").first
            await file_input.set_input_files(video_path)
            await page.wait_for_timeout(6000)

            # Caption
            cap_box = page.locator("[data-e2e='caption-input']").first
            if await cap_box.count():
                await cap_box.click()
                await cap_box.fill(caption[:150])

            # Post
            post_btn = page.locator("[data-e2e='post-button']").first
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

async def _upload_instagram_async(
    video_path: str,
    caption: str,
    email: str,
    password: str,
) -> bool:
    from playwright.async_api import async_playwright, TimeoutError as PWTimeout

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx     = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Linux; Android 11; Pixel 5) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Mobile Safari/537.36"
            ),
            viewport={"width": 390, "height": 844},
        )
        page = await ctx.new_page()

        try:
            await page.goto("https://www.instagram.com/accounts/login/", timeout=30000)

            await page.fill("input[name='username']", email)
            await page.fill("input[name='password']", password)
            await page.click("button[type='submit']")
            await page.wait_for_load_state("networkidle", timeout=20000)

            # Dismiss modals
            for btn_text in ["Not Now", "Not now", "Skip"]:
                try:
                    await page.click(f"button:has-text('{btn_text}')", timeout=4000)
                except Exception:
                    pass

            # Create new post
            await page.click("[aria-label='New post']", timeout=10000)
            await page.wait_for_timeout(1000)

            # Select Reel
            try:
                await page.click("button:has-text('Reel')", timeout=5000)
            except Exception:
                pass

            # Upload file
            await page.set_input_files("input[type='file']", video_path)
            await page.wait_for_timeout(4000)

            # Navigate through the creation flow
            for _ in range(2):
                try:
                    await page.click("button:has-text('Next')", timeout=8000)
                    await page.wait_for_timeout(1500)
                except Exception:
                    break

            # Caption
            cap_box = page.locator("[aria-label='Write a caption...']").first
            if await cap_box.count():
                await cap_box.click()
                await page.keyboard.type(caption[:2200])

            # Share
            await page.click("button:has-text('Share')", timeout=10000)
            await page.wait_for_timeout(6000)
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
