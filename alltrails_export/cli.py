import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from dateutil.parser import parse as parse_date


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Mass-download your AllTrails GPX recordings between two dates.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Download all of 2024 using the cookie in cookie.txt:
  python main.py --start 2024-01-01 --end 2024-12-31

  # Dry-run — list what would be downloaded without writing files:
  python main.py --start 2024-01-01 --end 2024-12-31 --dry-run

  # Use a manually-copied Cookie header string from browser DevTools:
  python main.py --start 2024-01-01 --end 2024-12-31 --cookie "_alltrails_session=abc123; ..."
        """,
    )
    parser.add_argument(
        "--start",
        required=True,
        metavar="DATE",
        help="Start date, inclusive (e.g. 2024-01-01)",
    )
    parser.add_argument(
        "--end",
        required=True,
        metavar="DATE",
        help="End date, inclusive (e.g. 2024-12-31)",
    )
    parser.add_argument(
        "--output",
        default="./alltrails_gpx",
        metavar="DIR",
        help="Directory to save GPX files (default: ./alltrails_gpx)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List what would be downloaded without writing any files",
    )
    parser.add_argument(
        "--cookie",
        metavar="COOKIE_STRING",
        help="Raw Cookie header value from browser DevTools (instead of cookie.txt)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run the browser invisibly (default is visible so you can solve any captcha)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Print HTTP responses to help diagnose auth issues",
    )
    return parser.parse_args()


def _parse_date_arg(value: str, label: str, end_of_period: bool = False) -> date:
    # Missing parts fill from the start (Jan 1) or end (Dec 31) of the period, so
    # "--start 2024 --end 2024" covers the whole year. dateutil clamps the day to
    # the month's length ("--end 2024-02" -> 2024-02-29).
    year = date.today().year
    default = datetime(year, 12, 31) if end_of_period else datetime(year, 1, 1)
    try:
        return parse_date(value, default=default).date()
    except (ValueError, OverflowError):
        print(f"Error: cannot parse {label} date '{value}'. Use YYYY-MM-DD format.", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    args = _parse_args()

    start_date = _parse_date_arg(args.start, "--start")
    end_date = _parse_date_arg(args.end, "--end", end_of_period=True)

    if start_date > end_date:
        print("Error: --start must be on or before --end.", file=sys.stderr)
        sys.exit(1)

    from .downloader import run
    run(
        start_date=start_date,
        end_date=end_date,
        output_dir=Path(args.output),
        dry_run=args.dry_run,
        cookie_string=args.cookie,
        headless=args.headless,
        debug=args.debug,
    )
