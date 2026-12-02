from contextlib import contextmanager

_STEALTH_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
if (!window.chrome) { window.chrome = {runtime: {}}; }
"""

_LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--password-store=basic",
]

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def parse_cookie_string(cookie_string: str) -> dict:
    cookies = {}
    for part in cookie_string.split(";"):
        part = part.strip()
        if "=" in part:
            name, _, value = part.partition("=")
            cookies[name.strip()] = value.strip()
    return cookies


def _dict_to_playwright_cookies(cookie_dict: dict) -> list:
    return [
        {"name": k, "value": v, "domain": ".alltrails.com", "path": "/"}
        for k, v in cookie_dict.items()
    ]


def _is_bot_challenge(page) -> bool:
    url = page.url
    return "captcha-delivery.com" in url or "datadome.co" in url or "interstitial" in url


@contextmanager
def create_session(cookie_string: str, headless: bool = False):
    """Open a browser page authenticated with a Cookie header copied from a real browser."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=_LAUNCH_ARGS,
        )
        context = browser.new_context(
            user_agent=_USER_AGENT,
            viewport={"width": 1280, "height": 800},
            locale="en-US",
            timezone_id="America/Chicago",
        )
        context.add_init_script(_STEALTH_SCRIPT)
        context.add_cookies(_dict_to_playwright_cookies(parse_cookie_string(cookie_string)))

        # Don't navigate yet — let the client navigate first so the response
        # listener is already attached before any API calls fire.
        page = context.new_page()

        yield page
        browser.close()


def _wait_for_challenge(page) -> None:
    print("\n" + "=" * 60)
    print("Bot-detection challenge detected in the browser window.")
    print("Please complete the verification, then come back here")
    print("and press Enter to continue.")
    print("=" * 60)
    input("\nPress Enter once you're back on AllTrails: ")
    page.wait_for_timeout(1000)
    if _is_bot_challenge(page):
        raise RuntimeError(
            "Still on challenge page. Re-copy your cookies from the browser and update cookie.txt."
        )
