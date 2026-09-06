from __future__ import annotations
import re
import json
from .base import BaseAdapter
from biotech_jobs.models import Job

JOBS_ARRAY_START = re.compile(r'"jobs"\s*:\s*\[')
TOTAL_JOBS = re.compile(r'"totalJobs"\s*:\s*"?(\d+)')
SLUG_RE = re.compile(r"[^a-z0-9]+")


def _extract_balanced_array(text: str, open_pos: int) -> str | None:
    """Given the index of a `[`, return the substring up to its matching `]`,
    correctly skipping brackets that appear inside quoted strings."""
    depth = 0
    in_str = False
    esc = False
    for i in range(open_pos, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    return text[open_pos:i + 1]
    return None


class PhenomPeopleAdapter(BaseAdapter):
    """PhenomPeople-powered career sites (seen as careers.<company>.com or
    jobs.<company>.com, e.g. Merck KGaA, Thermo Fisher, Labcorp, UCB) embed a
    `"jobs":[...]` JSON array directly in the plain HTML of their search-results
    page — no JS execution needed. Pagination is a `from=<offset>` query param."""

    def fetch(self, company: dict):
        base_url = company["url"].rstrip("/")
        job_base = base_url.rsplit("/", 1)[0]
        page_size = int(company.get("page_size", 10))
        max_pages = int(company.get("max_pages", 30))
        seen_ids = set()
        total = None
        offset = 0
        for _ in range(max_pages):
            r = self.session.get(base_url, params={"from": offset}, timeout=self.timeout)
            r.raise_for_status()
            text = r.text
            m = JOBS_ARRAY_START.search(text)
            if not m:
                break
            arr_str = _extract_balanced_array(text, m.end() - 1)
            if not arr_str:
                break
            jobs = json.loads(arr_str)
            if not jobs:
                break
            if total is None:
                tm = TOTAL_JOBS.search(text)
                if tm:
                    total = int(tm.group(1))
            new_count = 0
            for x in jobs:
                job_id = str(x.get("jobId") or x.get("reqId") or "")
                if not job_id or job_id in seen_ids:
                    continue
                seen_ids.add(job_id)
                new_count += 1
                slug = SLUG_RE.sub("-", (x.get("title") or "").lower()).strip("-")
                location = x.get("cityStateCountry") or (x.get("multi_location") or [""])[0] or x.get("cityState") or ""
                yield Job(
                    company=company["name"], title=x.get("title", ""),
                    location=location, url=f"{job_base}/job/{job_id}/{slug}",
                    source="phenompeople", source_id=job_id,
                    description=x.get("descriptionTeaser", ""),
                    department=x.get("department", ""),
                    employment_type=x.get("type", ""),
                    published_at=x.get("postedDate"), raw=x,
                )
            if new_count == 0:
                break
            offset += page_size
            if total is not None and offset >= total:
                break
