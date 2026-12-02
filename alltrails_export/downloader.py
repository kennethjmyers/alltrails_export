from datetime import date
from pathlib import Path

from tqdm import tqdm

from .auth import create_session
from .client import AllTrailsClient, gpx_filename

COOKIE_FILE = Path("cookie.txt")
_COOKIE_PLACEHOLDER = "PASTE_YOUR_COOKIE_STRING_HERE"


def run(
    start_date: date,
    end_date: date,
    output_dir: Path,
    dry_run: bool = False,
    cookie_string: str | None = None,
    headless: bool = False,
    debug: bool = False,
) -> None:
    if not cookie_string and COOKIE_FILE.exists():
        raw = COOKIE_FILE.read_text().strip()
        if raw and raw != _COOKIE_PLACEHOLDER:
            print(f"Using cookie from {COOKIE_FILE}.")
            cookie_string = raw

    if not cookie_string:
        raise SystemExit(
            f"No AllTrails cookie found. Log in to alltrails.com in your browser, copy the\n"
            f"Cookie request header from DevTools, and paste it into {COOKIE_FILE.resolve()}\n"
            "(or pass it with --cookie). See \"Getting your cookie\" in the README."
        )

    with create_session(cookie_string=cookie_string, headless=headless) as page:
        client = AllTrailsClient(page, debug=debug)

        if not client.validate():
            raise SystemExit(
                "Could not confirm login. Your cookie may have expired, or the browser may have\n"
                "been challenged by bot-detection.\n"
                f"  - Log in to alltrails.com in your browser and re-copy your cookie into {COOKIE_FILE}\n"
                "  - Run without --headless (default) so you can solve any captcha in the browser window."
            )

        user = client.get_current_user()
        user_id = user.get("id") or user.get("uid")
        # Slug is used to build the recordings page URL
        user_slug = (
            user.get("slug")
            or user.get("username")
            or user.get("profileSlug")
        )
        display_name = user.get("name") or user_slug or user_id
        print(f"Logged in as: {display_name} (id={user_id}, slug={user_slug})")

        if not user_slug:
            raise SystemExit(
                "Could not determine your AllTrails username/slug from the session.\n"
                "Try running with --debug to see the raw user data."
            )

        print(f"Fetching activities between {start_date} and {end_date}...")
        activities = client.get_all_activities(user_slug, start_date, end_date)

        if not activities:
            print("No activities found in the given date range.")
            return

        print(f"Found {len(activities)} activity/activities.")

        if dry_run:
            print("\n[dry-run mode — no files will be written]\n")

        output_dir = output_dir.expanduser().resolve()
        failed = 0
        existing = 0

        for activity in tqdm(activities, desc="Downloading GPX", unit="file"):
            if (output_dir / gpx_filename(activity)).exists():
                existing += 1
            result = client.download_gpx(activity, output_dir, dry_run=dry_run)
            if result is None:
                failed += 1

        if not dry_run:
            print(f"\nDone. Files saved to: {output_dir}")
            if failed:
                print(f"  {failed} file(s) could not be downloaded (see warnings above).")
        else:
            would = len(activities) - existing - failed
            print(f"\nDry-run complete. {would} file(s) would be downloaded to: {output_dir}")
            if existing:
                print(f"  {existing} file(s) already exist and would be skipped.")
            if failed:
                print(f"  {failed} file(s) could not be downloaded (see warnings above).")