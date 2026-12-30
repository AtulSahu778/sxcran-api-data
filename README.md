# SXC Ranchi Public API Data (`sxcran-api-data`)

An unofficial, automatically synced repository of publicly available JSON datasets from St. Xavier's College, Ranchi (`sxcran.ac.in`), paired with a companion Cloudflare Worker (`sxcran-api`) that acts as a unified edge layer.

The project turns information scattered across the college website's internal web endpoints and HTML pages into structured, machine-readable JSON snapshots that are versioned in Git, refreshed on a schedule, and complemented by edge-cached live responses and streaming PDF delivery.

> **Disclaimer:** This is an unofficial project that mirrors only publicly accessible information from `sxcran.ac.in`. No private, authenticated, or student portal data is stored in this repository or served by the Worker.

## Why This Exists

St. Xavier's College, Ranchi publishes notices, academic resources, directories, fees, and club details across a mix of HTML pages and undocumented backend endpoints. Some responses also embed large base64 PDF blobs inline. This project isolates that complexity behind two complementary layers:

- **Scheduled Git snapshots** for structured, versioned datasets (especially heavy or multi-page scrapes).
- **A Cloudflare Worker edge layer** for lower-latency live endpoints, streaming PDF delivery, CORS headers, and unified caching in front of both `sxcran.ac.in` and the static GitHub Pages datasets.

## How It Works

```text
sxcran.ac.in (HTML & JSON endpoints)
  │
  ├──► sxcran/sxcran_api_client.py  ◄──  sync-notices.yml (every 10 min)
  │      │                          ◄──  sync.yml (daily 02:00 UTC / 07:30 IST)
  │      ▼
  │    api/*.json (committed snapshots / GitHub Pages)
  │      │
  │      │ (10 min edge cache: daily datasets)
  │      ▼
  └──► Cloudflare Worker: sxcran-api (sxcran-worker/)
         ├── Live edge-cached JSON (top-notices, latest-docs, overview, holidays)
         ├── Streaming PDF proxy (24 hr edge cache)
         └── Passthrough proxy for static GitHub Pages datasets
```

1. **Collection:** `sxcran/sxcran_api_client.py` fetches data directly from `sxcran.ac.in` using only the Python standard library. It handles both internal JSON endpoints and structured HTML parsing, normalizes records into consistent shapes, and strips inline PDF payloads in favor of direct download URLs.
2. **Scheduling:** Two GitHub Actions workflows split updates by how frequently the underlying content changes—fast polling for notices and marquee documents, and a daily run for slower-moving reference data.
3. **Storage & History:** Generated JSON files live under `api/`. Workflows commit only when the file contents actually change, keeping the Git history focused on real upstream updates (with `overview.json` refreshing its `fetched_at` timestamp daily).
4. **Edge Delivery (Cloudflare Worker):** The companion `sxcran-api` Worker sits in front as a single unified layer—fetching lightweight live endpoints directly from `sxcran.ac.in` with edge caching, streaming notice PDFs without buffering base64 blobs, and proxying the daily static JSON datasets published from this repository via GitHub Pages.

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
├── sxcran/
│   └── sxcran_api_client.py       # Python collector & normalization module
└── sxcran-worker/                 # Companion Cloudflare Worker (sxcran-api)
    ├── src/
    │   └── index.js               # Edge router, cache layer & PDF/JSON proxies
    └── wrangler.jsonc             # Worker configuration & observability settings
```

## Published Datasets

| Dataset | Upstream Source | What It Contains | Git Sync Cadence | Worker Source & Cache |
| :--- | :--- | :--- | :--- | :--- |
| `top-notices.json` | `POST /Home/ShowTopNotice` | Latest college notices with plain text, HTML description, date, department, filename, and direct PDF download URL (`has_embedded_pdf` flag instead of inline base64 data) | Every 10 minutes | Live (`5 min` edge cache) |
| `latest-docs.json` | `/` & `/InformationCorner/Announcement` | Homepage marquee notices alongside static announcement document links | Every 10 minutes | Live (`5 min` edge cache) |
| `overview.json` | `/` | Site title, homepage statistics, marquee notices, discovered site routes, and the UTC `fetched_at` timestamp | Daily (`02:00 UTC`) | Live (`20 min` edge cache) |
| `holidays.json` | `GET /Home/ShowHolidayList` | Academic/college holiday calendar with year, month, occasion, date, day names, and duration | Daily (`02:00 UTC`) | Live (`1 hr` edge cache) |
| `question-bank.json` | `/Examination/GetTree` | Complete question bank represented as both a flat list of files and a nested folder tree | Daily (`02:00 UTC`) | GitHub Pages proxy (`10 min` cache) |
| `syllabus.json` | `/Academics/UGSyllabus` & `/Academics/PGSyllabus` | UG and PG syllabus document links grouped by level, session, year, and stream | Daily (`02:00 UTC`) | GitHub Pages proxy (`10 min` cache) |
| `faculty.json` | `/Academics/FacultyList` | Faculty profiles aggregated across department pages (name, qualification, designation, subject, department, photo URL) | Daily (`02:00 UTC`) | GitHub Pages proxy (`10 min` cache) |
| `directory.json` | `/Contact/TelDirectory` | Official college telephone directory mapping departments to contact numbers | Daily (`02:00 UTC`) | GitHub Pages proxy (`10 min` cache) |
| `fees.json` | `/Admission/` | Structured course fee tables (by category, degree, and quota) plus online application fees | Daily (`02:00 UTC`) | GitHub Pages proxy (`10 min` cache) |
| `clubs.json` | `/Clubs/` | Summaries, paragraphs, documents, activities, images, and tables across the college's clubs and societies | Daily (`02:00 UTC`) | GitHub Pages proxy (`10 min` cache) |

## Collector Design

`sxcran/sxcran_api_client.py` is implemented with zero third-party dependencies, relying solely on Python 3.12's standard library (`urllib`, `html`, `re`, `json`, `concurrent.futures`, and `http.cookiejar`). Key characteristics:

- **Hybrid data sourcing:** Combines internal JSON endpoints (such as `/Home/ShowTopNotice`, `/Home/ShowHolidayList`, and `/Examination/GetTree`) with HTML scraping for pages that do not expose a JSON feed.
- **Notice normalization:** Strips HTML tags to provide plain-text descriptions alongside original HTML, replaces embedded base64 PDF data with `/Home/GetFile?id=<id>` download links, and records whether a PDF was embedded.
- **Scope boundary:** The module also contains helper routines for additional public endpoints (for example, programmes, guest faculty, non-teaching staff, research papers, PhD guidance, and full notice archives) as well as legacy student-portal parsing logic. None of the authenticated or non-scheduled routines are executed by this repository's workflows, and no private data is stored here.

## Cloudflare Worker Architecture

The companion `sxcran-api` Worker (`sxcran-worker/src/index.js`) is a zero-dependency Cloudflare Worker designed around edge caching and runtime constraints:

- **Edge caching via Cache API:** Stores canonical JSON responses with per-resource TTLs (`5 min` for notices/docs, `20 min` for overview, `1 hr` for holidays, `10 min` for GitHub Pages passthrough, and `24 hr` for immutable notice PDFs). Responses report `X-Cache` (`HIT`/`MISS`) and `X-Source` (`live`/`github-pages`).
- **Live vs. static split:** Fast, lightweight endpoints are fetched directly from `sxcran.ac.in` (with a 15-second upstream timeout), while larger or multi-page scrapes are served as a streamed passthrough from the daily GitHub Pages snapshots (`atulsahu778.github.io/sxcran-api-data/api`).
- **Streaming PDF proxy:** Forwards notice PDFs from `sxcran.ac.in/Home/GetFile?id=<id>` directly to the caller and caches them for 24 hours without embedding base64 payloads in JSON.
- **Cross-origin & read-only design:** Allows only `GET`, `HEAD`, and `OPTIONS` with permissive CORS headers, and includes service metadata and health endpoints (`/` / `/api` and `/api/health`).
- **Observability:** Configured in `wrangler.jsonc` with Cloudflare Workers observability enabled—full invocation logging (`head_sampling_rate: 1`) and sampled tracing (`head_sampling_rate: 0.1`)—alongside structured JSON logs for upstream fetch statuses and durations.
- **Intentional exclusions:** Full `/Home/ShowNoticeEvents` (~156 MB raw) and `/Examination/ShowExam` (~57 MB raw) are intentionally omitted from the Worker because they embed base64 PDFs directly in JSON and exceed Worker memory and CPU limits.

## Automation Architecture

- **`sync-notices.yml`** runs every 10 minutes (`*/10 * * * *`) to keep time-sensitive data (`top-notices.json` and `latest-docs.json`) fresh.
- **`sync.yml`** runs once daily at `02:00 UTC` (`07:30 AM IST`, `0 2 * * *`) to refresh the remaining eight datasets in `api/`.

Both workflows run on GitHub-hosted Ubuntu runners with Python 3.12 and skip committing when no file bytes have changed.

## Limitations & Notes

- Because both the Python collector and the live Worker routes depend on `sxcran.ac.in`'s current HTML layout and internal endpoints, upstream redesigns or outages can temporarily halt updates or alter parsed fields.
- Only data that is publicly accessible without authentication is mirrored in `api/` or served by the Worker.
- Heavy raw endpoints containing inline base64 PDFs are excluded from live Worker execution.
- All timestamps in `overview.json` are recorded in UTC.
