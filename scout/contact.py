"""Contact details from a restaurant's own website: emails, phones, contact page, message form, social links.
Social links are recorded, never fetched; forms are detected, never submitted. No model calls."""
import re
from urllib.parse import unquote, urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup

from .web import get

CONTACT_PAGES = [re.compile(p, re.I) for p in (r"contact|get in touch", r"find us|location|visit|where", r"about|story|team")]
EMAIL = re.compile(r"[a-z0-9][a-z0-9._%+-]*@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}", re.I)
NOT_EMAIL = re.compile(r"\.(png|jpe?g|gif|webp|svg)$|sentry|wixpress|example\.|domain\.com|yourname|@email\.|godaddy|squarespace", re.I)
PHONES = {
    "us": re.compile(r"(?<![\d+])(?:\+?1[\s.-]?)?\(?[2-9]\d{2}\)?[\s.-]?[2-9]\d{2}[\s.-]?\d{4}(?!\d)"),
    "gb": re.compile(r"(?<![\d+])(?:\+44\s?(?:\(0\)\s?)?|\(?0)\d[\d\s()-]{8,13}\d(?!\d)"),
    "other": re.compile(r"(?<![\d])\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}(?!\d)"),
}
SOCIAL = {
    "instagram": re.compile(r"instagram\.com/(?!p/|reel/|explore/|accounts/)[\w.]+", re.I),
    "facebook": re.compile(r"facebook\.com/(?!sharer|share|dialog|plugins|tr\b)[\w.-]+", re.I),
    "tiktok": re.compile(r"tiktok\.com/@[\w.]+", re.I),
    "x": re.compile(r"(?://|\.)(?:x|twitter)\.com/(?!intent|share|home)\w+", re.I),
}
FORM_SERVICES = re.compile(r"docs\.google\.com/forms|forms\.gle|typeform\.com|jotform|formstack|wufoo|cognitoforms|tally\.so|hsforms", re.I)
NOT_MESSAGE_FORM = re.compile(r"search|newsletter|subscribe|mailing|sign.?up|login|log.?in|password|cart|checkout|reserv|booking", re.I)
ROLE_INBOX = re.compile(r"^(press|media|pr|marketing|careers|jobs|hr|recruit|accounts|billing|invoices?|privacy|legal|"
                        r"orders?|catering|events?|noreply|no-reply|donotreply)@", re.I)


def _cf(hexstr: str) -> str:
    key = int(hexstr[:2], 16)
    return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr), 2))


def scan(base_url, html, found, phone_re):
    soup = BeautifulSoup(html, "lxml")
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        low = href.lower()
        if low.startswith("mailto:"):
            found["emails"].append(unquote(href[7:].split("?")[0]))
        elif low.startswith("tel:"):
            found["phones"].append(unquote(href[4:]))
        elif "/cdn-cgi/l/email-protection#" in href:
            try:
                found["emails"].append(_cf(href.split("#", 1)[1]))
            except ValueError:
                pass
        for name, pat in SOCIAL.items():
            if name not in found["socials"] and pat.search(href):
                found["socials"][name] = href
    if not found["form"]:
        for f in soup.find_all("form"):
            attrs = " ".join(str(v) for v in [f.get("id"), f.get("class"), f.get("action"), f.get("name")] if v)
            if f.find("textarea") and not NOT_MESSAGE_FORM.search(attrs):
                found["form"] = base_url
        if any(FORM_SERVICES.search(t.get("src", "")) for t in soup.find_all(["iframe", "script"])):
            found["form"] = base_url
    for tag in soup.select("[data-cfemail]"):
        try:
            found["emails"].append(_cf(tag["data-cfemail"]))
        except ValueError:
            pass
    for t in soup(["script", "style"]):
        t.decompose()
    text = soup.get_text(" ")
    found["emails"] += EMAIL.findall(text)
    found["phones"] += [m.group(0) for m in phone_re.finditer(text)]
    return soup


def contact_links(base_url, soup):
    host = lambda u: urlparse(u).netloc.lower().removeprefix("www.")
    ranked = []
    for a in soup.find_all("a", href=True):
        href = urldefrag(urljoin(base_url, a["href"])).url
        if host(href) != host(base_url) or href.rstrip("/") == base_url.rstrip("/"):
            continue
        label = a.get_text(" ", strip=True)[:60] + " " + urlparse(href).path
        rank = next((i for i, p in enumerate(CONTACT_PAGES) if p.search(label)), None)
        if rank is not None:
            ranked.append((rank, href))
    return list(dict.fromkeys(u for _, u in sorted(ranked, key=lambda x: x[0])))[:2]


def find_contacts(home_url: str, home_html: str, country: str) -> dict:
    """Reads the homepage (already fetched) plus up to 2 contact / find-us / about pages."""
    phone_re = PHONES.get(country, PHONES["other"])
    found = {"emails": [], "phones": [], "socials": {}, "form": None}
    contact_url, about_text = None, ""
    soup = scan(home_url, home_html, found, phone_re)
    for u in contact_links(home_url, soup):
        resp = get(u)
        if resp is None:
            continue
        s = scan(resp.url, resp.text, found, phone_re)
        if contact_url is None and CONTACT_PAGES[0].search(u):
            contact_url = resp.url
        if CONTACT_PAGES[2].search(u):
            about_text = s.get_text(" ")[:3000]
    emails = list(dict.fromkeys(e.strip(" .").lower() for e in found["emails"]
                                if EMAIL.fullmatch(e.strip(" .")) and not NOT_EMAIL.search(e)))
    phones, seen = [], set()
    for p in found["phones"]:
        d = re.sub(r"\D", "", p)
        if 9 <= len(d) <= 15 and d not in seen:
            seen.add(d)
            phones.append(" ".join(p.split()))
    return {"emails": [e for e in emails if not ROLE_INBOX.match(e)] + [e for e in emails if ROLE_INBOX.match(e)],
            "phones": phones[:3], "contact_url": contact_url, "form": found["form"], "socials": found["socials"],
            "about_text": " ".join(about_text.split())}
