from __future__ import annotations
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup
from .base import BaseAdapter
from biotech_jobs.models import Job


class PersonioAdapter(BaseAdapter):
    """Personio-hosted career sites expose a public, unauthenticated XML feed at
    https://<subdomain>.jobs.personio.de/xml. Each position carries structured
    metadata (office, department, employment type, seniority) plus, when filled
    in by the company, free-text jobDescriptions sections (HTML in CDATA)."""

    def fetch(self, company: dict):
        subdomain = company["board"]
        url = f"https://{subdomain}.jobs.personio.de/xml"
        r = self.session.get(url, timeout=self.timeout)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        for pos in root.findall("position"):
            def text(tag):
                el = pos.find(tag)
                return (el.text or "").strip() if el is not None and el.text else ""

            offices = [text("office")]
            for extra in pos.findall("additionalOffices/office"):
                if extra.text:
                    offices.append(extra.text.strip())
            location = ", ".join(dict.fromkeys(o for o in offices if o))

            job_id = text("id")
            sections = []
            for d in pos.findall("jobDescriptions/jobDescription"):
                name = d.find("name")
                value = d.find("value")
                if name is not None and name.text:
                    sections.append(name.text.strip())
                if value is not None and value.text:
                    sections.append(BeautifulSoup(value.text, "html.parser").get_text(" ", strip=True))
            description = " ".join(sections) or " ".join(filter(None, [
                text("recruitingCategory"), text("occupation"), text("seniority"),
                f"{text('yearsOfExperience')} years experience" if text("yearsOfExperience") else "",
            ]))
            yield Job(
                company=company["name"], title=text("name"),
                location=location, url=f"https://{subdomain}.jobs.personio.de/job/{job_id}",
                source="personio", source_id=job_id,
                description=description, department=text("department"),
                employment_type=text("employmentType"), published_at=text("createdAt"),
                raw={c.tag: (c.text or "") for c in pos},
            )
