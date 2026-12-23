"""Ask every source we may use, for one week and one stream, and put the answers in one list.

Each source is a small function (week, stream) -> rows. One that is down is left out and named in the report, so the site can say so.
Left out on purpose: DBLP (blocks programs), OpenReview (its lists need an account), Semantic Scholar (needs a key), lab blogs (their papers are on arXiv)."""
from __future__ import annotations

import hashlib
import html
import logging
import os
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from ..ranking import AI, is_ai_in_education
from ..weeks import parse_week
from . import feeds
from .fetch import get

log = logging.getLogger("radar.sources")
AI_CATS = ("cs.AI", "cs.LG", "cs.CL", "cs.CV", "cs.MA", "cs.NE", "cs.IR", "cs.RO", "stat.ML")
AI_WORDS = ("artificial intelligence", "language model", "language models", "generative AI", "ChatGPT", "machine learning", "deep learning")
EDU_WORDS = ("education", "students", "teachers", "teaching", "learners", "classroom", "tutoring")
ASK = {"education": ("artificial intelligence ChatGPT students teachers education", "generative AI language model learning classroom university tutoring"),
       "general": ("large language model agents artificial intelligence", "deep learning neural network generative AI foundation model")}


# Catalogues name the company behind a preprint server, which reads as if a journal had taken the paper.
SERVERS = {"10.21203": "Research Square", "10.2139": "SSRN", "10.31234": "PsyArXiv", "10.35542": "EdArXiv", "10.31235": "SocArXiv", "10.31219": "OSF Preprints",
           "10.20944": "Preprints.org", "10.36227": "TechRxiv", "10.48550": "arXiv", "10.5281": "Zenodo"}


def _any(words, field: str = "") -> str:
    return "(" + " OR ".join(f'{field}"{w}"' for w in words) + ")"


def _span(week: str) -> tuple[str, str]:
    a, b = parse_week(week)
    return a.isoformat(), b.isoformat()


def _plain(text: str | None) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"^\s*abstract\s*[:.]?\s*", "", feeds._clean(text), flags=re.I)


def paper_id(doi: str = "", other: str = "") -> str:
    """arXiv papers keep their arXiv number. Everything else gets a short name that is safe in a file name and a URL."""
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", (doi or "").strip().lower())
    if m := re.fullmatch(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})(v\d+)?", doi):
        return m.group(1)
    name = re.sub(r"[^a-z0-9]+", "-", f"doi-{doi}" if doi else other.lower()).strip("-")
    return name if len(name) <= 56 else f"{name[:48].strip('-')}-{hashlib.sha1(name.encode()).hexdigest()[:7]}"


def row(title: str, abstract: str, authors: list[str], published: str, *, doi: str = "", other: str = "", url: str = "", pdf: str = "", xml: str = "",
        venue: str = "", reviewed: bool | None = None) -> dict | None:
    title, abstract, pid = _plain((title or "")[:2000])[:500], _plain((abstract or "")[:20_000])[:6000], paper_id(doi, other)  # real ones are shorter
    if not title or len(abstract) < 200 or not pid:  # without an abstract nobody can judge it
        return None
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi or "", flags=re.I)
    venue = SERVERS.get(doi.split("/")[0]) or venue
    links = {"abs": f"https://doi.org/{doi}" if doi else url, "pdf": pdf, "xml": xml, "code": next(iter(feeds._CODE.findall(abstract)), "").rstrip(".")}
    if re.fullmatch(r"\d{4}\.\d{4,5}", pid):
        links |= {"abs": f"https://arxiv.org/abs/{pid}", "pdf": f"https://arxiv.org/pdf/{pid}"}
    return {"arxiv_id": pid, "title": title, "abstract": abstract, "authors": [_plain(a) for a in authors if a][:30], "published": (published or "")[:10].replace("-00", "-01"),
            "links": {k: v for k, v in links.items() if v}, "signals": {"upvotes": 0, "stars": 0, "comments": 0, "venue": _plain(venue)[:120], "reviewed": reviewed}}


# ---------------------------------------------------------------- the sources
def arxiv(week, stream):
    if stream == "education":
        return feeds.arxiv_education_week(week)
    a, b = parse_week(week)
    query = f"({' OR '.join(f'cat:{c}' for c in AI_CATS)}) AND submittedDate:[{a:%Y%m%d}0000 TO {b:%Y%m%d}2359]"
    out, page = [], 1000
    for start in range(0, 12000, page):
        batch = feeds.parse_arxiv(get("https://export.arxiv.org/api/query", {"search_query": query, "start": start, "max_results": page,
                                      "sortBy": "submittedDate", "sortOrder": "ascending"}, timeout=90).text)
        out += batch
        if len(batch) < page:
            break
    return out


def hugging_face(week, stream):
    return feeds.hugging_face_week(week)


def hacker_news(week, stream):
    """Which arXiv papers people discussed. Only adds points to papers another source already found."""
    a, b = parse_week(week)
    from datetime import datetime, time, timedelta, timezone
    t0, t1 = (int(datetime.combine(d, time(), timezone.utc).timestamp()) for d in (a, b + timedelta(days=2)))
    hits = get("https://hn.algolia.com/api/v1/search", {"query": "arxiv.org", "restrictSearchableAttributes": "url", "tags": "story", "hitsPerPage": 500,
                                                       "numericFilters": f"created_at_i>{t0},created_at_i<{t1}"}).json()["hits"]
    best: dict[str, int] = {}
    for x in hits:
        if m := re.search(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})", x.get("url") or ""):
            best[m.group(1)] = max(best.get(m.group(1), 0), int(x.get("points") or 0))
    return [{"arxiv_id": i, "title": "", "abstract": "", "authors": [], "published": "", "links": {}, "signals": {"hn": n}} for i, n in best.items()]


def crossref(week, stream):
    """Nearly every publisher registers here, and so do SSRN, EdArXiv, PsyArXiv, Research Square and Preprints.org."""
    a, b = _span(week)
    out = []
    for kind in ("journal-article", "posted-content", "proceedings-article"):
        for ask in ASK[stream]:
            items = get("https://api.crossref.org/works", {
                "query.bibliographic": ask, "filter": f"from-created-date:{a},until-created-date:{b},type:{kind},has-abstract:true", "rows": 300,
                "select": "DOI,title,abstract,created,link,license,container-title,publisher,author"}, timeout=90).json()["message"]["items"]
            for x in items:
                pdf = next((l["URL"] for l in x.get("link", []) if "pdf" in (l.get("content-type") or "") or re.search(r"/pdf\b|\.pdf$|/download/", l["URL"])), "")
                out.append(row((x.get("title") or [""])[0], x.get("abstract", ""), [f"{p.get('given', '')} {p.get('family', '')}".strip() for p in x.get("author", [])],
                               x["created"]["date-time"], doi=x["DOI"], pdf=pdf, venue=(x.get("container-title") or [x.get("publisher", "")])[0],
                               reviewed=kind != "posted-content"))
    return out


def europe_pmc(week, stream):
    """PubMed, PubMed Central, medRxiv, bioRxiv and other preprints."""
    a, b = _span(week)
    query = f"{_any(AI_WORDS, 'TITLE:')} AND FIRST_PDATE:[{a} TO {b}]" + (f" AND {_any(EDU_WORDS, 'TITLE:')}" if stream == "education" else "")
    out, cursor = [], "*"
    for _ in range(3):
        j = get("https://www.ebi.ac.uk/europepmc/webservices/rest/search", {"query": query, "format": "json", "resultType": "core", "pageSize": 1000, "cursorMark": cursor}, timeout=90).json()
        for x in j["resultList"]["result"]:
            pmc, free = x.get("pmcid"), [u for u in (x.get("fullTextUrlList") or {}).get("fullTextUrl", []) if u.get("availabilityCode") in ("F", "OA")]
            out.append(row(x.get("title", ""), x.get("abstractText", ""), (x.get("authorString") or "").split(", "), x.get("firstPublicationDate", ""),
                           doi=x.get("doi") or "", other=f"pmc-{pmc or x['id']}", url=f"https://europepmc.org/article/{x['source']}/{x['id']}",
                           pdf=next((u["url"] for u in free if u.get("documentStyle") == "pdf"), ""),
                           xml=f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmc}/fullTextXML" if pmc and x.get("isOpenAccess") == "Y" else "",
                           venue=((x.get("journalInfo") or {}).get("journal") or {}).get("title", ""), reviewed=x.get("source") != "PPR"))
        if j.get("nextCursorMark") in (None, cursor) or len(j["resultList"]["result"]) < 1000:
            break
        cursor = j["nextCursorMark"]
    return out


def eric(week, stream):
    """The US education research database. It takes in records about a week late, so we ask for those added the week before: each is seen once."""
    from datetime import timedelta
    a, b = ((d - timedelta(days=7)).isoformat() for d in parse_week(week))
    docs = get("https://api.ies.ed.gov/eric/", {"search": f"{_any(AI_WORDS, 'title:')} AND e_fulldateadded:[{a} TO {b}]", "format": "json", "rows": 200,
                                               "fields": "id,title,author,description,source,url,publicationdate,peerreviewed,e_fulltextauth"}).json()["response"]["docs"]
    out = []
    for x in docs:
        url = x.get("url") or f"https://eric.ed.gov/?id={x['id']}"
        doi = m.group(1) if (m := re.search(r"doi\.org/(10\..+)", url)) else ""
        out.append(row(x.get("title", ""), x.get("description", ""), x.get("author") or [], x.get("publicationdate", ""), doi=doi, other=f"eric-{x['id']}",
                       url=f"https://eric.ed.gov/?id={x['id']}", venue=x.get("source", ""), reviewed=x.get("peerreviewed") == "T",
                       pdf=f"https://files.eric.ed.gov/fulltext/{x['id']}.pdf" if str(x.get("e_fulltextauth")) == "1" else ""))
    return out


def doaj(week, stream):
    """Open-access journals."""
    a, b = _span(week)
    query = f"{_any(AI_WORDS, 'bibjson.title:')} AND created_date:[{a} TO {b}]" + (f" AND {_any(EDU_WORDS, 'bibjson.title:')}" if stream == "education" else "")
    from urllib.parse import quote
    out = []
    for page in range(1, 6):
        found = get(f"https://doaj.org/api/search/articles/{quote(query, safe='')}", {"pageSize": 100, "page": page}).json()["results"]
        for x in found:
            j = x["bibjson"]
            doi = next((i["id"] for i in j.get("identifier", []) if i.get("type", "").lower() == "doi" and i.get("id")), "")
            link = next((l["url"] for l in j.get("link", []) if l.get("type") == "fulltext" and l.get("url")), "")
            out.append(row(j.get("title", ""), j.get("abstract", ""), [p.get("name", "") for p in j.get("author", [])], (x.get("created_date") or ""),
                           doi=doi, other=f"doaj-{x['id']}", url=link, pdf=link if link.lower().endswith(".pdf") else "", venue=(j.get("journal") or {}).get("title", ""), reviewed=True))
        if len(found) < 50:
            break
    return out


def hal(week, stream):
    """The French open archive, with papers from all over Europe."""
    a, b = _span(week)
    query = f"title_t:{_any(AI_WORDS)}" + (f" AND title_t:{_any(EDU_WORDS)}" if stream == "education" else "")
    docs = get("https://api.archives-ouvertes.fr/search/", {"q": query, "fq": f"submittedDate_tdate:[{a}T00:00:00Z TO {b}T23:59:59Z]", "rows": 300, "wt": "json",
                                                           "fl": "halId_s,title_s,abstract_s,authFullName_s,doiId_s,arxivId_s,fileMain_s,uri_s,producedDate_s,journalTitle_s"}).json()["response"]["docs"]
    return [row((x.get("title_s") or [""])[0], (x.get("abstract_s") or [""])[0], x.get("authFullName_s") or [], x.get("producedDate_s", ""), url=x.get("uri_s", ""),
                doi=f"10.48550/arxiv.{x['arxivId_s']}" if x.get("arxivId_s") else x.get("doiId_s", ""), other=f"hal-{x['halId_s']}", pdf=x.get("fileMain_s", ""),
                venue=x.get("journalTitle_s", "") or "HAL") for x in docs]


def zenodo(week, stream):
    """An open archive anybody can upload to, so the jury has to be strict here."""
    a, b = _span(week)
    query = f"title:{_any(AI_WORDS)} AND publication_date:[{a} TO {b}]" + (f" AND title:{_any(EDU_WORDS)}" if stream == "education" else "")
    out = []
    for page in range(1, 9):
        hits = get("https://zenodo.org/api/records", {"q": query, "type": "publication", "size": 25, "page": page}).json()["hits"]["hits"]
        for x in hits:
            m = x["metadata"]
            pdf = next((f["links"]["self"] for f in x.get("files") or [] if f.get("key", "").lower().endswith(".pdf")), "")
            out.append(row(m.get("title", ""), m.get("description", ""), [p.get("name", "") for p in m.get("creators", [])], m.get("publication_date", ""), doi=x.get("doi") or "",
                           other=f"zenodo-{x['id']}", url=f"https://zenodo.org/records/{x['id']}", pdf=pdf, venue=(m.get("journal") or {}).get("title", "") or "Zenodo", reviewed=None))
        if len(hits) < 25:
            break
    return out


def acl_anthology(week, stream):
    """Conference papers on language technology. The feed says what is new; the volume files hold the abstracts."""
    from email.utils import parsedate_to_datetime
    a, b = parse_week(week)
    feed = ET.fromstring(get("https://aclanthology.org/papers/index.xml").content)
    new = {i.findtext("guid", "") for i in feed.iter("item") if a <= parsedate_to_datetime(i.findtext("pubDate")).date() <= b}
    out = []
    for name in sorted({m.group(1) for g in new if (m := re.match(r"(\d{4}\.[a-z0-9]+)-", g))})[:12]:
        book = ET.fromstring(get(f"https://raw.githubusercontent.com/acl-org/acl-anthology/master/data/xml/{name}.xml", timeout=60).content)
        for vol in book.iter("volume"):
            for p in vol.iter("paper"):
                pid = f"{name}-{vol.get('id')}.{p.get('id')}"
                if pid in new and p.find("title") is not None and p.find("abstract") is not None:
                    out.append(row("".join(p.find("title").itertext()), "".join(p.find("abstract").itertext()),
                                   [f"{q.findtext('first') or ''} {q.findtext('last') or ''}".strip() for q in p.iter("author")], a.isoformat(), doi=p.findtext("doi") or "",
                                   other=f"acl-{pid}", url=f"https://aclanthology.org/{pid}/", pdf=f"https://aclanthology.org/{pid}.pdf", venue="ACL Anthology", reviewed=True))
    return out


def openaire(week, stream):
    """The European open science index: thousands of university archives and journals."""
    a, b = _span(week)
    out = []
    asks = [f'"artificial intelligence" AND {w}' for w in EDU_WORDS[:3]] if stream == "education" else [f'"{w}"' for w in AI_WORDS]
    for ask in asks + ["ChatGPT AND students"] * (stream == "education"):  # it does not understand longer combinations
        for page in (1, 2):
            found = get("https://api.openaire.eu/graph/v2/researchProducts", {"search": ask, "type": "publication", "fromPublicationDate": a, "toPublicationDate": b,
                                                                              "page": page, "pageSize": 100}, timeout=60).json()["results"]
            for x in found:
                where = x.get("instances") or []
                doi = next((i["value"] for i in (x.get("pids") or []) + [i for w in where for i in w.get("alternateIdentifiers") or []] if i.get("scheme") == "doi"), "")
                urls = [u for w in where for u in w.get("urls") or []]
                out.append(row(x.get("mainTitle") or "", max(x.get("descriptions") or [""], key=len), [p.get("fullName", "") for p in x.get("authors") or []],
                               x.get("publicationDate") or "", doi=doi, other=f"openaire-{x['id'].split('::')[-1]}", url=urls[0] if urls else "",
                               pdf=next((u for u in urls if u.lower().endswith(".pdf")), ""), venue=(x.get("container") or {}).get("name") or x.get("publisher") or ""))
            if len(found) < 100:
                break
    return out


def datacite(week, stream):
    """Where universities, institutes and figshare register reports, theses and preprints. arXiv and Zenodo are asked directly."""
    a, b = _span(week)
    query = f"titles.title:{_any(AI_WORDS)} AND created:[{a} TO {b}] AND NOT publisher:(arXiv OR Zenodo)" + (f" AND titles.title:{_any(EDU_WORDS)}" if stream == "education" else "")
    out = []
    for x in get("https://api.datacite.org/dois", {"query": query, "resource-type-id": "text,preprint,journal-article,conference-paper,report,dissertation", "page[size]": 500}, timeout=90).json()["data"]:
        m = x["attributes"]
        text = next((d.get("description") for d in m.get("descriptions") or [] if d.get("descriptionType") == "Abstract"), "")
        out.append(row((m.get("titles") or [{}])[0].get("title", ""), text or "", [c.get("name", "") for c in m.get("creators") or []], m.get("created", ""), doi=m["doi"],
                       pdf=next((u for u in m.get("contentUrl") or [] if u and u.lower().endswith(".pdf")), ""), venue=str(m.get("publisher") or "")))
    return out


# OpenAlex sorts papers by subject and tags them. The tags catch AI papers that it files under medicine, law and so on.
SUBJECT = {"education": "topics.subfield.id:3304", "general": "primary_topic.subfield.id:1702|1707"}  # education; artificial intelligence and computer vision
TAGS = "keywords.id:" + "|".join(f"keywords/{k}" for k in ("artificial-intelligence", "generative-ai", "chatgpt", "machine-learning", "deep-learning",
         "large-language-models", "natural-language-processing", "ai-agents", "ai-literacy", "artificial-intelligence-in-education",
         "generative-artificial-intelligence-in-education"))


def openalex(week, stream):
    """A very wide index. We list its papers by subject and let our own filter find the right ones. Its search costs ten times as much and turns away
    visitors without a key when it is busy. Each internet address may read 1,000 list pages a day, and a week takes about 300.
    A server has an address of its own; on a university network everybody shares one, so there it often runs out."""
    from datetime import timedelta
    a, b = parse_week(week)
    params = {"per-page": 100, "select": "id,doi,title,abstract_inverted_index,authorships,publication_date,best_oa_location,primary_location"}
    if key := os.environ.get("OPENALEX_API_KEY"):
        params["api_key"] = key

    def listed(ask: tuple) -> list:
        out = []
        for page in range(1, 101):
            found = get("https://api.openalex.org/works", params | {"filter": "publication_date:%s,type:article|preprint,has_abstract:true,%s" % ask, "page": page}, timeout=60).json()["results"]
            for x in found:
                best = x.get("best_oa_location") or {}
                words = sorted((i, w) for w, where in (x.get("abstract_inverted_index") or {}).items() for i in where)
                out.append(row(x.get("title") or "", " ".join(w for _, w in words), [p["author"].get("display_name") or "" for p in x.get("authorships", []) if p.get("author")],
                               x.get("publication_date") or "", doi=x.get("doi") or "", other=x["id"].rsplit("/", 1)[1], url=x["id"], pdf=best.get("pdf_url") or "",
                               venue=((x.get("primary_location") or {}).get("source") or {}).get("display_name") or ""))
            if len(found) < 100:
                break
        return out
    days = [a + timedelta(days=n) for n in range((b - a).days + 1)]  # day by day, because one list ends after 10,000 papers
    with ThreadPoolExecutor(4) as pool:
        rows = [r for part in pool.map(listed, [(d, which) for d in days for which in (SUBJECT[stream], TAGS)]) for r in part if r]
    return list({r["arxiv_id"]: r for r in rows}.values())


SOURCES = {"arxiv": ("arXiv", arxiv), "huggingface": ("Hugging Face daily papers", hugging_face), "crossref": ("Crossref: journals, conferences, SSRN, EdArXiv", crossref),
           "europepmc": ("Europe PMC: PubMed, medRxiv, bioRxiv", europe_pmc), "eric": ("ERIC education database", eric), "doaj": ("DOAJ open journals", doaj),
           "hal": ("HAL open archive", hal), "zenodo": ("Zenodo", zenodo), "acl": ("ACL Anthology", acl_anthology), "openaire": ("OpenAIRE: European archives", openaire),
           "datacite": ("DataCite: reports and theses", datacite), "openalex": ("OpenAlex", openalex),
           "hackernews": ("Hacker News: what people discuss", hacker_news)}
ONLY = {"eric": "education"}  # sources that make sense for one stream only


def collect(week: str, stream: str) -> tuple[list[dict], list[dict]]:
    """(papers of this stream, one line per source for the report). Fails only if arXiv does: a week without it would be a poor one."""
    def ask(name: str):
        try:
            return name, [r for r in SOURCES[name][1](week, stream) if r], ""
        except Exception as e:
            if name == "arxiv":
                raise
            log.warning("%s left out: %s: %s", name, type(e).__name__, str(e)[:160])
            return name, [], "it allowed us no more requests" if "429" in str(e) else "it did not answer"

    names = [n for n in SOURCES if ONLY.get(n, stream) == stream]
    with ThreadPoolExecutor(len(names)) as pool:
        answers = list(pool.map(ask, names))
    found, points, report = [], {}, []
    for name, rows, problem in answers:
        if name == "hackernews":
            points = {r["arxiv_id"]: r["signals"]["hn"] for r in rows}
        else:
            rows = [r for r in rows if not feeds.is_stale(r["published"], week) and AI.search(f"{r['title']}. {r['abstract']}")
                    and is_ai_in_education(r["title"], r["abstract"]) == (stream == "education")]
            for r in rows:
                r["signals"]["sources"] = [name]
            found.append(rows)
        report.append({"id": name, "name": SOURCES[name][0], "found": len(rows), "problem": problem})
    papers = feeds.merge(*found)
    for p in papers:
        p["signals"]["hn"] = points.get(p["arxiv_id"], 0)
    return papers, report
