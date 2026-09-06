from biotech_jobs.adapters.smartrecruiters import SmartRecruitersAdapter
from biotech_jobs.adapters.gem import GemAdapter
from biotech_jobs.adapters.recruitee import RecruiteeAdapter
from biotech_jobs.adapters.oracle import OracleAdapter
from biotech_jobs.adapters.career_page import CareerPageAdapter
from biotech_jobs.adapters.teamtailor import TeamtailorAdapter
from biotech_jobs.adapters.personio import PersonioAdapter
from biotech_jobs.adapters.phenompeople import PhenomPeopleAdapter

class Resp:
    def __init__(self, text='', data=None, status=200): self.text=text; self._data=data; self.status_code=status
    def raise_for_status(self):
        if self.status_code >= 400: raise RuntimeError(self.status_code)
    def json(self): return self._data
    @property
    def content(self): return self.text.encode()

class Session:
    def __init__(self, mapping): self.mapping=mapping
    def get(self, url, **kwargs):
        item=self.mapping.get(url)
        if item is None:
            # oracle page with query params still uses same URL key
            item=self.mapping.get(url.split('?')[0])
        return item

def test_smartrecruiters_normalization(monkeypatch):
    a=SmartRecruitersAdapter()
    def gj(url, params=None):
        if url.endswith('/postings'):
            return {'content':[{'uuid':'abc','name':'Senior Bioinformatics Scientist','location':{'city':'San Diego','region':'CA','country':'US'},'ref':'https://x/job'}], 'totalFound':1}
        return {'uuid':'abc','name':'Senior Bioinformatics Scientist','location':{'city':'San Diego','region':'CA','country':'US'}, 'ref':'https://x/job','jobAd':{'sections':{'jobDescription':{'text':'NGS genomics Python'}}}}
    monkeypatch.setattr(a,'get_json',gj)
    jobs=list(a.fetch({'name':'DNAnexus','board':'DNAnexus'}))
    assert len(jobs)==1 and jobs[0].title=='Senior Bioinformatics Scientist' and 'San Diego' in jobs[0].location

def test_gem_normalization(monkeypatch):
    a=GemAdapter()
    monkeypatch.setattr(a,'get_json',lambda url:{'job_posts':[{'id':'1','title':'Computational Biologist','locations':[{'name':'Remote - US'}],'job_post_url':'https://x/1','description':'genomics'}]})
    j=list(a.fetch({'name':'Helix','board':'helix'}))[0]
    assert j.title=='Computational Biologist' and 'Remote' in j.location

def test_recruitee_public_offers(monkeypatch):
    a=RecruiteeAdapter()
    monkeypatch.setattr(a,'get_json',lambda url:{'offers':[{'id':2,'status':'published','title':'Scientist, Microbiome','slug':'microbiome','locations':[{'name':'Morrisville, NC'}],'description':'<p>metagenomics</p>'}]})
    j=list(a.fetch({'name':'Locus Biosciences','board':'locusbiosciences'}))[0]
    assert 'Microbiome' in j.title and j.description=='metagenomics'

def test_recruitee_location_name_shadowed_by_company_name(monkeypatch):
    a=RecruiteeAdapter()
    monkeypatch.setattr(a,'get_json',lambda url:{'offers':[{'id':3,'status':'published','title':'Regulatory Affairs Lead',
        'locations':[{'name':'Median Technologies','city':'Valbonne','state':'Provence-Alpes-Côte-d’Azur','country':'France'}],
        'description':'<p>oncology imaging</p>'}]})
    j=list(a.fetch({'name':'Median Technologies','board':'mediantechnologies'}))[0]
    assert 'Valbonne' in j.location and 'France' in j.location and 'Median Technologies' not in j.location

def test_oracle_server_rendered_jsonld():
    base='https://oracle.example/jobs'
    detail='https://oracle.example/job/123'
    listing=f'<html><a href="/job/123">Bioinformatics Scientist</a></html>'
    job='''<script type="application/ld+json">{"@type":"JobPosting","title":"Bioinformatics Scientist","url":"https://oracle.example/job/123","identifier":{"value":"123"},"jobLocation":{"address":{"addressLocality":"San Diego","addressRegion":"CA","addressCountry":"US"}},"description":"NGS genomics"}</script>'''
    a=OracleAdapter(); a.session=Session({base:Resp(listing),detail:Resp(job)})
    jobs=list(a.fetch({'name':'Oxford Nanopore','url':base,'max_pages':1}))
    assert len(jobs)==1 and jobs[0].source_id=='123' and 'San Diego' in jobs[0].location

def test_career_page_seed_and_jsonld():
    url='https://smallbio.example/careers'
    html='''<html><body><h2>Director of Bioinformatics</h2><script type="application/ld+json">{"@type":"JobPosting","title":"Senior Microbiome Data Scientist","url":"https://smallbio.example/jobs/1","identifier":{"value":"1"},"jobLocation":{"address":{"addressLocality":"Carlsbad","addressRegion":"CA","addressCountry":"US"}},"description":"microbiome metagenomics Python"}</script></body></html>'''
    a=CareerPageAdapter(); a.session=Session({url:Resp(html)})
    jobs=list(a.fetch({'name':'Metabiomics','url':url,'default_location':'Carlsbad, CA','seed_titles':['Director of Bioinformatics']}))
    titles={j.title for j in jobs}
    assert 'Senior Microbiome Data Scientist' in titles and 'Director of Bioinformatics' in titles

def test_teamtailor_jsonfeed_normalization(monkeypatch):
    a=TeamtailorAdapter()
    feed={'items':[{
        'id':'365d33f4','title':'Associate Director Biostatistics',
        'url':'https://example.teamtailor.com/jobs/1-associate-director-biostatistics',
        'date_published':'2026-08-20T15:37:43+02:00',
        'content_html':'<p>Genomics and biostatistics role.</p>',
        '_jobposting':{'jobLocation':[{'address':{'addressLocality':'Leiden','addressRegion':'Netherlands','addressCountry':'NL'}}]},
    }]}
    monkeypatch.setattr(a,'get_json',lambda url:feed)
    jobs=list(a.fetch({'name':'ProQR Therapeutics','board':'example'}))
    assert len(jobs)==1
    j=jobs[0]
    assert j.title=='Associate Director Biostatistics' and 'Leiden' in j.location and 'Netherlands' in j.location
    assert j.description=='Genomics and biostatistics role.'

def test_teamtailor_custom_domain(monkeypatch):
    a=TeamtailorAdapter()
    feed={'items':[{
        'id':'1','title':'ML Engineer, Pathology Foundation Models',
        'url':'https://careers.example.com/jobs/1-ml-engineer',
        'date_published':'2026-08-20T15:37:43+02:00',
        'content_html':'<p>Deep learning on histopathology imaging.</p>',
        '_jobposting':{'jobLocation':[{'address':{'addressLocality':'Amsterdam','addressCountry':'NL'}}]},
    }]}
    seen={}
    def gj(url):
        seen['url']=url
        return feed
    monkeypatch.setattr(a,'get_json',gj)
    jobs=list(a.fetch({'name':'ExampleAI','board':'ignored-when-domain-set','domain':'careers.example.com'}))
    assert seen['url']=='https://careers.example.com/jobs.json'
    assert len(jobs)==1 and jobs[0].title=='ML Engineer, Pathology Foundation Models'

def test_personio_xml_normalization():
    url='https://example.jobs.personio.de/xml'
    xml='''<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs>
<position>
    <id>42</id>
    <office>Berlin</office>
    <additionalOffices><office>Munich</office></additionalOffices>
    <department>Bioinformatics</department>
    <recruitingCategory>Science</recruitingCategory>
    <name>Computational Biologist</name>
    <employmentType>permanent</employmentType>
    <seniority>experienced</seniority>
    <yearsOfExperience>3-5</yearsOfExperience>
    <createdAt>2026-01-01T00:00:00+00:00</createdAt>
</position>
</workzag-jobs>'''
    a=PersonioAdapter(); a.session=Session({url:Resp(xml)})
    jobs=list(a.fetch({'name':'ExampleBio','board':'example'}))
    assert len(jobs)==1
    j=jobs[0]
    assert j.title=='Computational Biologist' and 'Berlin' in j.location and 'Munich' in j.location
    assert j.url=='https://example.jobs.personio.de/job/42' and j.department=='Bioinformatics'

def test_phenompeople_pagination(monkeypatch):
    def page_html(job_ids):
        jobs=[{"jobId":str(i),"title":f"Bioinformatics Scientist {i}","cityStateCountry":"Berlin, Germany",
               "descriptionTeaser":"genomics NGS","department":"R&D","type":"Full-time","postedDate":"2026-01-01"} for i in job_ids]
        import json
        return f'<script>var phApp = {{"jobs":{json.dumps(jobs)},"totalJobs":"100"}};</script>'
    calls=[]
    class Resp2:
        def __init__(self, text): self.text=text
        def raise_for_status(self): pass
    class Session2:
        def get(self, url, params=None, **kwargs):
            calls.append(params)
            offset = (params or {}).get("from", 0)
            return Resp2(page_html([1,2,3]) if offset==0 else page_html([]))
    a=PhenomPeopleAdapter(); a.session=Session2()
    jobs=list(a.fetch({'name':'ExampleCo','url':'https://careers.example.com/global/en/search-results','page_size':3}))
    assert len(jobs)==3
    assert jobs[0].title=='Bioinformatics Scientist 1' and jobs[0].location=='Berlin, Germany'
    assert jobs[0].url=='https://careers.example.com/global/en/job/1/bioinformatics-scientist-1'
    assert len(calls)==2  # stopped after the second (empty) page
