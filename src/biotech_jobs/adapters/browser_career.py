from __future__ import annotations
from urllib.parse import urljoin, urlparse
import hashlib, re
from bs4 import BeautifulSoup
from .base import BaseAdapter
from biotech_jobs.models import Job

TITLE_HINT = re.compile(r"bioinform|computational|scientist|data science|data scientist|genomic|microbiom|metagenom|informatics|algorithm|research|director|manager|engineer|application|developer|analyst", re.I)
JOB_HREF = re.compile(r"(/job/|/jobs/|/position/|/positions/|/opening/|/openings/|/vacancy/|/vacancies/|/vacature/|/vacatures/|jobid=|gh_jid=|jobId=|requisition|careersection)", re.I)
DEFAULT_ENTRY_TEXT = r"(search jobs|view all jobs|current opportunities|current openings|explore job opportunities|explore open positions|view openings|job openings|open roles|see current opportunities|view our open roles|find job openings|view and apply to open positions|career center)"
ENTRY_TEXT = re.compile(DEFAULT_ENTRY_TEXT, re.I)
ATS_HOSTS = ("greenhouse.io","lever.co","ashbyhq.com","gem.com","myworkdayjobs.com","oraclecloud.com","smartrecruiters.com","successfactors.com","phenompeople.com","icims.com","jibecdn.com","workforcenow.adp.com","jobvite.com","breezy.hr")
# Page chrome that some client-rendered detail pages emit as their only h1/h2 when the
# real job title never reaches the plain (non-JS) HTML fetched for enrichment. Never trust
# these as a job title even if it's the only heading found.
GENERIC_HEADING = re.compile(
    r"^(follow us|apply now|share this job|back to search( results)?|print|save (this )?job|"
    r"similar jobs|related jobs|job alerts?|sign in|search jobs|join our talent community)$"
    r"|has (been filled|expired|closed)|no longer (available|accepting applications|active)|position (has been|is) closed",
    re.I,
)


def _likely_job_link(href: str, text: str, root_host: str) -> bool:
    if not href or href.startswith(("mailto:","tel:","javascript:")):
        return False
    host=urlparse(href).netloc
    return bool(JOB_HREF.search(href) or any(x in host for x in ATS_HOSTS) or (host==root_host and TITLE_HINT.search(text or "")))


class BrowserCareerPageAdapter(BaseAdapter):
    """Browser-rendered fallback for JS-heavy careers sites.

    Collects visible job links from the main document and child frames. It only performs
    expensive detail enrichment for titles that look scientifically relevant, but it
    records all discovered job links so a healthy board cannot appear as a false zero.
    """
    def fetch(self, company: dict):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            raise RuntimeError("browser_career requires playwright; install the browser extra") from e

        url=company["url"]
        max_detail=int(company.get("max_detail_requests",30))
        root_host=urlparse(url).netloc
        discovered=[]; seen=set(); frames_seen=0; pages_visited=1
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            page=browser.new_page()
            browser_error=None
            try:
                page.goto(url,wait_until="domcontentloaded",timeout=max(30000,self.timeout*1000))
                page.wait_for_timeout(int(company.get("render_wait_ms",3000)))
            except Exception as e:
                browser_error=e
            # Scroll a few times for lazy-loaded boards.
            if browser_error is None:
                for _ in range(int(company.get("scroll_passes",4))):
                    try:
                        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                        page.wait_for_timeout(800)
                    except Exception:
                        pass
            entry_links=[]
            def collect_from_frames(frames, base_url):
                nonlocal frames_seen
                for frame in frames:
                    frames_seen += 1
                    try:
                        anchors=frame.locator("a").all()
                    except Exception:
                        continue
                    for a in anchors:
                        try:
                            href=a.get_attribute("href") or ""
                            label=(a.inner_text() or "").strip()
                        except Exception:
                            continue
                        full=urljoin(frame.url or base_url,href)
                        if not href:
                            continue
                        low=(label+" "+full).lower()
                        custom_terms=company.get("entry_text_terms") or []
                        entry_match=ENTRY_TEXT.search(label or "") or any(str(t).lower() in (label or "").lower() for t in custom_terms)
                        if entry_match and full not in seen:
                            entry_links.append(full)
                        if full in seen or not _likely_job_link(full,label,root_host):
                            continue
                        if any(x in low for x in ["privacy","terms","talent community","join our talent","career home"]):
                            continue
                        seen.add(full); discovered.append((label[:180] or "Job opening",full))
            if browser_error is None:
                collect_from_frames(page.frames,url)
                if company.get("browser_pagination"):
                    maxp=int(company.get("max_browser_pages",4))
                    next_text=re.compile(r"^(next|next page|>|›|»|load more|show more|view more( jobs)?)$",re.I)
                    for _page_no in range(2,maxp+1):
                        try:
                            nxt=page.locator("a, button",has_text=next_text)
                            if nxt.count()==0:
                                nxt=page.locator('[aria-label*="next" i]:visible, [aria-label*="load more" i]:visible')
                            if nxt.count()==0: break
                            href=nxt.first.get_attribute("href")
                            if href:
                                page.goto(urljoin(page.url,href),wait_until="domcontentloaded",timeout=max(30000,self.timeout*1000))
                            else:
                                nxt.first.scroll_into_view_if_needed()
                                nxt.first.click()
                                page.wait_for_timeout(1800)
                            pages_visited+=1
                            collect_from_frames(page.frames,page.url)
                        except Exception:
                            break
                if company.get("follow_entry_links") and not discovered:
                    for entry in list(dict.fromkeys(entry_links))[:3]:
                        try:
                            page.goto(entry,wait_until="domcontentloaded",timeout=max(30000,self.timeout*1000))
                            page.wait_for_timeout(int(company.get("render_wait_ms",3000)))
                            collect_from_frames(page.frames,entry)
                        except Exception:
                            continue
            browser.close()

        # Some corporate sites fail Chromium with HTTP/2 errors while ordinary HTTPS remains readable.
        # Fall back to server HTML rather than failing the company outright.
        if not discovered:
            try:
                rr=self.session.get(url,timeout=self.timeout,allow_redirects=True); rr.raise_for_status()
                ss=BeautifulSoup(rr.text,"html.parser")
                for node in ss.find_all(["a","iframe"]):
                    href=node.get("href") or node.get("src") or ""
                    label=node.get_text(" ",strip=True) if node.name=="a" else "Embedded job board"
                    full=urljoin(url,href)
                    if full in seen or not href:
                        continue
                    if _likely_job_link(full,label,root_host) or any(x in urlparse(full).netloc for x in ATS_HOSTS):
                        seen.add(full); discovered.append((label[:180] or "Job opening",full))
            except Exception:
                if browser_error is not None:
                    raise browser_error

        self.last_stats={"pages":pages_visited,"details_enriched":0,"frames":frames_seen,"links_discovered":len(discovered)}
        if company.get("log_external_links"):
            try:
                ext=[]
                rr=self.session.get(url,timeout=self.timeout,allow_redirects=True)
                if rr.ok:
                    ss=BeautifulSoup(rr.text,"html.parser")
                    root=urlparse(url).netloc
                    for a in ss.find_all("a",href=True):
                        full=urljoin(url,a["href"])
                        host=urlparse(full).netloc
                        label=a.get_text(" ",strip=True)
                        if host and host != root and label and len(label)<160:
                            ext.append(f"{label} -> {full}")
                self.last_stats["external_links"]=" || ".join(ext[:8])
            except Exception:
                pass
        used=0
        for label,href in discovered:
            title=label; location=""; desc=""; raw={"listing_url":url}
            # Enrich likely relevant jobs, or any link whose URL structurally looks like a job
            # posting even when its visible text is a generic CTA ("View vacancy", "Apply now").
            # Non-relevant postings are still retained for board-health tracking.
            if (TITLE_HINT.search(title or "") or JOB_HREF.search(href or "")) and used < max_detail:
                used += 1
                try:
                    rr=self.session.get(href,timeout=self.timeout,allow_redirects=True); rr.raise_for_status()
                    soup=BeautifulSoup(rr.text,"html.parser")
                    h1=soup.find("h1") or soup.find("h2")
                    h1_text=h1.get_text(" ",strip=True) if h1 else ""
                    if h1_text and len(h1_text) < 200 and not GENERIC_HEADING.search(h1_text):
                        title=h1_text
                    desc=soup.get_text(" ",strip=True)[:16000]
                    # Common location hints. Capped short and rejected if it swallowed nav/menu
                    # chrome instead of a real place name (seen on sites where "Location" first
                    # appears as a filter label before any real address text).
                    m=re.search(r"(?:Location|Locations?)\s*[:\-]?\s*([A-Za-z][A-Za-z .,';/\-]{2,60})",desc,re.I)
                    if m and not re.search(r"menu|talent community|search jobs|saved jobs|keyword",m.group(1),re.I):
                        location=m.group(1).strip()[:120]
                    if not location:
                        # Fall back to a /job/<city-slug>/ segment some career sites embed in the URL.
                        um=re.search(r"/job/([a-z][a-z\-]{2,40})/",href,re.I)
                        if um: location=um.group(1).replace("-"," ").title()
                except Exception:
                    pass
            sid=hashlib.sha1(href.encode()).hexdigest()[:20]
            yield Job(company=company["name"],title=title,location=location,url=href,source="browser_career",source_id=sid,description=desc,raw=raw)
        self.last_stats["details_enriched"]=used
