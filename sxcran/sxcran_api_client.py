"""St. Xavier's College, Ranchi (sxcran.ac.in) reverse-engineered API client.

Zero-dependency Python client wrapping both the discovered hidden JSON endpoints
and structured HTML pages:

  - POST /Home/ShowNoticeEvents     -> College notices & events (PDF base64 stripped)
  - POST /Examination/ShowExam      -> Examination notices (PDF base64 stripped)
  - GET  /Home/ShowHolidayList      -> Holiday calendar
  - GET  /Home/GetFile?id=<id>      -> Direct PDF download URL for any notice
  - GET  /                          -> Stats, marquee notices, motto, site routes
  - GET  /Academics/Programmes      -> Programme tables

Usage:
    python sxcran_api_client.py holidays
    python sxcran_api_client.py overview
    python sxcran_api_client.py programmes
    python sxcran_api_client.py notices --limit 10
    python sxcran_api_client.py exam-notices --limit 10
    python sxcran_api_client.py all -o sxcran_data.json
"""

from __future__ import annotations

import argparse
import html as html_lib
import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_URL = "https://sxcran.ac.in"
STUDENT_PORTAL_BASE = "https://www.sxcran.org/Student/"
STUDENT_LOGIN_URL = "https://www.sxcran.org/Student/login.aspx"
STUDENT_LOGOFF_URL = "https://www.sxcran.org/Student/logoff.aspx"
USER_AGENT = "Mozilla/5.0 (compatible; antigravity-sxcran-api/1.0)"
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# All routes discovered from StudentDefault.aspx ("Student Pannel Home")
STUDENT_PORTAL_ROUTES: dict[str, dict[str, Any]] = {
    "home": {"label": "Student Panel Home", "category": "account", "href": "StudentDefault.aspx", "url": f"{STUDENT_PORTAL_BASE}StudentDefault.aspx", "auth": True},
    "profile": {"label": "My Profile", "category": "profile", "href": "StuProfile.aspx", "url": f"{STUDENT_PORTAL_BASE}StuProfile.aspx", "auth": True},
    "contact-update": {"label": "Mobile & Email Update", "category": "profile", "href": "UpdateMobileEMail.aspx", "url": f"{STUDENT_PORTAL_BASE}UpdateMobileEMail.aspx", "auth": True},
    "change-password": {"label": "Change Password", "category": "account", "href": "ChangePassword.aspx", "url": f"{STUDENT_PORTAL_BASE}ChangePassword.aspx", "auth": True},
    "logout": {"label": "Logout", "category": "account", "href": "logoff.aspx", "url": STUDENT_LOGOFF_URL, "auth": True},
    "paper-taken": {"label": "Paper Taken Details", "category": "academics", "href": "StuPaperTaken.aspx", "url": f"{STUDENT_PORTAL_BASE}StuPaperTaken.aspx", "auth": True},
    "choose-generic": {"label": "Choose Generic For SEM-III & VI", "category": "academics", "href": "ChooseGeneric.aspx", "url": f"{STUDENT_PORTAL_BASE}ChooseGeneric.aspx", "auth": True},
    "registration-slip": {"label": "Download Registration Slip", "category": "academics", "href": "StuRegistrationCard.aspx", "url": f"{STUDENT_PORTAL_BASE}StuRegistrationCard.aspx", "auth": True},
    "leave-details": {"label": "Leave Application Details", "category": "academics", "href": "StuLeaveDetails.aspx", "url": f"{STUDENT_PORTAL_BASE}StuLeaveDetails.aspx", "auth": True},
    "leave-form-pdf": {"label": "Leave Application Format (PDF)", "category": "academics", "href": "Doc/Student_Leave_Application_Form.pdf", "url": f"{STUDENT_PORTAL_BASE}Doc/Student_Leave_Application_Form.pdf", "auth": False},
    "result": {"label": "View Semester Result", "category": "results", "href": "StuResult.aspx", "url": f"{STUDENT_PORTAL_BASE}StuResult.aspx", "auth": True},
    "mid-sem-marks": {"label": "View Mid Semester Marks", "category": "results", "href": "StuMidSemMarks", "url": f"{STUDENT_PORTAL_BASE}StuMidSemMarks", "auth": True},
    "old-attendance": {"label": "View Old Attendance", "category": "attendance", "href": "StuAtteandance", "url": f"{STUDENT_PORTAL_BASE}StuAtteandance", "auth": True},
    "new-attendance": {"label": "View New Attendance", "category": "attendance", "href": "StuNewAttandance", "url": f"{STUDENT_PORTAL_BASE}StuNewAttandance", "auth": True},
    "admit-card": {"label": "Download Admit Card", "category": "exams", "href": "StuAdmitCard.aspx", "url": f"{STUDENT_PORTAL_BASE}StuAdmitCard.aspx", "auth": True},
    "admit-card-spl-ge": {"label": "Download Admit Card Special GE", "category": "exams", "href": "StuAdmitSplGECard.aspx", "url": f"{STUDENT_PORTAL_BASE}StuAdmitSplGECard.aspx", "auth": True},
    "seat-plan": {"label": "Examination Seat Plan", "category": "exams", "href": "https://www.sxcran.org/Conovacation/frmExamSch.aspx", "url": "https://www.sxcran.org/Conovacation/frmExamSch.aspx", "auth": False},
    "scrutiny-apply": {"label": "Apply For Scrutiny", "category": "exams", "href": "StuScrutiny.aspx", "url": f"{STUDENT_PORTAL_BASE}StuScrutiny.aspx", "auth": True},
    "scrutiny-status": {"label": "Check Scrutiny Status", "category": "exams", "href": "StuScrutinyStatus.aspx", "url": f"{STUDENT_PORTAL_BASE}StuScrutinyStatus.aspx", "auth": True},
    "repeater-form": {"label": "Fill Repeater Form UG/PG", "category": "exams", "href": "StuRepeaterForm.aspx", "url": f"{STUDENT_PORTAL_BASE}StuRepeaterForm.aspx", "auth": True},
    "after-sixth-sem-form": {"label": "Fill Form (After 6th Sem)", "category": "exams", "href": "frmAppFrom_afterSIxthSem.aspx", "url": f"{STUDENT_PORTAL_BASE}frmAppFrom_afterSIxthSem.aspx", "auth": True},
    "grievance": {"label": "Grievance Redressal Form", "category": "exams", "href": "ResultQuery.aspx", "url": f"{STUDENT_PORTAL_BASE}ResultQuery.aspx", "auth": True},
    "fee-pay": {"label": "Online Fee Payment", "category": "fees", "href": "ColFeePay.aspx", "url": f"{STUDENT_PORTAL_BASE}ColFeePay.aspx", "auth": True},
    "fee-history": {"label": "Fee Payment History", "category": "fees", "href": "FeePayHistory.aspx", "url": f"{STUDENT_PORTAL_BASE}FeePayHistory.aspx", "auth": True},
    "fee-terms": {"label": "Fee Payment Terms & Condition", "category": "fees", "href": "TermsCondition.aspx", "url": f"{STUDENT_PORTAL_BASE}TermsCondition.aspx", "auth": True},
    "notices": {"label": "Notice Board", "category": "notices", "href": "StuNoticeBoard.aspx", "url": f"{STUDENT_PORTAL_BASE}StuNoticeBoard.aspx", "auth": True},
    "feedback-professors": {"label": "Feedback on Professors", "category": "services", "href": "StuFeedBack.aspx", "url": f"{STUDENT_PORTAL_BASE}StuFeedBack.aspx", "auth": True},
    "feedback-curriculum": {"label": "Feedback on Curriculum", "category": "services", "href": "StuFeedbackCurriculum.aspx", "url": f"{STUDENT_PORTAL_BASE}StuFeedbackCurriculum.aspx", "auth": True},
    "vehicle-pass": {"label": "Online Vehicle Pass", "category": "services", "href": "https://www.sxcran.org/frmVehiclePass", "url": "https://www.sxcran.org/frmVehiclePass", "auth": False},
    "gym": {"label": "Apply for Gym Membership", "category": "services", "href": "https://www.sxcran.org/SxcGym/SxcGym.aspx", "url": "https://www.sxcran.org/SxcGym/SxcGym.aspx", "auth": False},
    "billiards-apply": {"label": "Apply for Billiards Membership", "category": "services", "href": "StuBillMemberShip.aspx", "url": f"{STUDENT_PORTAL_BASE}StuBillMemberShip.aspx", "auth": True},
    "billiards-renew": {"label": "Renewal Billiards Membership", "category": "services", "href": "StuBillMemberRenewal.aspx", "url": f"{STUDENT_PORTAL_BASE}StuBillMemberRenewal.aspx", "auth": True},
    "billiards-receipt": {"label": "Download Billiards Payment Receipt", "category": "services", "href": "StuBillMemberReceipt.aspx", "url": f"{STUDENT_PORTAL_BASE}StuBillMemberReceipt.aspx", "auth": True},
}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _extract_hidden_inputs(page_html: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for m in re.finditer(r'<input[^>]+type=["\']hidden["\'][^>]*>', page_html, re.I):
        tag = m.group(0)
        nm = re.search(r'name=["\']([^"\']+)["\']', tag, re.I)
        vm = re.search(r'value=["\']([^"\']*)["\']', tag, re.I)
        if nm:
            fields[nm.group(1)] = html_lib.unescape(vm.group(1)) if vm else ""
    return fields


def _extract_dashboard_info(page_html: str, page_url: str) -> dict[str, Any]:
    title_m = re.search(r"<title[^>]*>([\s\S]*?)</title>", page_html, re.I)
    title = _strip_html(title_m.group(1)) if title_m else None

    seen: set[str] = set()
    links: list[dict[str, str]] = []
    for m in re.finditer(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>([\s\S]*?)</a>', page_html, re.I):
        href = html_lib.unescape(m.group(1)).strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        abs_link = urllib.parse.urljoin(page_url, href)
        if abs_link in seen:
            continue
        seen.add(abs_link)
        label = _strip_html(m.group(2)) or href
        links.append({"label": label, "href": href, "url": abs_link})

    return {
        "url": page_url,
        "title": title,
        "route_count": len(links),
        "routes": links,
    }


def _parse_student_page(page_html: str, page_url: str) -> dict[str, Any]:
    """Generic parser for authenticated ASP.NET WebForms student portal pages."""
    title_m = re.search(r"<title[^>]*>([\s\S]*?)</title>", page_html, re.I)
    title = _strip_html(title_m.group(1)) if title_m else None

    # Extract HTML tables (skip empty layout tables)
    tables: list[dict[str, Any]] = []
    for tbl_m in re.finditer(r"<table[^>]*>([\s\S]*?)</table>", page_html, re.I):
        tbl_html = tbl_m.group(1)
        row_matches = re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", tbl_html, re.I)
        if not row_matches:
            continue
        parsed_rows: list[list[str]] = []
        headers: list[str] = []
        for idx, tr in enumerate(row_matches):
            th_cells = re.findall(r"<th[^>]*>([\s\S]*?)</th>", tr, re.I)
            td_cells = re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr, re.I)
            if th_cells and not headers:
                headers = [_strip_html(c) for c in th_cells]
                continue
            if td_cells:
                row = [_strip_html(c) for c in td_cells]
                if any(row):
                    if idx == 0 and not headers:
                        headers = row
                    else:
                        parsed_rows.append(row)
        if headers or parsed_rows:
            tables.append({"headers": headers, "rows": parsed_rows})

    # Extract ASP.NET WebForms labeled span/input values
    fields: dict[str, str] = {}
    for m in re.finditer(
        r'<span[^>]+id=["\']([^"\']*lbl[^"\']*)["\'][^>]*>([\s\S]*?)</span>',
        page_html,
        re.I,
    ):
        key = m.group(1)
        val = _strip_html(m.group(2))
        if val:
            fields[key] = val
    for m in re.finditer(r"<input[^>]+>", page_html, re.I):
        tag = m.group(0)
        tm = re.search(r'type=["\']([^"\']+)["\']', tag, re.I)
        itype = (tm.group(1) if tm else "text").lower()
        if itype in ("hidden", "submit", "button", "password", "image"):
            continue
        nm = re.search(r'(?:name|id)=["\']([^"\']+)["\']', tag, re.I)
        vm = re.search(r'value=["\']([^"\']*)["\']', tag, re.I)
        if nm and vm and vm.group(1).strip():
            fields[nm.group(1)] = html_lib.unescape(vm.group(1).strip())

    # Extract relevant download/action links (PDFs, receipts, .aspx actions)
    seen: set[str] = set()
    links: list[dict[str, str]] = []
    for m in re.finditer(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>([\s\S]*?)</a>', page_html, re.I):
        href = html_lib.unescape(m.group(1)).strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        abs_link = urllib.parse.urljoin(page_url, href)
        if abs_link in seen:
            continue
        seen.add(abs_link)
        links.append({"label": _strip_html(m.group(2)) or href, "href": href, "url": abs_link})

    hidden_names = list(_extract_hidden_inputs(page_html).keys())
    return {
        "url": page_url,
        "title": title,
        "table_count": len(tables),
        "tables": tables,
        "fields": fields,
        "links": links,
        "has_viewstate": "__VIEWSTATE" in hidden_names,
    }


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw)
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _abs_url(href: str | None) -> str | None:
    if not href:
        return None
    href = href.strip()
    if href.startswith(("http://", "https://")):
        return href
    if href.startswith("/"):
        return f"{BASE_URL}{href}"
    return f"{BASE_URL}/{href}"


class SxcranClient:
    """Client for https://sxcran.ac.in/."""

    def __init__(self, base_url: str = BASE_URL, timeout: int = 300) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(
        self, path: str, method: str = "GET", timeout: int | None = None
    ) -> bytes:
        url = f"{self.base_url}{path}"
        headers = {"User-Agent": USER_AGENT}
        if method.upper() == "POST":
            headers["Content-Length"] = "0"
            headers["Accept"] = "application/json"
        req = urllib.request.Request(url, method=method.upper(), headers=headers)
        with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
            return resp.read()

    def _get_html(self, path: str, timeout: int = 30) -> str:
        return self._request(path, method="GET", timeout=timeout).decode(
            "utf-8", errors="replace"
        )

    def _get_json(self, path: str, method: str = "GET", timeout: int | None = None) -> Any:
        raw = self._request(path, method=method, timeout=timeout)
        return json.loads(raw.decode("utf-8", errors="replace"))

    def _post_form(
        self, path: str, data: dict[str, str], timeout: int = 30
    ) -> Any:
        url = f"{self.base_url}{path}"
        body = urllib.parse.urlencode(data).encode("utf-8")
        headers = {
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{self.base_url}/Student/AttendanceSummary",
        }
        req = urllib.request.Request(url, data=body, method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    @staticmethod
    def _normalize_notice(row: dict[str, Any]) -> dict[str, Any]:
        notice_id = row.get("id")
        desc_html = row.get("nDescription") or ""
        return {
            "id": notice_id,
            "type": row.get("nType"),
            "date": row.get("approver_Date"),
            "description_text": _strip_html(desc_html),
            "description_html": desc_html,
            "filename": row.get("nFileName"),
            "department": row.get("department"),
            "download_url": (
                f"{BASE_URL}/Home/GetFile?id={notice_id}" if notice_id is not None else None
            ),
            "has_embedded_pdf": bool(row.get("files")),
        }

    def get_top_notices(
        self,
        *,
        search: str | None = None,
        notice_type: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Fast latest notices from the homepage modal (POST /Home/ShowTopNotice)."""
        payload = self._get_json("/Home/ShowTopNotice", method="POST", timeout=30)
        raw_rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        items = [self._normalize_notice(r) for r in raw_rows]
        items = _filter_notices(items, search=search, notice_type=notice_type, limit=limit)
        return {
            "source": f"{self.base_url}/Home/ShowTopNotice",
            "method": "POST",
            "total_available": len(raw_rows),
            "count": len(items),
            "items": items,
        }

    def get_notices(
        self,
        *,
        search: str | None = None,
        notice_type: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        payload = self._get_json("/Home/ShowNoticeEvents", method="POST")
        raw_rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        items = [self._normalize_notice(r) for r in raw_rows]
        items = _filter_notices(items, search=search, notice_type=notice_type, limit=limit)
        return {
            "source": f"{self.base_url}/Home/ShowNoticeEvents",
            "method": "POST",
            "total_available": len(raw_rows),
            "count": len(items),
            "items": items,
        }

    def get_fees(self, *, category: str | None = None, search: str | None = None) -> dict[str, Any]:
        """Fetch structured course fee tables & online application fee from /Admission/*Fee."""
        fee_pages = [
            ("ug", "Undergraduate (NEP)", "/Admission/UGCourseFee", ["degree", "course", "other_gen_bc2", "other_reserved", "jac_gen_bc2", "jac_reserved"]),
            ("pg", "Postgraduate (NEP)", "/Admission/PGCourseFee", ["degree", "course", "gen_bc2", "reserved"]),
            ("vocational", "Self-Finance / Vocational", "/Admission/VocCourseFee", ["degree", "course", "other_gen_bc2", "other_reserved", "jac_gen_bc2", "jac_reserved"]),
            ("bed", "B.Ed. (Professional)", "/Admission/BEdCourseFee", ["degree", "course", "gen_bc2", "bc1_momin", "st_sc"]),
        ]

        def _load_fee_page(spec: tuple[str, str, str, list[str]]) -> list[dict[str, Any]]:
            cat, label, path, keys = spec
            page_html = self._get_html(path)
            tbl_m = re.search(r"<table[\s\S]*?</table>", page_html, re.I)
            if not tbl_m:
                return []
            rows = re.findall(r"<tr[\s\S]*?</tr>", tbl_m.group(0), re.I)
            ncols = len(keys)
            active_spans: dict[int, tuple[str, int]] = {}
            out: list[dict[str, Any]] = []
            # Skip the 2 header rows (Degree/Course/Board... and GEN/BC-II...)
            for tr in rows[2:]:
                raw_cells = re.findall(r"<t[dh]([^>]*)>([\s\S]*?)</t[dh]>", tr, re.I)
                if not raw_cells:
                    continue
                vals = [""] * ncols
                cidx = 0
                col = 0
                while col < ncols:
                    if col in active_spans:
                        v, rem = active_spans[col]
                        vals[col] = v
                        if rem <= 1:
                            del active_spans[col]
                        else:
                            active_spans[col] = (v, rem - 1)
                        col += 1
                        continue
                    if cidx >= len(raw_cells):
                        break
                    attrs, inner = raw_cells[cidx]
                    cidx += 1
                    v = _strip_html(inner)
                    rs_m = re.search(r'rowspan\s*=\s*["\']?(\d+)', attrs, re.I)
                    cs_m = re.search(r'colspan\s*=\s*["\']?(\d+)', attrs, re.I)
                    rowspan = int(rs_m.group(1)) if rs_m else 1
                    colspan = int(cs_m.group(1)) if cs_m else 1
                    for off in range(colspan):
                        t = col + off
                        if t >= ncols:
                            break
                        vals[t] = v
                        if rowspan > 1:
                            active_spans[t] = (v, rowspan - 1)
                    col += colspan
                if any(vals):
                    rec = {keys[i]: vals[i] for i in range(ncols)}
                    out.append({"category": cat, "category_label": label, "source": f"{self.base_url}{path}", **rec})
            return out

        def _load_app_fee() -> list[dict[str, str]]:
            page_html = self._get_html("/Admission/OnlineApplicationFee")
            idx = page_html.find("Online Application Form Fee")
            snippet = page_html[max(0, idx - 100):idx + 3500] if idx != -1 else page_html
            text = _strip_html(snippet)
            items: list[dict[str, str]] = []
            for m in re.finditer(r"((?:Undergraduate|Postgraduate)[^-\n]+?)\s*-\s*(Rs\.\s*[\d,]+/-)", text, re.I):
                items.append({
                    "category": "application",
                    "course": m.group(1).strip(),
                    "fee": m.group(2).strip(),
                    "source": f"{self.base_url}/Admission/OnlineApplicationFee",
                })
            return items

        items: list[dict[str, Any]] = []
        application_fees: list[dict[str, str]] = []
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = [ex.submit(_load_fee_page, spec) for spec in fee_pages]
            app_fut = ex.submit(_load_app_fee)
            for f in futs:
                items.extend(f.result())
            application_fees = app_fut.result()

        if category:
            c_low = category.strip().lower()
            items = [i for i in items if i["category"].lower() == c_low]
        if search:
            q_low = search.strip().lower()
            items = [
                i for i in items
                if q_low in (i.get("course") or "").lower()
                or q_low in (i.get("degree") or "").lower()
                or q_low in (i.get("category_label") or "").lower()
            ]
        return {
            "source": f"{self.base_url}/Admission/",
            "count": len(items),
            "application_fees": application_fees,
            "items": items,
        }

    def get_clubs(self, *, slug: str | None = None, search: str | None = None) -> dict[str, Any]:
        """Fetch all 18 Clubs & Societies pages under /Clubs/*."""
        club_paths = [
            "/Clubs/NCC",
            "/Clubs/NSS",
            "/Clubs/AICUF",
            "/Clubs/Rotaract",
            "/Clubs/XavierTechByteSociety",
            "/Clubs/Finova",
            "/Clubs/GeoClub",
            "/Clubs/TeamShakti",
            "/Clubs/EmpyreanClub",
            "/Clubs/EcoTaskForce",
            "/Clubs/TheScienceClub",
            "/Clubs/MentalHealthClub",
            "/Clubs/TribalCulturalSociety",
            "/Clubs/WomenCell",
            "/Clubs/HindiSahityaParishad",
            "/Clubs/ConstitutionClub",
            "/Clubs/ElectoralLiteracyClub",
            "/Clubs/MicroBiologistsSociety",
        ]

        def _fetch_club(path: str) -> dict[str, Any]:
            c_slug = path.rsplit("/", 1)[-1]
            page_html = self._get_html(path)
            # Extract banner heading
            h1_m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", page_html, re.I)
            name = _strip_html(h1_m.group(1)) if h1_m else c_slug

            # Isolate main content column (after the sidebar col-lg-3)
            main_m = re.search(r"<main[^>]*>([\s\S]*?)</main>", page_html, re.I)
            main_html = main_m.group(1) if main_m else page_html
            col9_m = re.search(r'class="[^"]*col-lg-9[^"]*"[^>]*>([\s\S]*)', main_html, re.I)
            content_html = col9_m.group(1) if col9_m else main_html

            # All meaningful paragraphs inside main content (skip footer/breadcrumb boilerplate)
            paragraphs = [
                _strip_html(p)
                for p in re.findall(r"<p[^>]*>([\s\S]*?)</p>", content_html, re.I)
            ]
            paragraphs = [
                p for p in paragraphs
                if len(p) > 25 and "student life" not in p.lower()
            ]

            # Images inside main content
            images: list[str] = []
            seen_img: set[str] = set()
            for src in re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', content_html, re.I):
                url = _abs_url(src)
                if url and url not in seen_img:
                    seen_img.add(url)
                    images.append(url)

            # Tables inside main content, preserving heading/title and per-row PDF links
            tables: list[dict[str, Any]] = []
            activities: list[dict[str, Any]] = []
            doc_labels_from_tables: dict[str, str] = {}
            for tbl_m in re.finditer(r"<table[^>]*>([\s\S]*?)</table>", content_html, re.I):
                # Look back for nearest heading immediately preceding the table
                before = content_html[max(0, tbl_m.start() - 600):tbl_m.start()]
                hs = re.findall(r"<h[2-6][^>]*>([\s\S]*?)</h[2-6]>", before, re.I)
                tbl_title = _strip_html(hs[-1]) if hs else None

                row_matches = re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", tbl_m.group(1), re.I)
                if not row_matches:
                    continue
                headers: list[str] = []
                rows: list[list[str]] = []
                row_links: list[list[dict[str, str]]] = []
                for idx, tr in enumerate(row_matches):
                    ths = re.findall(r"<th[^>]*>([\s\S]*?)</th>", tr, re.I)
                    tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr, re.I)
                    if ths and not headers:
                        headers = [_strip_html(c) for c in ths]
                    elif tds:
                        vals = [_strip_html(c) for c in tds]
                        if not any(vals):
                            continue
                        if idx == 0 and not headers:
                            headers = vals
                            continue
                        rows.append(vals)
                        links_in_row: list[dict[str, str]] = []
                        for a_m in re.finditer(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>([\s\S]*?)</a>', tr, re.I):
                            href = html_lib.unescape(a_m.group(1)).strip()
                            u = _abs_url(href)
                            if u and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                                lbl = _strip_html(a_m.group(2)) or href.rsplit("/", 1)[-1]
                                links_in_row.append({"label": lbl, "url": u})
                                if u.lower().endswith(".pdf") and len(vals) >= 2:
                                    doc_labels_from_tables[u] = vals[1] if len(vals) >= 3 else vals[0]
                        row_links.append(links_in_row)

                        # Heuristic: detect activity/report tables
                        h_join = " ".join(headers).lower()
                        if any(k in h_join for k in ("activity", "event", "report", "month", "program")):
                            pdf_url = next((lk["url"] for lk in links_in_row if ".pdf" in lk["url"].lower()), None)
                            if pdf_url or (len(vals) >= 2 and vals[1]):
                                activities.append({
                                    "date": vals[0] if len(vals) >= 1 else None,
                                    "title": vals[1] if len(vals) >= 2 else vals[0],
                                    "report_url": pdf_url,
                                })

                if headers or rows:
                    tables.append({
                        "title": tbl_title,
                        "headers": headers,
                        "rows": rows,
                        "row_links": row_links,
                    })

            # PDFs/documents inside main content (enriched with activity titles when available)
            seen_pdf: set[str] = set()
            documents: list[dict[str, str]] = []
            for m in re.finditer(r'<a[^>]+href=["\']([^"\']*\.pdf[^"\']*)["\'][^>]*>([\s\S]*?)</a>', content_html, re.I):
                href = html_lib.unescape(m.group(1)).strip()
                url = _abs_url(href)
                if not url or url in seen_pdf:
                    continue
                seen_pdf.add(url)
                raw_label = _strip_html(m.group(2)) or href.rsplit("/", 1)[-1]
                label = doc_labels_from_tables.get(url) if raw_label.lower() in ("view", "download", "click here") else raw_label
                documents.append({"label": label or raw_label, "url": url})

            return {
                "slug": c_slug,
                "name": name,
                "url": f"{self.base_url}{path}",
                "summary": paragraphs[0] if paragraphs else None,
                "paragraphs": paragraphs,
                "document_count": len(documents),
                "documents": documents,
                "activity_count": len(activities),
                "activities": activities,
                "images": images,
                "table_count": len(tables),
                "tables": tables,
            }

        target_paths = club_paths
        if slug:
            s_low = slug.strip().lower()
            target_paths = [p for p in club_paths if p.rsplit("/", 1)[-1].lower() == s_low]

        items: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(_fetch_club, p) for p in target_paths]
            for f in futs:
                items.append(f.result())

        if search:
            q_low = search.strip().lower()
            items = [
                c for c in items
                if q_low in (c.get("name") or "").lower()
                or q_low in (c.get("slug") or "").lower()
                or q_low in (c.get("summary") or "").lower()
            ]
        return {
            "source": f"{self.base_url}/Clubs/",
            "count": len(items),
            "items": items,
        }

    def get_exam_notices(
        self,
        *,
        search: str | None = None,
        notice_type: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        payload = self._get_json("/Examination/ShowExam", method="POST")
        raw_rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        items = [self._normalize_notice(r) for r in raw_rows]
        items = _filter_notices(items, search=search, notice_type=notice_type, limit=limit)
        return {
            "source": f"{self.base_url}/Examination/ShowExam",
            "method": "POST",
            "total_available": len(raw_rows),
            "count": len(items),
            "items": items,
        }

    def get_holidays(
        self, *, year: str | None = None, month: str | None = None
    ) -> dict[str, Any]:
        payload = self._get_json("/Home/ShowHolidayList", method="GET", timeout=30)
        raw_rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        items = [
            {
                "sn": r.get("sn"),
                "year": r.get("years"),
                "month": r.get("monthName"),
                "occasion": r.get("holidayFor"),
                "date": r.get("dates"),
                "days": r.get("days"),
                "no_of_days": r.get("noOfDays"),
            }
            for r in raw_rows
        ]
        if year:
            items = [i for i in items if str(i["year"]) == str(year)]
        if month:
            m_low = month.lower()
            items = [i for i in items if m_low in str(i["month"] or "").lower()]
        return {
            "source": f"{self.base_url}/Home/ShowHolidayList",
            "method": "GET",
            "total_available": len(raw_rows),
            "count": len(items),
            "items": items,
        }

    def get_overview(self) -> dict[str, Any]:
        page = self._get_html("/")

        stats: list[dict[str, str]] = []
        for m in re.finditer(
            r'data-num="([^"]+)"[^>]*>[\s\S]*?</h2[^>]*>\s*<p[^>]*>([\s\S]*?)</p>',
            page,
            re.I,
        ):
            stats.append(
                {
                    "value": m.group(1).strip(),
                    "label": _strip_html(m.group(2)),
                }
            )

        # Extract unique marquee notice links (from "Notices & Events" / "Latest Notices")
        seen_marquee: set[str] = set()
        latest_notices: list[dict[str, Any]] = []
        for mq in re.finditer(r"<marquee[\s\S]*?</marquee>", page, re.I):
            for a in re.finditer(
                r'<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>', mq.group(0), re.I
            ):
                href, inner = a.group(1), a.group(2)
                title = _strip_html(inner)
                url = _abs_url(href)
                if not title or not url or url in seen_marquee:
                    continue
                seen_marquee.add(url)
                latest_notices.append({"title": title, "url": url})

        routes = sorted(
            set(re.findall(r'href="(/[A-Z][a-zA-Z]+/[a-zA-Z0-9_]+[^"]*)"', page))
        )

        title_m = re.search(r"<title>([\s\S]*?)</title>", page, re.I)

        return {
            "source": f"{self.base_url}/",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "title": _strip_html(title_m.group(1)) if title_m else "St. Xavier's College, Ranchi",
            "stats": stats,
            "latest_notices": latest_notices,
            "routes_count": len(routes),
            "routes": routes,
        }

    def get_programmes(self) -> dict[str, Any]:
        page = self._get_html("/Academics/Programmes")
        tables: list[dict[str, Any]] = []
        for idx, tbl in enumerate(
            re.finditer(r"<table[\s\S]*?</table>", page, re.I), start=1
        ):
            table_html = tbl.group(0)
            rows: list[list[str]] = []
            for tr in re.finditer(r"<tr[\s\S]*?</tr>", table_html, re.I):
                cells = [
                    _strip_html(c)
                    for c in re.findall(r"<t[dh][^>]*>([\s\S]*?)</t[dh]>", tr.group(0), re.I)
                ]
                if any(cells):
                    rows.append(cells)
            if not rows:
                continue
            headers = rows[0]
            data_rows = rows[1:] if len(rows) > 1 else []
            tables.append(
                {
                    "table_index": idx,
                    "headers": headers,
                    "row_count": len(data_rows),
                    "rows": data_rows,
                }
            )
        return {
            "source": f"{self.base_url}/Academics/Programmes",
            "table_count": len(tables),
            "tables": tables,
        }

    def get_syllabus(
        self,
        *,
        level: str | None = None,
        session: str | None = None,
        stream: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        """Parse UG & PG syllabus PDF links from /Academics/UGSyllabus and /Academics/PGSyllabus."""
        pages = [
            ("UG", "/Academics/UGSyllabus"),
            ("PG", "/Academics/PGSyllabus"),
        ]
        if level:
            lv = level.strip().upper()
            pages = [p for p in pages if p[0] == lv]

        items: list[dict[str, Any]] = []
        for lv, path in pages:
            page_html = self._get_html(path)
            for tbl_m in re.finditer(r"<table[\s\S]*?</table>", page_html, re.I):
                tbl_html = tbl_m.group(0)
                if "/doc/Syllabus/" not in tbl_html:
                    continue

                # Extract session label ("Implemented from 2026-30 ...") preceding the table
                before_txt = _strip_html(page_html[max(0, tbl_m.start() - 350) : tbl_m.start()])
                sess_m = re.search(
                    r"Implemented from\s+([0-9]{4}(?:-[0-9]{2,4})?)", before_txt, re.I
                )
                tbl_session = sess_m.group(1) if sess_m else ""

                headers = [
                    _strip_html(h) for h in re.findall(r"<th[^>]*>([\s\S]*?)</th>", tbl_html, re.I)
                ]
                for tr_m in re.finditer(r"<tr[^>]*>([\s\S]*?)</tr>", tbl_html, re.I):
                    tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr_m.group(1), re.I)
                    for col_idx, td_inner in enumerate(tds):
                        for a_m in re.finditer(
                            r'<a[^>]+href="([^"]*/doc/Syllabus/[^"]*)"[^>]*>([\s\S]*?)</a>',
                            td_inner,
                            re.I,
                        ):
                            href = a_m.group(1).strip()
                            title = _strip_html(a_m.group(2)) or href.rsplit("/", 1)[-1]
                            col_stream = (
                                headers[col_idx]
                                if col_idx < len(headers) and headers[col_idx]
                                else ("VAC / Common" if "VAC_" in href else "General")
                            )
                            item_session = tbl_session
                            if not item_session:
                                yr_m = re.search(r"/doc/Syllabus/([0-9]{4})/", href, re.I)
                                item_session = yr_m.group(1) if yr_m else ""
                            yr_only_m = re.search(r"/doc/Syllabus/([0-9]{4})/", href, re.I)
                            items.append(
                                {
                                    "level": lv,
                                    "session": item_session or None,
                                    "year": yr_only_m.group(1) if yr_only_m else None,
                                    "stream": col_stream,
                                    "title": title,
                                    "path": href,
                                    "url": _abs_url(href),
                                }
                            )

        # Deduplicate while preserving order
        seen: set[tuple[str, str]] = set()
        deduped: list[dict[str, Any]] = []
        for it in items:
            key = (it["level"], it["path"])
            if key in seen:
                continue
            seen.add(key)
            deduped.append(it)

        filtered = deduped
        if session:
            s_low = session.strip().lower()
            filtered = [i for i in filtered if s_low in str(i.get("session") or "").lower()]
        if stream:
            st_low = stream.strip().lower()
            filtered = [i for i in filtered if st_low in str(i.get("stream") or "").lower()]
        if search:
            q_low = search.strip().lower()
            filtered = [
                i
                for i in filtered
                if q_low in (i.get("title") or "").lower()
                or q_low in (i.get("stream") or "").lower()
                or q_low in (i.get("session") or "").lower()
                or q_low in (i.get("path") or "").lower()
            ]

        return {
            "source": f"{self.base_url}/Academics/UGSyllabus & /Academics/PGSyllabus",
            "total_available": len(deduped),
            "count": len(filtered),
            "items": filtered,
        }

    def get_faculty_departments(self) -> dict[str, Any]:
        page = self._get_html("/Academics/FacultyList")
        departments: list[dict[str, str]] = []
        seen: set[str] = set()
        for m in re.finditer(r'<a[^>]+href="(/Faculty/[^"]+)"[^>]*>', page, re.I):
            href = m.group(1).strip()
            if href in seen:
                continue
            seen.add(href)
            slug = href.rsplit("/", 1)[-1]
            departments.append({"path": href, "url": _abs_url(href) or href, "slug": slug})
        return {
            "source": f"{self.base_url}/Academics/FacultyList",
            "count": len(departments),
            "departments": departments,
        }

    def _parse_faculty_page(self, path: str) -> list[dict[str, Any]]:
        page = self._get_html(path)
        heading_m = re.search(r"<h3[^>]*>([\s\S]*?)</h3>", page, re.I)
        department = (
            _strip_html(heading_m.group(1)).replace("/ Faculty List", "").strip()
            if heading_m
            else path.rsplit("/", 1)[-1]
        )

        members: list[dict[str, Any]] = []
        for card_m in re.finditer(
            r'<div class="card"[^>]*>([\s\S]*?)</div>\s*</div>', page, re.I
        ):
            block = card_m.group(1)
            img_m = re.search(r'<img[^>]+src="([^"]+)"', block, re.I)
            p_tags = [_strip_html(p) for p in re.findall(r"<p[^>]*>([\s\S]*?)</p>", block, re.I)]
            p_tags = [p for p in p_tags if p and p.lower() != "view profile"]
            if not p_tags:
                continue

            name = p_tags[0]
            qualification = ""
            designation = ""
            subject = ""
            for p in p_tags[1:]:
                p_low = p.lower()
                if p_low.startswith("designation:"):
                    designation = p.split(":", 1)[1].strip()
                elif p_low.startswith("subject:"):
                    subject = p.split(":", 1)[1].strip()
                elif not qualification:
                    qualification = p.strip("() ")

            members.append(
                {
                    "name": name,
                    "qualification": qualification or None,
                    "designation": designation or None,
                    "subject": subject or None,
                    "department": department,
                    "source_path": path,
                    "photo_url": _abs_url(img_m.group(1)) if img_m else None,
                }
            )
        return members

    def get_faculty(self, department_path: str | None = None) -> dict[str, Any]:
        if department_path:
            path = department_path if department_path.startswith("/") else f"/Faculty/{department_path}"
            members = self._parse_faculty_page(path)
            return {
                "source": f"{self.base_url}{path}",
                "departments_scraped": 1,
                "count": len(members),
                "items": members,
            }

        depts = self.get_faculty_departments()["departments"]
        members_all: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []

        with ThreadPoolExecutor(max_workers=6) as pool:
            future_map = {
                pool.submit(self._parse_faculty_page, d["path"]): d["path"] for d in depts
            }
            for fut in as_completed(future_map):
                d_path = future_map[fut]
                try:
                    members_all.extend(fut.result())
                except Exception as exc:  # noqa: BLE001
                    errors.append({"path": d_path, "error": str(exc)})

        members_all.sort(key=lambda m: (m["department"] or "", m["name"] or ""))
        return {
            "source": f"{self.base_url}/Academics/FacultyList",
            "departments_scraped": len(depts),
            "count": len(members_all),
            "errors": errors,
            "items": members_all,
        }

    def get_guest_faculty(self) -> dict[str, Any]:
        page = self._get_html("/Academics/GuestFacultyList")
        items = _parse_directory_table(
            page, ["sl_no", "stream", "department", "name", "qualification"]
        )
        return {
            "source": f"{self.base_url}/Academics/GuestFacultyList",
            "count": len(items),
            "items": items,
        }

    def get_non_teaching_staff(self) -> dict[str, Any]:
        page = self._get_html("/Academics/NonTeachingStaff")
        items = _parse_directory_table(
            page, ["sl_no", "department", "name", "designation", "qualification"]
        )
        return {
            "source": f"{self.base_url}/Academics/NonTeachingStaff",
            "count": len(items),
            "items": items,
        }

    def get_tel_directory(self) -> dict[str, Any]:
        page = self._get_html("/Contact/TelDirectory")
        items = _parse_directory_table(page, ["sl_no", "department", "telephone"])
        return {
            "source": f"{self.base_url}/Contact/TelDirectory",
            "count": len(items),
            "items": items,
        }

    def get_latest_docs(self) -> dict[str, Any]:
        overview = self.get_overview()
        ann_page = self._get_html("/InformationCorner/Announcement")
        static_docs: list[dict[str, Any]] = []
        seen: set[str] = set()
        for m in re.finditer(
            r'<a[^>]+href="([^"]*(?:\.pdf|/doc/)[^"]*)"[^>]*>([\s\S]*?)</a>',
            ann_page,
            re.I,
        ):
            href, inner = m.group(1), m.group(2)
            url = _abs_url(href)
            title = _strip_html(inner) or href.rsplit("/", 1)[-1]
            if not url or url in seen:
                continue
            seen.add(url)
            static_docs.append({"title": title, "url": url, "path": href})
        return {
            "source": f"{self.base_url}/ & /InformationCorner/Announcement",
            "marquee_count": len(overview["latest_notices"]),
            "static_docs_count": len(static_docs),
            "marquee_notices": overview["latest_notices"],
            "static_docs": static_docs,
        }

    def get_question_bank(self, *, search: str | None = None) -> dict[str, Any]:
        tree = self._get_json("/Examination/GetTree", method="GET", timeout=30)
        files: list[dict[str, Any]] = []

        def _walk(node: dict[str, Any], trail: list[str]) -> dict[str, Any]:
            name = node.get("name") or ""
            is_file = bool(node.get("isFile"))
            rel = node.get("relativePath") or ""
            if is_file:
                open_url = (
                    f"{self.base_url}/Examination/Open?path={urllib.parse.quote(rel)}"
                    if rel
                    else None
                )
                entry = {
                    "name": name,
                    "folder": " / ".join(trail),
                    "relative_path": rel,
                    "open_url": open_url,
                }
                files.append(entry)
                return {**node, "open_url": open_url}
            next_trail = trail + ([name] if name and name != "QuestionBank" else [])
            children = [_walk(c, next_trail) for c in (node.get("children") or [])]
            return {**node, "children": children}

        annotated = _walk(tree, [])
        filtered = files
        if search:
            s_low = search.lower()
            filtered = [
                f
                for f in files
                if s_low in f["name"].lower() or s_low in f["folder"].lower()
            ]
        return {
            "source": f"{self.base_url}/Examination/GetTree",
            "total_files": len(files),
            "count": len(filtered),
            "files": filtered,
            "tree": annotated,
        }

    def get_research_papers(
        self, *, search: str | None = None, limit: int | None = None
    ) -> dict[str, Any]:
        payload = self._get_json("/Research/ShowResearchPaper", method="GET", timeout=30)
        raw_rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        items = raw_rows if isinstance(raw_rows, list) else []
        if search:
            s_low = search.lower()
            items = [
                r for r in items if any(s_low in str(v or "").lower() for v in r.values())
            ]
        if limit is not None and limit > 0:
            items = items[:limit]
        return {
            "source": f"{self.base_url}/Research/ShowResearchPaper",
            "total_available": len(raw_rows) if isinstance(raw_rows, list) else 0,
            "count": len(items),
            "items": items,
        }

    def get_phd_guidance(
        self, *, search: str | None = None, limit: int | None = None
    ) -> dict[str, Any]:
        payload = self._get_json("/Research/showPhDGuidance", method="GET", timeout=30)
        raw_rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        items = raw_rows if isinstance(raw_rows, list) else []
        if search:
            s_low = search.lower()
            items = [
                r for r in items if any(s_low in str(v or "").lower() for v in r.values())
            ]
        if limit is not None and limit > 0:
            items = items[:limit]
        return {
            "source": f"{self.base_url}/Research/showPhDGuidance",
            "total_available": len(raw_rows) if isinstance(raw_rows, list) else 0,
            "count": len(items),
            "items": items,
        }

    def get_attendance(
        self,
        *,
        mode: str,
        exam_roll_no: str,
        semester: str,
        date: str | None = None,
    ) -> dict[str, Any]:
        endpoints = {
            "daily": "/Student/showDailyAttendance",
            "monthly": "/Student/showMonthlyAttendance",
            "subject": "/Student/showSubjectWiseAttendance",
            "overall": "/Student/showOverallAttendance",
        }
        mode_key = mode.lower().strip()
        if mode_key not in endpoints:
            raise ValueError(f"Invalid mode '{mode}'. Use one of: {', '.join(endpoints)}")
        path = endpoints[mode_key]
        form: dict[str, str] = {"examRollNo": exam_roll_no, "semester": semester}
        if mode_key == "daily":
            form["adNew"] = date or datetime.now().strftime("%Y-%m-%d")
        data = self._post_form(path, form)
        return {
            "source": f"{self.base_url}{path}",
            "mode": mode_key,
            "query": form,
            "data": data,
        }

    def student_login(
        self,
        *,
        exam_roll_no: str,
        password: str,
        timeout: int = 60,
    ) -> dict[str, Any]:
        """Authenticate against the legacy ASP.NET WebForms student portal.

        Flow (https://www.sxcran.org/Student/login.aspx):
          1. GET login.aspx with a fresh CookieJar to collect hidden WebForms
             fields (__VIEWSTATE, __VIEWSTATEGENERATOR, __VIEWSTATEENCRYPTED,
             __EVENTVALIDATION).
          2. POST login.aspx (application/x-www-form-urlencoded) with those
             fields plus txtExamRollNo, txtPassword, and submit=Login.
          3. A 3xx redirect indicates success and carries session cookies; an
             HTTP 200 back on login.aspx carries the failure message in
             <span id="lblMsg">.

        Uses an isolated CookieJar per call so student sessions are never shared.
        The password is never returned in the result.
        """
        roll = exam_roll_no.strip()
        if not roll or not password:
            raise ValueError("exam_roll_no and password are required")

        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj),
            _NoRedirectHandler(),
        )

        get_req = urllib.request.Request(
            STUDENT_LOGIN_URL,
            method="GET",
            headers={
                "User-Agent": BROWSER_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
        )
        with opener.open(get_req, timeout=timeout) as resp:
            login_html = resp.read().decode("utf-8", errors="replace")

        hidden_fields = _extract_hidden_inputs(login_html)
        form = dict(hidden_fields)
        form.update(
            {
                "txtExamRollNo": roll,
                "txtPassword": password,
                "submit": "Login",
            }
        )
        body = urllib.parse.urlencode(form).encode("utf-8")
        post_req = urllib.request.Request(
            STUDENT_LOGIN_URL,
            data=body,
            method="POST",
            headers={
                "User-Agent": BROWSER_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Content-Type": "application/x-www-form-urlencoded",
                "Origin": "https://www.sxcran.org",
                "Referer": STUDENT_LOGIN_URL,
            },
        )

        status: int
        redirect_url: str | None = None
        response_html = ""
        try:
            with opener.open(post_req, timeout=timeout) as resp:
                status = resp.status
                response_html = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                status = exc.code
                location = exc.headers.get("Location")
                redirect_url = (
                    urllib.parse.urljoin(STUDENT_LOGIN_URL, location)
                    if location
                    else None
                )
            else:
                raise

        cookies = {c.name: c.value for c in cj}
        cookie_header = "; ".join(f"{k}={v}" for k, v in cookies.items())

        message: str | None = None
        if response_html:
            msg_m = re.search(
                r'<[^>]+id=["\']lblMsg["\'][^>]*>([\s\S]*?)</[^>]+>',
                response_html,
                re.I,
            )
            if msg_m:
                cleaned = _strip_html(msg_m.group(1))
                message = cleaned or None

        authenticated = bool(
            redirect_url and "login.aspx" not in redirect_url.lower()
        )
        dashboard: dict[str, Any] | None = None
        if authenticated and redirect_url:
            message = message or "Login successful."
            try:
                dash_req = urllib.request.Request(
                    redirect_url,
                    method="GET",
                    headers={
                        "User-Agent": BROWSER_USER_AGENT,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Referer": STUDENT_LOGIN_URL,
                    },
                )
                with opener.open(dash_req, timeout=timeout) as dash_resp:
                    dash_html = dash_resp.read().decode("utf-8", errors="replace")
                    dashboard = _extract_dashboard_info(dash_html, redirect_url)
                    # Merge any cookies set by the dashboard page itself
                    cookies = {c.name: c.value for c in cj}
                    cookie_header = "; ".join(f"{k}={v}" for k, v in cookies.items())
            except Exception as exc:  # noqa: BLE001
                dashboard = {
                    "url": redirect_url,
                    "title": None,
                    "route_count": 0,
                    "routes": [],
                    "error": str(exc),
                }
        elif not message:
            message = "Login failed."

        return {
            "source": STUDENT_LOGIN_URL,
            "exam_roll_no": roll,
            "authenticated": authenticated,
            "upstream_status": status,
            "redirect_url": redirect_url,
            "message": message,
            "cookies": cookies,
            "cookie_header": cookie_header or None,
            "hidden_fields_sent": list(hidden_fields.keys()),
            "dashboard": dashboard,
        }

    @staticmethod
    def get_student_routes() -> dict[str, Any]:
        """Return the catalog of reverse-engineered Student Panel routes."""
        items = [{"slug": slug, **meta} for slug, meta in STUDENT_PORTAL_ROUTES.items()]
        return {
            "source": f"{STUDENT_PORTAL_BASE}StudentDefault.aspx",
            "count": len(items),
            "routes": items,
        }

    def student_portal_fetch(
        self,
        *,
        route: str,
        cookie_header: str,
        timeout: int = 30,
    ) -> dict[str, Any]:
        """Fetch and parse an authenticated Student Panel page using the caller's cookie."""
        route_key = route.strip()
        if not route_key:
            raise ValueError("route is required")
        if route_key in STUDENT_PORTAL_ROUTES:
            target_url = STUDENT_PORTAL_ROUTES[route_key]["url"]
            slug = route_key
        elif route_key.startswith(("http://", "https://")):
            parsed = urllib.parse.urlparse(route_key)
            if parsed.scheme.lower() != "https":
                raise ValueError("Only HTTPS www.sxcran.org routes are allowed")
            if parsed.netloc.lower() not in ("www.sxcran.org", "sxcran.org"):
                raise ValueError("Only www.sxcran.org routes are allowed")
            if parsed.username or parsed.password:
                raise ValueError("URL credentials are not allowed")
            target_url = urllib.parse.urlunparse(parsed._replace(fragment=""))
            slug = None
        else:
            if ".." in route_key or "\\" in route_key:
                raise ValueError("Invalid route path")
            target_url = urllib.parse.urljoin(STUDENT_PORTAL_BASE, route_key.lstrip("/"))
            parsed = urllib.parse.urlparse(target_url)
            if parsed.scheme.lower() != "https" or parsed.netloc.lower() not in ("www.sxcran.org", "sxcran.org"):
                raise ValueError("Resolved route is outside www.sxcran.org")
            slug = None

        # Strip control chars / newlines from cookie header (prevents CRLF injection)
        safe_cookie = re.sub(r"[\r\n]", "", cookie_header or "").strip()

        opener = urllib.request.build_opener(_NoRedirectHandler())
        headers = {
            "User-Agent": BROWSER_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Referer": f"{STUDENT_PORTAL_BASE}StudentDefault.aspx",
        }
        if safe_cookie:
            headers["Cookie"] = safe_cookie

        req = urllib.request.Request(target_url, method="GET", headers=headers)
        try:
            with opener.open(req, timeout=timeout) as resp:
                status = resp.status
                ctype = resp.headers.get("Content-Type", "")
                if "html" not in ctype.lower() and "text" not in ctype.lower():
                    return {
                        "slug": slug,
                        "url": target_url,
                        "upstream_status": status,
                        "content_type": ctype,
                        "session_expired": False,
                        "is_binary": True,
                    }
                page_html = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                loc = exc.headers.get("Location") or ""
                abs_loc = urllib.parse.urljoin(target_url, loc) if loc else None
                expired = bool(
                    abs_loc
                    and any(k in abs_loc.lower() for k in ("login.aspx", "logoff.aspx"))
                )
                return {
                    "slug": slug,
                    "url": target_url,
                    "upstream_status": exc.code,
                    "redirect_url": abs_loc,
                    "session_expired": expired,
                    "message": "Session expired or unauthenticated." if expired else f"Redirected to {abs_loc}",
                }
            raise

        parsed_page = _parse_student_page(page_html, target_url)
        return {
            "slug": slug,
            "upstream_status": status,
            "session_expired": False,
            **parsed_page,
        }

    def student_logout(self, *, cookie_header: str, timeout: int = 20) -> dict[str, Any]:
        """Invalidate the student portal session via /Student/logoff.aspx."""
        opener = urllib.request.build_opener(_NoRedirectHandler())
        headers = {
            "User-Agent": BROWSER_USER_AGENT,
            "Referer": f"{STUDENT_PORTAL_BASE}StudentDefault.aspx",
        }
        safe_cookie = re.sub(r"[\r\n]", "", cookie_header or "").strip()
        if safe_cookie:
            headers["Cookie"] = safe_cookie
        req = urllib.request.Request(STUDENT_LOGOFF_URL, method="GET", headers=headers)
        try:
            with opener.open(req, timeout=timeout) as resp:
                return {"source": STUDENT_LOGOFF_URL, "logged_out": True, "upstream_status": resp.status}
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                return {
                    "source": STUDENT_LOGOFF_URL,
                    "logged_out": True,
                    "upstream_status": exc.code,
                    "redirect_url": urllib.parse.urljoin(STUDENT_LOGOFF_URL, exc.headers.get("Location") or ""),
                }
            raise


def _parse_directory_table(page_html: str, expected_keys: list[str]) -> list[dict[str, Any]]:
    tbl_m = re.search(r"<table[\s\S]*?</table>", page_html, re.I)
    if not tbl_m:
        return []
    rows = re.findall(r"<tr[\s\S]*?</tr>", tbl_m.group(0), re.I)
    ncols = len(expected_keys)
    items: list[dict[str, Any]] = []
    # Active rowspan carry-over: col_index -> (value, remaining_rows)
    active_spans: dict[int, tuple[str, int]] = {}

    for tr in rows[1:]:
        raw_cells = re.findall(
            r"<t[dh]([^>]*)>([\s\S]*?)</t[dh]>", tr, re.I
        )
        if not raw_cells:
            continue

        row_values: list[str] = [""] * ncols
        cell_idx = 0
        col = 0
        while col < ncols:
            if col in active_spans:
                val, rem = active_spans[col]
                row_values[col] = val
                if rem <= 1:
                    del active_spans[col]
                else:
                    active_spans[col] = (val, rem - 1)
                col += 1
                continue

            if cell_idx >= len(raw_cells):
                col += 1
                continue

            attrs, inner = raw_cells[cell_idx]
            cell_idx += 1
            val = _strip_html(inner)
            rs_m = re.search(r'rowspan\s*=\s*["\']?(\d+)', attrs, re.I)
            cs_m = re.search(r'colspan\s*=\s*["\']?(\d+)', attrs, re.I)
            rowspan = int(rs_m.group(1)) if rs_m else 1
            colspan = int(cs_m.group(1)) if cs_m else 1

            for offset in range(colspan):
                target = col + offset
                if target >= ncols:
                    break
                row_values[target] = val
                if rowspan > 1:
                    active_spans[target] = (val, rowspan - 1)
            col += colspan

        if any(row_values):
            items.append({expected_keys[i]: row_values[i] for i in range(ncols)})
    return items


def _filter_notices(
    items: list[dict[str, Any]],
    *,
    search: str | None = None,
    notice_type: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    if notice_type:
        t_low = notice_type.lower()
        items = [i for i in items if t_low in str(i.get("type") or "").lower()]
    if search:
        s_low = search.lower()
        items = [
            i
            for i in items
            if s_low in (i.get("description_text") or "").lower()
            or s_low in (i.get("filename") or "").lower()
        ]
    if limit is not None and limit > 0:
        items = items[:limit]
    return items


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch data from St. Xavier's College, Ranchi (sxcran.ac.in) as JSON."
    )
    parser.add_argument(
        "endpoint",
        choices=[
            "overview",
            "top-notices",
            "latest-docs",
            "holidays",
            "programmes",
            "syllabus",
            "faculty",
            "faculty-departments",
            "guest-faculty",
            "staff",
            "directory",
            "question-bank",
            "fees",
            "clubs",
            "research-papers",
            "phd-guidance",
            "notices",
            "exam-notices",
            "all",
        ],
        default="overview",
        nargs="?",
    )
    parser.add_argument("--dept", default=None, help="Specific /Faculty/... path or slug for faculty.")
    parser.add_argument("--level", default=None, help="Filter syllabus by level (UG or PG).")
    parser.add_argument("--category", default=None, help="Filter fees by category (ug|pg|vocational|bed).")
    parser.add_argument("--slug", default=None, help="Fetch a single club by slug (e.g. NCC, XavierTechByteSociety).")
    parser.add_argument("-o", "--output", default=None, help="Write JSON output to file.")
    parser.add_argument("--search", default=None, help="Filter notices by keyword.")
    parser.add_argument("--type", dest="notice_type", default=None, help="Filter notices by type.")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of notices.")
    parser.add_argument("--year", default=None, help="Filter holidays by year.")
    parser.add_argument("--month", default=None, help="Filter holidays by month.")
    args = parser.parse_args()

    client = SxcranClient()
    try:
        if args.endpoint == "overview":
            data = client.get_overview()
        elif args.endpoint == "top-notices":
            data = client.get_top_notices(
                search=args.search, notice_type=args.notice_type, limit=args.limit
            )
        elif args.endpoint == "latest-docs":
            data = client.get_latest_docs()
        elif args.endpoint == "holidays":
            data = client.get_holidays(year=args.year, month=args.month)
        elif args.endpoint == "programmes":
            data = client.get_programmes()
        elif args.endpoint == "syllabus":
            data = client.get_syllabus(level=args.level, search=args.search)
        elif args.endpoint == "faculty":
            data = client.get_faculty(args.dept)
        elif args.endpoint == "faculty-departments":
            data = client.get_faculty_departments()
        elif args.endpoint == "guest-faculty":
            data = client.get_guest_faculty()
        elif args.endpoint == "staff":
            data = client.get_non_teaching_staff()
        elif args.endpoint == "directory":
            data = client.get_tel_directory()
        elif args.endpoint == "question-bank":
            data = client.get_question_bank(search=args.search)
        elif args.endpoint == "fees":
            data = client.get_fees(category=args.category, search=args.search)
        elif args.endpoint == "clubs":
            data = client.get_clubs(slug=args.slug, search=args.search)
        elif args.endpoint == "research-papers":
            data = client.get_research_papers(search=args.search, limit=args.limit)
        elif args.endpoint == "phd-guidance":
            data = client.get_phd_guidance(search=args.search, limit=args.limit)
        elif args.endpoint == "notices":
            data = client.get_notices(
                search=args.search, notice_type=args.notice_type, limit=args.limit
            )
        elif args.endpoint == "exam-notices":
            data = client.get_exam_notices(
                search=args.search, notice_type=args.notice_type, limit=args.limit
            )
        else:
            data = {
                "overview": client.get_overview(),
                "holidays": client.get_holidays(),
                "programmes": client.get_programmes(),
                "notices": client.get_notices(limit=args.limit),
                "exam_notices": client.get_exam_notices(limit=args.limit),
            }
    except urllib.error.HTTPError as exc:
        print(f"HTTP error {exc.code}: {exc.reason}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"Network error: {exc}", file=sys.stderr)
        return 1

    text = json.dumps(data, indent=2, ensure_ascii=False)
    if args.output:
        out = Path(args.output)
        out.write_text(text, encoding="utf-8")
        print(f"Saved {out.resolve()} ({len(text):,} chars)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
