from __future__ import annotations
from bs4 import BeautifulSoup
from .base import BaseAdapter
from biotech_jobs.models import Job


class TeamtailorAdapter(BaseAdapter):
    """Teamtailor-hosted career sites expose a public, unauthenticated JSON Feed
    at https://<subdomain>.teamtailor.com/jobs.json. Each item carries a
    schema.org JobPosting under `_jobposting`, which is where location lives.

    Some companies map a custom domain (e.g. careers.example.com) onto their
    Teamtailor site instead of using the *.teamtailor.com subdomain; the same
    jobs.json feed is served there too, so `domain` overrides the default host."""

    def fetch(self, company: dict):
        host = company.get("domain") or f"{company['board']}.teamtailor.com"
        url = f"https://{host}/jobs.json"
        data = self.get_json(url)
        for x in data.get("items", []):
            jp = x.get("_jobposting") or {}
            job_location = jp.get("jobLocation") or []
            if isinstance(job_location, dict):
                job_location = [job_location]
            location = ""
            if job_location:
                addr = (job_location[0] or {}).get("address", {}) or {}
                location = ", ".join(filter(None, [
                    addr.get("addressLocality"), addr.get("addressRegion"), addr.get("addressCountry"),
                ]))
            description = BeautifulSoup(x.get("content_html") or "", "html.parser").get_text(" ", strip=True)
            yield Job(
                company=company["name"], title=x.get("title", ""),
                location=location, url=x.get("url", ""),
                source="teamtailor", source_id=str(x.get("id", "")),
                description=description, published_at=x.get("date_published"), raw=x,
            )
