"""Reading restaurant websites politely: fetching, finding the menu pages, and turning them into text.

Rules (carried over from the pilot): one request at a time per site with a 1 s gap, a named user agent, no
bot-check workarounds (no disguised user agents, stealth plugins, CAPTCHA solving or proxies), delivery
platforms never crawled, social sites never fetched.
"""
import hashlib
import io
import json
import re
import threading
import time
from urllib.parse import urldefrag, urljoin, urlparse

import requests
import trafilatura
from bs4 import BeautifulSoup

UA = "MenuScout/0.1 (restaurant menu research tool)"
TIMEOUT = 12
MIN_GAP = 1.0
_host_locks: dict[str, threading.Lock] = {}
_host_last: dict[str, float] = {}
_locks_lock = threading.Lock()
last_status: dict[str, int] = {}  # URL -> HTTP status of a refused fetch
REFUSED = {401, 403, 429, 503}

# never crawled: delivery platforms, social and review sites, maps
SKIP = re.compile(r"deliveroo|just-?eat|ubereats|doordash|grubhub|postmates|seamless\.com|caviar|tripadvisor|yelp\.|"
                  r"facebook|instagram|tiktok|linkedin|youtube|//(www\.)?(x|twitter)\.com|google\.[a-z.]+/maps|goo\.gl|"
                  r"linktr\.ee|linkin\.bio", re.I)
NOT_OWN_SITE = re.compile(r"facebook|instagram|tiktok|linktr\.ee|linkin\.bio|ubereats|deliveroo|just-?eat|yelp\.|doordash|"
                          r"grubhub|postmates|seamless\.com|tripadvisor|google\.|wix\.com/?$", re.I)
MENU_WORDS = re.compile(r"(?<![a-z])(menus?|food|dine|dining|lunch|dinner|brunch|carte|kitchen|eat)(?![a-z])", re.I)
STRONG_TEXT = re.compile(r"^((view|see|our|the) )*((food|dinner|lunch|evening|main|all) )?menus?$|^food$")
FOOD_WORDS = re.compile(
    r"\b(chicken|beef|pork|lamb|duck|bacon|ham|sausage|chorizo|fish|salmon|cod|tuna|prawns?|shrimp|squid|steak|burger"
    r"|cheese|cheddar|mozzarella|halloumi|paneer|feta|egg|tofu|tempeh|seitan|falafel|hummus|mushrooms?|tomato|aubergine|eggplant"
    r"|spinach|chickpeas?|lentils?|beans|potato(es)?|chips|fries|salad|sauce|rice|noodles|pasta|gnocchi|lasagna|lasagne|risotto|curry"
    r"|soup|bread|pizza|served with|vegan|vegetarian|starters?|appetizers?|mains?|entrees?|desserts?|sides"
    r"|tikka|masala|korma|biryani|naan|samosa|tandoori|sushi|sashimi|ramen|gyoza|tempura|katsu|bao"
    r"|dumplings?|tacos?|burrito|quesadilla|kebab|wrap|tapas|paella|pho|pad thai|stir[- ]fry"
    r"|cake|tart|ice cream|gelato|sorbet|tiramisu|cheesecake|brownie|mousse|pudding|custard|chocolate|churros|baklava)\b", re.I)
MIN_FOOD_WORDS = 10
MAX_MENU_CHARS = 40000
MAX_FETCHES = 8
MAX_SECONDS = 90


def own_site(urls) -> str | None:
    return next((w for w in (urls or []) if w and not NOT_OWN_SITE.search(w)), None)


def _host_lock(host: str) -> threading.Lock:
    with _locks_lock:
        return _host_locks.setdefault(host, threading.Lock())


def get(url: str) -> requests.Response | None:
    try:
        host = urlparse(url).netloc.lower().removeprefix("www.")
    except ValueError:
        return None
    if not host or SKIP.search(url):
        return None
    with _host_lock(host):
        wait = MIN_GAP - (time.time() - _host_last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _host_last[host] = time.time()
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT, allow_redirects=True)
            r.raise_for_status()
            return r
        except requests.HTTPError as e:
            last_status[url] = e.response.status_code
            return None
        except (requests.RequestException, ValueError):
            return None


def html_text(html: str) -> str:
    txt = trafilatura.extract(html, include_tables=True, include_links=False) or ""
    if len(txt) < 200:
        soup = BeautifulSoup(html, "lxml")
        for t in soup(["script", "style", "nav", "footer", "header"]):
            t.decompose()
        txt = "\n".join(line for line in soup.get_text("\n").splitlines() if line.strip())
    return txt


def dedup(urls):
    return list(dict.fromkeys(urls))


def same_site(a: str, b: str) -> bool:
    host = lambda u: urlparse(u).netloc.lower().removeprefix("www.")
    return host(a) == host(b)


def schema_menus(base_url: str, soup) -> list[str]:
    out = []

    def walk(node):
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            for key in ("hasMenu", "menu"):
                v = node.get(key)
                for m in v if isinstance(v, list) else [v]:
                    if isinstance(m, dict):
                        m = m.get("url") or (m.get("@id") if "#" not in (m.get("@id") or "#") else None)
                    if isinstance(m, str) and m.strip():
                        out.append(urldefrag(urljoin(base_url, m.strip())).url)
            for v in node.values():
                if isinstance(v, (list, dict)):
                    walk(v)

    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            walk(json.loads(tag.string or ""))
        except Exception:
            continue
    return out


def candidates(base_url: str, html: str):
    """(strong, weak, links): strong = plainly the menu; weak = keyword match; links = every followable link."""
    soup = BeautifulSoup(html, "lxml")
    strong, weak, links = schema_menus(base_url, soup), [], []
    for a in soup.find_all("a", href=True):
        if a["href"].strip() == "#":
            continue
        href = urldefrag(urljoin(base_url, a["href"])).url
        if urlparse(href).scheme not in ("http", "https") or SKIP.search(href):
            continue
        text = " ".join(a.get_text(" ", strip=True).split())[:80]
        links.append({"url": href, "text": text})
        label = " ".join(re.sub(r"[^a-z]", " ", text.lower()).split())
        if STRONG_TEXT.match(label) and same_site(href, base_url) and not a["href"].startswith("#"):
            strong.append(href)
        elif MENU_WORDS.search(text) or MENU_WORDS.search(urlparse(href).path):
            weak.append(href)
    strong = dedup(strong)
    weak = [u for u in dedup(weak) if u not in strong]
    return strong, weak, links, soup


def menu_ok(text: str) -> bool:
    return len(FOOD_WORDS.findall(text)) >= MIN_FOOD_WORDS


def read_doc(resp, ocr=None) -> tuple[str, str]:
    """(kind, text) for one fetched URL. ocr(list_of_png) -> text is used for scanned PDFs and images."""
    url, ctype = resp.url, resp.headers.get("content-type", "").lower()
    if "pdf" in ctype or urlparse(url).path.lower().endswith(".pdf"):
        import pymupdf as fitz
        doc = fitz.open(stream=resp.content, filetype="pdf")
        text = "\n".join(p.get_text() for p in doc)
        if len(text.strip()) >= 100 or ocr is None:
            return "pdf", text
        return "image", ocr([p.get_pixmap(dpi=110).tobytes("png") for p in list(doc)[:5]])
    if ctype.startswith("image/"):
        if ocr is None:
            return "image", ""
        import pymupdf as fitz
        png = resp.content if "png" in ctype else fitz.Pixmap(io.BytesIO(resp.content)).tobytes("png")
        return "image", ocr([png])
    return "html", html_text(resp.text)


# ---------- JavaScript sites (optional: only if Playwright is installed) ----------
_render_slots = threading.Semaphore(2)


def can_render() -> bool:
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


class Rendered:
    def __init__(self, url, html):
        self.url, self.text, self.content, self.headers = url, html, html.encode(), {"content-type": "text/html"}


def render(url: str):
    """Load a page in headless Chromium (same user agent, images and fonts not loaded) for sites that build their
    content with JavaScript. Stops at any bot check: no stealth, no CAPTCHA solving."""
    if not can_render() or SKIP.search(url):
        return None
    host = urlparse(url).netloc.lower().removeprefix("www.")
    with _render_slots, _host_lock(host):
        wait = MIN_GAP - (time.time() - _host_last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _host_last[host] = time.time()
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                b = pw.chromium.launch()
                try:
                    pg = b.new_page(user_agent=UA)
                    pg.route("**/*", lambda r: r.abort() if r.request.resource_type in ("image", "font", "media") else r.continue_())
                    try:
                        pg.goto(url, wait_until="networkidle", timeout=25000)
                    except Exception:
                        pass
                    pg.wait_for_timeout(1200)
                    html = pg.content()
                    if BLOCK_PAGE.search(html_text(html)[:3000]):
                        return None
                    return Rendered(pg.url, html)
                finally:
                    b.close()
        except Exception:
            return None


BLOCK_PAGE = re.compile(r"access denied|forbidden|just a moment|attention required|verify you are (a )?human|"
                        r"checking your browser|enable javascript and cookies|request blocked", re.I)


def site_variants(website: str) -> list[str]:
    """The listed address, its root, then https / www variants (map data often has an old http or www form)."""
    w = website.strip()
    if not re.match(r"https?://", w, re.I):
        w = "http://" + w
    u = urlparse(w)
    host = u.netloc.lower()
    bare = host.removeprefix("www.")
    roots = [f"{u.scheme}://{host}/", f"https://{bare}/", f"https://www.{bare}/", f"http://{bare}/", f"http://www.{bare}/"]
    return dedup([w] + roots)


def read_site(website: str, pick_links=None, ocr=None) -> dict:
    """Find and read a restaurant's menu from its own site.
    pick_links(links) -> [urls] is asked only when no link is plainly labelled as the menu.
    Returns {homepage, home_html, home_url, menu_text, menu_urls, tried, error}."""
    out = {"homepage": "", "home_html": "", "home_url": None, "menu_text": "", "menu_urls": [], "tried": [], "error": None}
    variants = site_variants(website)
    pages = []
    for u in variants[:2]:  # the listed page and its site root
        p = get(u)
        if p is not None:
            pages.append(p)
    if not pages:
        for u in variants[2:]:  # https / www forms, until one answers
            p = get(u)
            if p is not None:
                pages.append(p)
                break
    if not pages:
        refused = [u for u in variants if last_status.get(u) in REFUSED]
        rp = render(refused[0]) if refused else None  # refused a plain script: one try in a real browser, same UA
        if rp is not None and len(html_text(rp.text)) > 200:
            pages.append(rp)
    if not pages:
        out["error"] = "website unreachable"
        return out
    pages.sort(key=lambda p: urlparse(p.url).path not in ("", "/"))  # the root first: its links come first
    if len(html_text(pages[0].text)) < 400 or not any(candidates(p.url, p.text)[0] + candidates(p.url, p.text)[1] for p in pages):
        rp = render(pages[0].url)  # an almost empty page or no menu-ish link: often a JavaScript-built site
        if rp is not None and len(html_text(rp.text)) > len(html_text(pages[0].text)):
            pages.insert(0, rp)
    home = pages[0]
    out["home_url"], out["home_html"] = home.url, home.text
    found = [candidates(p.url, p.text) for p in pages]
    strong = dedup(u for s, _, _, _ in found for u in s)
    weak = [u for u in dedup(u for _, w, _, _ in found for u in w) if u not in strong]
    links = list({l["url"]: l for _, _, ls, _ in found for l in ls}.values())
    out["homepage"] = html_text(home.text)[:6000] + "\n\nLINKS: " + " | ".join(dedup(l["text"] for l in links if l["text"]))[:2000]
    queue = dedup(strong + weak)
    if not strong and pick_links is not None and links:
        keyword = set(weak)
        ranked = [l for l in links if l["url"] in keyword] + [l for l in links if l["url"] not in keyword]
        queue = dedup((pick_links(ranked[:150]) or []) + weak)
    queue = dedup(queue + [home.url])  # the homepage itself may hold the menu
    kept, seen, start, originals, renders = [], set(), time.monotonic(), set(queue), [0]
    while queue and len(out["tried"]) < MAX_FETCHES and sum(len(t) for _, t in kept) < MAX_MENU_CHARS:
        if time.monotonic() - start > MAX_SECONDS:
            break
        url = queue.pop(0)
        if url in out["tried"]:
            continue
        out["tried"].append(url)
        resp = home if url == home.url else get(url)
        if resp is None and last_status.get(url) in REFUSED and renders[0] < 2:
            renders[0] += 1
            resp = render(url)
        if resp is None:
            continue
        try:
            kind, text = read_doc(resp, ocr)
        except Exception:
            continue
        if kind == "html" and not menu_ok(text) and renders[0] < 2:  # a menu page built by JavaScript
            renders[0] += 1
            rp = render(resp.url)
            if rp is not None and len(FOOD_WORDS.findall(html_text(rp.text))) > len(FOOD_WORDS.findall(text)):
                resp, text = rp, html_text(rp.text)
        digest = hashlib.sha1(text.strip().encode()).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        if menu_ok(text):
            kept.append((resp.url, text))
        elif kind == "html" and url in originals:  # a "Menus" page linking to PDFs or sub-menus: follow one level
            s, w, ls, _ = candidates(resp.url, resp.text)
            pdfs = [l["url"] for l in ls if urlparse(l["url"]).path.lower().endswith(".pdf")]
            follow = [u for u in dedup([u for u in pdfs if u in s or u in w] + s + pdfs + w)
                      if u != resp.url and u not in out["tried"] and urlparse(u).path not in ("", "/")][:6]
            queue[:0] = follow
    out["menu_urls"] = [u for u, _ in kept]
    out["menu_text"] = "\n\n".join(f"=== {u} ===\n{t}" for u, t in kept)[:MAX_MENU_CHARS]
    if not kept:
        out["error"] = "no readable menu found on the website"
    return out
