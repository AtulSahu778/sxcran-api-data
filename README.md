# SXC Ranchi Public API Data (`sxcran-api-data`)

Auto-synced, publicly available JSON datasets from St. Xavier's College, Ranchi (`sxcran.ac.in`), powered by a zero-dependency Python CLI client and GitHub Actions.

> **Disclaimer:** This is an unofficial project that mirrors only publicly accessible information from `sxcran.ac.in`. No private, authenticated, or student portal data is stored in this repository.

## Repository Structure

```text
sxcran-api-data/
├── .github/
│   └── workflows/
│       ├── sync-notices.yml       # Fast sync every 10 minutes
│       └── sync.yml               # Full daily sync at 02:00 UTC (07:30 IST)
├── api/
│   ├── clubs.json                 # College clubs & societies
│   ├── directory.json             # Combined directory export
│   ├── faculty.json               # Faculty directory
│   ├── fees.json                  # Fee structure data
│   ├── holidays.json              # Holiday calendar
│   ├── latest-docs.json           # Latest marquee documents
│   ├── overview.json              # Site overview & sync metadata
│   ├── question-bank.json         # Question bank links
│   ├── syllabus.json              # UG & PG syllabus links
│   └── top-notices.json           # Latest college notices
└── sxcran/
    └── sxcran_api_client.py       # Zero-dependency public scraper/client CLI
```

## Public JSON Endpoints

All files are served directly as static JSON from GitHub Raw:

Base URL:
`https://raw.githubusercontent.com/AtulSahu778/sxcran-api-data/main/api/`

| File | Description | Sync Schedule |
| :--- | :--- | :--- |
| `top-notices.json` | Latest college notices | Every 10 minutes |
| `latest-docs.json` | Latest marquee documents | Every 10 minutes |
| `overview.json` | Site overview & metadata | Daily (`02:00 UTC`) |
| `holidays.json` | Holiday calendar | Daily (`02:00 UTC`) |
| `question-bank.json` | Question bank links | Daily (`02:00 UTC`) |
| `syllabus.json` | UG & PG syllabus links | Daily (`02:00 UTC`) |
| `faculty.json` | Faculty directory | Daily (`02:00 UTC`) |
| `directory.json` | Combined directory export | Daily (`02:00 UTC`) |
| `fees.json` | Fee structure data | Daily (`02:00 UTC`) |
| `clubs.json` | Clubs & societies | Daily (`02:00 UTC`) |

### Example Usage (`fetch`)

```js
const BASE_URL = "https://raw.githubusercontent.com/AtulSahu778/sxcran-api-data/main/api";

const res = await fetch(`${BASE_URL}/top-notices.json`);
const notices = await res.json();
console.log(notices);
```

## CLI Usage

Requires Python 3.12+ (standard library only — no external packages needed).

```bash
python sxcran/sxcran_api_client.py overview -o api/overview.json
python sxcran/sxcran_api_client.py top-notices -o api/top-notices.json
python sxcran/sxcran_api_client.py latest-docs -o api/latest-docs.json
python sxcran/sxcran_api_client.py holidays -o api/holidays.json
python sxcran/sxcran_api_client.py question-bank -o api/question-bank.json
python sxcran/sxcran_api_client.py syllabus -o api/syllabus.json
python sxcran/sxcran_api_client.py faculty -o api/faculty.json
python sxcran/sxcran_api_client.py directory -o api/directory.json
python sxcran/sxcran_api_client.py fees -o api/fees.json
python sxcran/sxcran_api_client.py clubs -o api/clubs.json
```

## Automated Sync Workflows

- **`sync-notices.yml`** — Runs every 10 minutes (`*/10 * * * *`) to update `api/top-notices.json` and `api/latest-docs.json`.
- **`sync.yml`** — Runs once daily at `02:00 UTC` / `07:30 AM IST` (`0 2 * * *`) to update the remaining JSON files in `api/`.

Both workflows also support manual triggering via `workflow_dispatch` from the Actions tab and only commit when file contents actually change.
