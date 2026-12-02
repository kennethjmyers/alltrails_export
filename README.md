# AllTrails GPX Exporter

Mass-download your AllTrails activity recordings as GPX files so you can upload them to Strava or any other platform.

The purpose of this tool was so that I could get all of my AllTrails activity from this year (when I started running) over to Strava. My intentions behind this were not to leave AllTrails, I'm still an active subscriber to it and I still plan to use it for my hiking needs. However, at the time of writing, Strava is just better for tracking running since it can also handle indoor and treadmill activities which AllTrails can not.

> **Disclaimer:** This project was created with the help of AI. Review the code before running it, and use it at your own risk.
>
> This project is not affiliated with, endorsed by, or sponsored by AllTrails, Strava, or any other fitness-related app or product. All product names and trademarks belong to their respective owners. You are responsible for making sure your use of this tool complies with the terms of service of any platform you use it with.
> 
> Furthermore, AllTrails may change their website at any time, which could break this script. This project was created for a one-time use case. If it stops working, please fork it and fix it yourself or open a PR.

## Setup

**Requirements:** [uv](https://docs.astral.sh/uv/)

```bash
uv venv --python 3.11
source .venv/bin/activate
uv pip install -r requirements.txt
playwright install chromium
```

## Getting your cookie

AllTrails blocks automated logins, so the easiest approach is to copy your session cookie from a real browser:

1. Go to [alltrails.com](https://www.alltrails.com) and log in normally
2. Open DevTools (`Cmd+Option+I` on Mac, `F12` on Windows)
3. Go to the **Network** tab and refresh the page
4. Click any request to `alltrails.com`
5. In **Request Headers**, find the `Cookie:` line and copy the entire value
6. Create a file named `cookie.txt` in the project folder (next to `main.py`) and paste the value into it

`cookie.txt` is gitignored and will never be committed.

## Running

```bash
source .venv/bin/activate
python main.py --start 2020-01-01 --end 2026-12-31
```

GPX files are saved to `./alltrails_gpx/` by default.

### Options

| Flag | Description |
|------|-------------|
| `--start DATE` | Start date, inclusive (required) |
| `--end DATE` | End date, inclusive (required) |
| `--output DIR` | Output directory (default: `./alltrails_gpx`) |
| `--dry-run` | List what would be downloaded without writing files |
| `--cookie STRING` | Pass cookie string directly instead of using `cookie.txt` |
| `--headless` | Run the browser invisibly (default is visible so you can solve any captcha) |

### Examples

```bash
# Download everything since 2020
python main.py --start 2020-01-01 --end 2026-12-31

# Preview what would be downloaded
python main.py --start 2024-01-01 --end 2024-12-31 --dry-run

# Save to a custom folder
python main.py --start 2020-01-01 --end 2026-12-31 --output ~/Downloads/trails
```

## Uploading to Strava

Once you have your GPX files, you can bulk-upload them to Strava (**NOTE: it helps to have a premium account to do this, even a trial I believe)**:

1. Go to [strava.com/upload/select](https://www.strava.com/upload/select)
2. Drag and drop your GPX files (up to 25 at a time)

## Project layout

```
.
├── main.py                # entry point: python main.py ... (or python -m alltrails_export ...)
├── alltrails_export/      # source package
│   ├── __main__.py        # enables python -m alltrails_export
│   ├── cli.py             # command-line arguments and date parsing
│   ├── downloader.py      # reads your cookie → finds activities in range → downloads each GPX
│   ├── auth.py            # opens the Playwright browser with your cookie; captcha handling
│   └── client.py          # AllTrails page navigation, activity capture, GPX export
├── alltrails_gpx/         # default download folder (GPX files are gitignored)
├── cookie.txt             # your AllTrails cookie; you create this (gitignored)
├── example_cookie.txt     # instructions for getting your cookie
├── requirements.txt
└── LICENSE
```

## License

[MIT](LICENSE) © 2026 kennethjmyers
