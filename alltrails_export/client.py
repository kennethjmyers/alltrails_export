import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .auth import _is_bot_challenge, _wait_for_challenge

BASE_URL = "https://www.alltrails.com"

_NAV_DELAY = 1.0
_STATIC_EXTS = (".js", ".css", ".png", ".jpg", ".jpeg", ".avif", ".webp", ".woff", ".woff2", ".svg", ".ico")


def _is_static(url: str) -> bool:
    path = url.split("?")[0].lower()
    return any(path.endswith(ext) for ext in _STATIC_EXTS)


def _looks_like_activity(obj: dict) -> bool:
    return bool(obj.get("id")) and any(
        obj.get(k) for k in (
            "trail_name", "trailName", "recording_id", "recordingId",
            "started_at", "startedAt", "completed_at", "completedAt",
            "gpx_url", "gpxUrl",
            "created_at", "updated_at", "name", "slug",
        )
    )


_MAX_SLUG_LEN = 100  # keeps filenames well under the 255-byte filesystem limit


def _slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text[:_MAX_SLUG_LEN].strip("-")


class AllTrailsClient:
    def __init__(self, page, debug: bool = False):
        self.page = page
        self.debug = debug
        self._last_nav = 0.0
        self._user: dict = {}
        self._intercepted_activities: list = []

        page.on("response", self._on_response)

    # ------------------------------------------------------------------
    # Response interception
    # ------------------------------------------------------------------

    def _on_response(self, response) -> None:
        if response.status != 200:
            return
        url = response.url
        if "alltrails.com" not in url:
            return

        if self.debug and not _is_static(url):
            print(f"[debug] ← {url[:140]}")

        try:
            data = response.json()
        except Exception:
            return

        if self.debug:
            shape = list(data.keys()) if isinstance(data, dict) else f"list[{len(data)}]"
            print(f"[debug]   JSON {shape}")

        # Capture user data
        if isinstance(data, dict) and not self._user.get("id"):
            for candidate in (data.get("data"), data.get("user"), data):
                if isinstance(candidate, dict) and candidate.get("id"):
                    if candidate.get("email") or candidate.get("name") or candidate.get("slug"):
                        self._user.update(candidate)
                        if self.debug:
                            print(f"[debug]   → user id={self._user.get('id')} slug={self._user.get('slug')}")
                        break

        # Capture activity lists
        batch: list | None = None
        if isinstance(data, list):
            batch = data
        elif isinstance(data, dict):
            for key in ("maps", "data", "activities", "recordings",
                        "completedTrails", "results", "items"):
                v = data.get(key)
                if isinstance(v, list) and v:
                    batch = v
                    break

        if batch and isinstance(batch[0], dict) and _looks_like_activity(batch[0]):
            self._intercepted_activities.extend(batch)
            if self.debug:
                print(f"[debug]   → +{len(batch)} activities (total {len(self._intercepted_activities)})")

    # ------------------------------------------------------------------
    # Navigation helpers
    # ------------------------------------------------------------------

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_nav
        if elapsed < _NAV_DELAY:
            time.sleep(_NAV_DELAY - elapsed)
        self._last_nav = time.monotonic()

    def _goto(self, url: str, wait: str = "domcontentloaded", timeout: int = 20000) -> None:
        self._throttle()
        try:
            self.page.goto(url, wait_until=wait, timeout=timeout)
        except Exception as e:
            if self.debug:
                print(f"[debug] goto error: {e}")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def validate(self) -> bool:
        if not self._user.get("id") and not self._user.get("slug"):
            print("Opening AllTrails in browser...")
            self._goto(BASE_URL, wait="networkidle", timeout=30000)
            self.page.wait_for_timeout(3000)

            if _is_bot_challenge(self.page):
                _wait_for_challenge(self.page)
                self.page.wait_for_timeout(3000)

            self._user.update(self._extract_user_from_page())

            if self.debug:
                logged_in = self.page.evaluate(
                    "() => !!document.querySelector('a[href*=\"/members/\"]')"
                )
                print(f"[debug] DOM logged-in check: {logged_in}")

        valid = bool(self._user.get("id") or self._user.get("slug"))
        if self.debug:
            print(f"[debug] validate -> {valid} user={self._user}")
        return valid

    def get_current_user(self) -> dict:
        if not self._user.get("id") and not self._user.get("slug"):
            self.validate()
        return self._user

    def get_all_activities(self, user_slug: str, start_date: date, end_date: date) -> list[dict]:
        self._intercepted_activities.clear()

        recordings_url = f"{BASE_URL}/members/{user_slug}/recordings"
        print(f"Navigating to {recordings_url} ...")
        self._goto(recordings_url, wait="networkidle", timeout=30000)
        self.page.wait_for_timeout(3000)

        # Scroll to trigger lazy-loaded pagination; stop once we pass start_date
        stale = 0
        while stale < 3:
            prev = len(self._intercepted_activities)
            self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            self.page.wait_for_timeout(2500)
            if len(self._intercepted_activities) == prev:
                stale += 1
            else:
                stale = 0
                dates = [_parse_activity_date(a) for a in self._intercepted_activities]
                oldest = min((d for d in dates if d), default=None)
                if oldest and oldest < start_date:
                    if self.debug:
                        print(f"[debug] Oldest activity {oldest} < start_date {start_date}, stopping scroll")
                    break

        if not self._intercepted_activities:
            if self.debug:
                print("[debug] No XHR activities captured — trying __NEXT_DATA__ extraction")
            self._intercepted_activities.extend(self._extract_activities_from_page())

        if self.debug:
            print(f"[debug] Total activities before date filter: {len(self._intercepted_activities)}")
            if self._intercepted_activities:
                sample = self._intercepted_activities[0]
                print(f"[debug] Sample activity keys: {list(sample.keys())}")
                import json as _j
                print(f"[debug] Sample activity: {_j.dumps(sample, indent=2)[:800]}")

        return [
            a for a in self._intercepted_activities
            if _parse_activity_date(a) is not None
            and start_date <= _parse_activity_date(a) <= end_date
        ]

    def download_gpx(self, activity: dict, output_dir: Path, dry_run: bool = False) -> "Path | None":
        activity_id = activity.get("id") or activity.get("activity_id")
        filename = gpx_filename(activity)
        dest = output_dir / filename

        if dest.exists():
            print(f"  Skipping (already exists): {filename}")
            return dest

        slug = activity.get("slug")
        if not slug:
            print(f"  WARNING: No slug for activity {activity_id}, skipping")
            return None

        if dry_run:
            print(f"  [dry-run] Would download: {filename}")
            return dest

        # Navigate to the recording page, then use the Export button flow
        recording_url = f"{BASE_URL}/explore/recording/{slug}"
        self._throttle()
        try:
            self.page.goto(recording_url, wait_until="networkidle", timeout=30000)
        except Exception:
            pass
        self.page.wait_for_timeout(1000)
        self._last_nav = time.monotonic()

        if self._click_export_and_capture(dest, output_dir):
            return dest

        print(f"  WARNING: Could not download GPX for {filename}")
        return None

    def _click_export_and_capture(self, dest: Path, output_dir: Path) -> bool:
        """Click More-options → Export (dropdown) → Export (modal button) → capture download.

        AllTrails' export flow:
          1. Click "..." (More options)  →  dropdown appears
          2. Click "Export" in dropdown  →  export modal opens (loads map preview)
          3. Click "Export" in modal     →  browser download fires (GPX Track pre-selected)
        """

        def _plain_click(sel: str, label: str) -> bool:
            try:
                el = self.page.locator(sel).first
                if el.count() == 0 or not el.is_visible(timeout=1000):
                    return False
                if self.debug:
                    print(f"[debug] opening menu [{label}]")
                el.click()
                self.page.wait_for_timeout(1500)
                return True
            except Exception:
                return False

        def _enum_buttons() -> None:
            try:
                items = self.page.evaluate("""
                    () => Array.from(document.querySelectorAll(
                        'button, a[href], [role="button"], [role="menuitem"], [role="option"]'
                    )).filter(el => el.offsetParent !== null).map(el => ({
                        tag: el.tagName,
                        text: el.textContent.trim().substring(0, 60),
                        label: el.getAttribute('aria-label') || '',
                        href: (el.getAttribute('href') || '').substring(0, 80),
                        testId: el.getAttribute('data-testid') || ''
                    }))
                """)
                print("[debug] Visible interactive elements:")
                for it in items:
                    print(f"  {it['tag']} text={it['text']!r} label={it['label']!r} "
                          f"href={it['href']!r} testid={it['testId']!r}")
            except Exception as e:
                print(f"[debug] enum error: {e}")

        # Step 1: open the More-options dropdown
        for sel in ('[aria-label="More options"]', '[aria-label="Options"]',
                    '[aria-label="More"]', 'button[data-testid*="more"]',
                    'button[data-testid*="option"]'):
            if _plain_click(sel, sel):
                break

        # Step 2: click Export in the dropdown (opens the export modal)
        export_clicked = False
        for sel in ('[aria-label*="Export" i]', 'button:has-text("Export")',
                    'a:has-text("Export")', '[role="menuitem"]:has-text("Export")'):
            try:
                el = self.page.locator(sel).first
                if el.count() > 0 and el.is_visible(timeout=1000):
                    if self.debug:
                        print(f"[debug] clicking Export [{sel}]")
                    el.click()
                    export_clicked = True
                    break
            except Exception:
                pass

        if not export_clicked:
            if self.debug:
                print("[debug] Export dropdown item not found")
                _enum_buttons()
            return False

        # Wait for the export modal to render (loads map + routing data)
        self.page.wait_for_timeout(5000)

        # Step 3: click the Export button inside the modal
        # The modal pre-selects "GPX Track"; there's one <button type="button"><span>Export</span></button>
        for sel, label in [
            ('button[type="button"]:has(span:has-text("Export"))', "modal Export span"),
            ('button[type="button"]:has-text("Export")', "modal Export btn"),
            ('button:has-text("Export")', "Export btn"),
        ]:
            try:
                el = self.page.locator(sel).first
                if el.count() == 0 or not el.is_visible(timeout=1000):
                    continue
                if self.debug:
                    print(f"[debug] clicking modal [{label}]")
                with self.page.expect_download(timeout=30000) as dl_info:
                    el.click()
                dl = dl_info.value
                output_dir.mkdir(parents=True, exist_ok=True)
                dl.save_as(str(dest))
                if self.debug:
                    print(f"[debug] browser download saved: {dest.name}")
                return True
            except Exception as e:
                if self.debug:
                    print(f"[debug] [{label}] failed: {type(e).__name__}: {e}")

        if self.debug:
            print("[debug] no Export button found in export modal")
            _enum_buttons()
        return False

    # ------------------------------------------------------------------
    # Page state extraction
    # ------------------------------------------------------------------

    def _extract_user_from_page(self) -> dict:
        user: dict = {}

        try:
            next_data = self.page.evaluate("""
                () => {
                    const el = document.getElementById('__NEXT_DATA__');
                    return el ? JSON.parse(el.textContent) : null;
                }
            """)
            if isinstance(next_data, dict):
                props = next_data.get("props", {}).get("pageProps", {})
                if self.debug:
                    print(f"[debug] __NEXT_DATA__ pageProps keys: {list(props.keys())}")
                for key in ("user", "currentUser", "viewer", "me"):
                    candidate = props.get(key)
                    if isinstance(candidate, dict) and candidate.get("id"):
                        user.update(candidate)
                        break
        except Exception as e:
            if self.debug:
                print(f"[debug] __NEXT_DATA__ user error: {e}")

        if not user.get("slug"):
            try:
                slug = self.page.evaluate("""
                    () => {
                        for (const a of document.querySelectorAll('a[href*="/members/"]')) {
                            const m = a.href.match(/\/members\/([^/?#]+)/);
                            if (m && m[1] && !m[1].match(/^\\d+$/)) return m[1];
                        }
                        for (const a of document.querySelectorAll('a[href*="/explore/members/"]')) {
                            const m = a.href.match(/\/explore\/members\/([^/?#]+)/);
                            if (m && m[1] && !m[1].match(/^\\d+$/)) return m[1];
                        }
                        return null;
                    }
                """)
                if slug:
                    user.setdefault("slug", slug)
                    if self.debug:
                        print(f"[debug] slug from DOM: {slug}")
            except Exception as e:
                if self.debug:
                    print(f"[debug] DOM slug error: {e}")

        return user

    def _extract_activities_from_page(self) -> list:
        try:
            next_data = self.page.evaluate("""
                () => {
                    const el = document.getElementById('__NEXT_DATA__');
                    return el ? JSON.parse(el.textContent) : null;
                }
            """)
            if isinstance(next_data, dict):
                props = next_data.get("props", {}).get("pageProps", {})
                if self.debug:
                    print(f"[debug] recordings __NEXT_DATA__ pageProps keys: {list(props.keys())}")
                for key in ("activities", "recordings", "completedTrails", "userActivities",
                            "initialActivities", "data"):
                    batch = props.get(key)
                    if isinstance(batch, list) and batch:
                        if self.debug:
                            print(f"[debug] found {len(batch)} activities under pageProps['{key}']")
                        return batch
        except Exception as e:
            if self.debug:
                print(f"[debug] __NEXT_DATA__ activities error: {e}")
        return []


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def gpx_filename(activity: dict) -> str:
    activity_id = activity.get("id") or activity.get("activity_id")
    activity_date = _parse_activity_date(activity)
    date_str = activity_date.isoformat() if activity_date else "unknown-date"
    return f"{date_str}_{_slugify(_extract_name(activity))}_{activity_id}.gpx"


def _local_date(dt: datetime) -> date:
    """Calendar date the activity happened on, as the user would see it.

    A timestamp with a real offset (e.g. -04:00) already carries the activity's
    local wall-clock time, so use it as-is. A naive timestamp is taken as
    wall-clock time too. UTC timestamps carry no local information, so fall back
    to this machine's timezone rather than bucketing by the UTC day.
    """
    if dt.tzinfo is not None and dt.utcoffset() == timedelta(0):
        return dt.astimezone().date()
    return dt.date()


def _parse_activity_date(activity: dict) -> "date | None":
    for field in ("created_at", "createdAt", "date", "startedAt", "started_at",
                  "completedAt", "completed_at", "updated_at", "updatedAt"):
        raw = activity.get(field)
        if not raw:
            continue
        if isinstance(raw, (int, float)) and raw > 1_000_000_000:
            if raw > 100_000_000_000:  # milliseconds, not seconds
                raw = raw / 1000
            try:
                return _local_date(datetime.fromtimestamp(raw, tz=timezone.utc))
            except (ValueError, OverflowError, OSError):
                continue
        try:
            dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            return _local_date(dt)
        except (ValueError, AttributeError):
            try:
                return date.fromisoformat(str(raw)[:10])
            except ValueError:
                continue
    return None


def _extract_name(activity: dict) -> str:
    for field in ("name", "trail_name", "trailName", "title"):
        val = activity.get(field)
        if val:
            return str(val)
    return "activity"