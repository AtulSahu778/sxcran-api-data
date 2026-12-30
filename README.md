# SXC Ranchi Public API Data (`sxcran-api-data`)

An unofficial, automatically synced repository of publicly available JSON datasets from St. Xavier's College, Ranchi (`sxcran.ac.in`).

The project turns information scattered across the college website's internal web endpoints and HTML pages into structured, machine-readable JSON files that are versioned in Git and kept up to date on a schedule.

> **Disclaimer:** This is an unofficial project that mirrors only publicly accessible information from `sxcran.ac.in`. No private, authenticated, or student portal data is stored in this repository.

## Why This Exists

St. Xavier's College, Ranchi publishes notices, academic resources, directories, fees, and club details across a mix of HTML pages and undocumented backend endpoints. Some responses also embed large base64 PDF blobs inline. This repository isolates that complexity into a single collector and maintains clean, normalized snapshots that are easier to inspect and reason about over time.

## How It Works

```mermaid
flowchart LR
    Source["sxcran.ac.in\n(HTML pages & internal endpoints)"]
    Client["sxcran/sxcran_api_client.py\n(Zero-dependency Python collector)"]
    Fast["sync-notices.yml\n(Every 10 minutes)"]
    Daily["sync.yml\n(Daily at 02:00 UTC / 07:30 IST)"]
    Data["api/*.json\n(Committed JSON snapshots)"]

    Source --> Client
    Fast --> Client
    Daily --> Client
    Client --> Data
```

1. **Collection:** `sxcran/sxcran_api_client.py` fetches data directly from `sxcran.ac.in` using only the Python standard library. It handles both internal JSON endpoints and structured HTML parsing, normalizes records into consistent shapes, and strips inline PDF payloads in favor of direct download URLs.
2. **Scheduling:** Two GitHub Actions workflows split updates by how frequently the underlying content changes—fast polling for notices and marquee documents, and a daily run for slower-moving reference data.
3. **Storage & History:** Generated JSON files live under `api/`. Workflows commit only when the file contents actually change, keeping the Git history focused on real upstream updates (with `overview.json` refreshing its `fetched_at` timestamp daily).

## Repository Structure

```text
sxcran-api-data/
├── .github/
│   └── workflows/
│       ├── sync-notices.yml       # Fast sync for notices & marquee docs
│       └── sync.yml               # Daily sync for reference datasets
├── api/
│   ├── clubs.json                 # Clubs & societies pages and metadata
│   ├── directory.json             # College telephone directory
│   ├── faculty.json               # Department-wise faculty directory
│   ├── fees.json                  # Course & application fee tables
│   ├── holidays.json              # Holiday calendar
│   ├── latest-docs.json           # Marquee notices & static announcement docs
│   ├── overview.json              # Homepage stats, notices, routes & sync timestamp
│   ├── question-bank.json         # Question bank file index & folder tree
│   ├── syllabus.json              # UG & PG syllabus PDF links
│   └── top-notices.json           # Latest homepage modal notices
└── sxcran/
    └── sxcran_api_client.py       # Python collector & normalization module
```

## Published Datasets

| Dataset | Upstream Source | What It Contains | Sync Cadence |
| :--- | :--- | :--- | :--- |
| `top-notices.json` | `POST /Home/ShowTopNotice` | Latest college notices with plain text, HTML description, date, department, filename, and direct PDF download URL (`has_embedded_pdf` flag instead of inline base64 data) | Every 10 minutes |
| `latest-docs.json` | `/` & `/InformationCorner/Announcement` | Homepage marquee notices alongside static announcement document links | Every 10 minutes |
| `overview.json` | `/` | Site title, homepage statistics, marquee notices, discovered site routes, and the UTC `fetched_at` timestamp | Daily (`02:00 UTC`) |
| `holidays.json` | `GET /Home/ShowHolidayList` | Academic/college holiday calendar with year, month, occasion, date, day names, and duration | Daily (`02:00 UTC`) |
| `question-bank.json` | `/Examination/GetTree` | Complete question bank represented as both a flat list of files and a nested folder tree | Daily (`02:00 UTC`) |
| `syllabus.json` | `/Academics/UGSyllabus` & `/Academics/PGSyllabus` | UG and PG syllabus document links grouped by level, session, year, and stream | Daily (`02:00 UTC`) |
| `faculty.json` | `/Academics/FacultyList` | Faculty profiles aggregated across department pages (name, qualification, designation, subject, department, photo URL) | Daily (`02:00 UTC`) |
| `directory.json` | `/Contact/TelDirectory` | Official college telephone directory mapping departments to contact numbers | Daily (`02:00 UTC`) |
| `fees.json` | `/Admission/` | Structured course fee tables (by category, degree, and quota) plus online application fees | Daily (`02:00 UTC`) |
| `clubs.json` | `/Clubs/` | Summaries, paragraphs, documents, activities, images, and tables across the college's clubs and societies | Daily (`02:00 UTC`) |

## Collector Design

`sxcran/sxcran_api_client.py` is implemented with zero third-party dependencies, relying solely on Python 3.12's standard library (`urllib`, `html`, `re`, `json`, `concurrent.futures`, and `http.cookiejar`). Key characteristics:

- **Hybrid data sourcing:** Combines internal JSON endpoints (such as `/Home/ShowTopNotice`, `/Home/ShowHolidayList`, and `/Examination/GetTree`) with HTML scraping for pages that do not expose a JSON feed.
- **Notice normalization:** Strips HTML tags to provide plain-text descriptions alongside original HTML, replaces embedded base64 PDF data with `/Home/GetFile?id=<id>` download links, and records whether a PDF was embedded.
- **Scope boundary:** The module also contains helper routines for additional public endpoints (for example, programmes, guest faculty, non-teaching staff, research papers, PhD guidance, and full notice archives) as well as legacy student-portal parsing logic. None of the authenticated or non-scheduled routines are executed by this repository's workflows, and no private data is stored here.

## Automation Architecture

- **`sync-notices.yml`** runs every 10 minutes (`*/10 * * * *`) to keep time-sensitive data (`top-notices.json` and `latest-docs.json`) fresh.
- **`sync.yml`** runs once daily at `02:00 UTC` (`07:30 AM IST`, `0 2 * * *`) to refresh the remaining eight datasets in `api/`.

Both workflows run on GitHub-hosted Ubuntu runners with Python 3.12 and skip committing when no file bytes have changed.

## Limitations & Notes

- Because the collector depends on `sxcran.ac.in`'s current HTML layout and internal endpoints, upstream redesigns or outages can temporarily halt updates or alter parsed fields.
- Only data that is publicly accessible without authentication is mirrored in `api/`.
- All timestamps in `overview.json` are recorded in UTC.
