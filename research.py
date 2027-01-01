"""Gathers several sources for one story, and checks that what was written came from them."""
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, quote_plus, urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

UA = {"User-Agent": "Mozilla/5.0 (compatible; DigestAgent/3.0)"}
MAIN_CHARS = 9000      # text kept from the story itself
EXTRA_CHARS = 4000     # text kept from each other source
MAX_EXTRA = 3          # other sources per story
MIN_SOURCE_CHARS = 400
NEWS_SEARCH = "https://www.bing.com/news/search?q={}&format=rss"

# Links in an article that are never a source for it.
NOT_SOURCES = ("facebook.", "twitter.", "x.com", "linkedin.", "instagram.", "youtube.", "youtu.be", "tiktok.",
               "reddit.", "whatsapp.", "google.", "apple.com", "spotify.", "amazon.com", "eventbrite.", "mailto")

COMPANIES = {
    "Google": r"Google|DV360|YouTube", "Amazon": r"Amazon", "Meta": r"Meta(?! ?data)\b|Facebook|Instagram",
    "Microsoft": r"Microsoft|Xandr", "The Trade Desk": r"The Trade Desk|Kokai|OpenPath", "Netflix": r"Netflix",
    "Disney": r"Disney|Hulu", "Roku": r"Roku", "Comcast": r"Comcast|FreeWheel|NBCU(?:niversal)?|Peacock",
    "Walmart": r"Walmart|Vizio", "Criteo": r"Criteo", "Magnite": r"Magnite", "PubMatic": r"PubMatic",
    "Index Exchange": r"Index Exchange", "OpenX": r"OpenX", "AppLovin": r"AppLovin", "Unity": r"Unity Ads|Unity Software",
    "Taboola": r"Taboola", "Outbrain": r"Outbrain|Teads", "LiveRamp": r"LiveRamp", "DoubleVerify": r"DoubleVerify",
    "Integral Ad Science": r"Integral Ad Science|\bIAS\b", "Viant": r"Viant", "StackAdapt": r"StackAdapt",
    "Samsung": r"Samsung", "TikTok": r"TikTok", "Pinterest": r"Pinterest", "Reddit": r"Reddit",
    "OpenAI": r"OpenAI|ChatGPT", "IAB": r"\bIAB\b", "Yahoo": r"Yahoo", "Instacart": r"Instacart",
}


def host(url: str) -> str:
    return (urlparse(url).hostname or "").removeprefix("www.")


def get(url: str, **kwargs):
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError("not a web address")
    resp = requests.get(url, headers=UA, timeout=15, **kwargs)
    resp.raise_for_status()
    return resp


def read_page(url: str, limit: int) -> tuple[str, list]:
    """Return (article text, links inside the article). Never raises."""
    try:
        soup = BeautifulSoup(get(url).text, "html.parser")
    except Exception as e:  # noqa: BLE001 - one unreadable page must not stop the run
        print(f"[fetch skip] {host(url)}: {type(e).__name__}", file=sys.stderr)
        return "", []
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    box = soup.find("article") or soup.body or soup
    paras = box.find_all(["p", "li"])
    text = " ".join(t for t in (p.get_text(" ", strip=True) for p in paras) if len(t) > 40)
    links = [(urljoin(url, a["href"]), a.get_text(" ", strip=True)) for p in paras for a in p.find_all("a", href=True)]
    return re.sub(r"\s+", " ", text)[:limit], links


def primary_links(url: str, links: list) -> list:
    """Pages on other sites that the article itself points to, such as a press release or a report."""
    out, seen = [], {host(url)}
    for link, _ in links:
        h = host(link)
        if not h or h in seen or any(bad in h or h == bad.rstrip(".") for bad in NOT_SOURCES):
            continue
        if len(urlparse(link).path) < 8:  # a home page, not a document
            continue
        seen.add(h)
        out.append(link)
    return out[:2]


def other_coverage(title: str, skip: set) -> list:
    """What other outlets wrote about the same story. Returns web addresses, never raises."""
    try:
        feed = feedparser.parse(get(NEWS_SEARCH.format(quote_plus(title[:120]))).content)
    except Exception as e:  # noqa: BLE001
        print(f"[news search skip] {type(e).__name__}", file=sys.stderr)
        return []
    words = key_words(title)
    out = []
    for entry in feed.entries[:10]:
        link = entry.get("link", "")
        link = parse_qs(urlparse(link).query).get("url", [link])[0]
        # A search returns loosely related pages too, so ask for real overlap with the headline.
        if len(words & key_words(entry.get("title", ""))) < 2 or host(link) in skip or not host(link):
            continue
        skip = skip | {host(link)}
        out.append(link)
    return out


SMALL = set("the a an and or of for to in on at by with from as is are its it new how why what will has have ad ads "
            "advertising adtech tech digital media marketing launches launch says more after over into your this that".split())


def key_words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]{3,}", text.lower()) if w not in SMALL}


def gather_sources(story: dict) -> list:
    """The story, then primary documents it links to, then other outlets. The story always comes first."""
    text, links = read_page(story["url"], MAIN_CHARS)
    if len(text) < len(story.get("fulltext", "")):
        text = story["fulltext"]
    sources = [{"name": story["source"], "url": story["url"], "text": text or story["snippet"], "kind": "story"}]
    used = {host(story["url"])}
    queue = [(u, "primary") for u in primary_links(story["url"], links)]
    queue += [(u, "coverage") for u in other_coverage(story["title"], used)]
    for url, kind in queue:
        if len(sources) > MAX_EXTRA:
            break
        if host(url) in used:
            continue
        used.add(host(url))
        body, _ = read_page(url, EXTRA_CHARS)
        if len(body) >= MIN_SOURCE_CHARS:
            sources.append({"name": host(url), "url": url, "text": body, "kind": kind})
        time.sleep(0.3)
    return sources


def gather_all(stories: list) -> list:
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(gather_sources, stories))


# ---------------------------------------------------------------------------
# Checks: a number may only appear in the email if it is in a source
# ---------------------------------------------------------------------------

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def numbers(text: str) -> set:
    return {n.replace(",", "").rstrip(".") for n in NUMBER.findall(text)}


def flat(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def unsupported_numbers(text: str, sources: list) -> set:
    """Numbers of two or more digits that are in the text but in none of the sources."""
    known = set().union(*(numbers(s["text"] + " " + s.get("title", "")) for s in sources))
    return {n for n in numbers(text) if len(n) > 1 and n not in known}


def quoted(item: dict, value: str, sources: list) -> bool:
    """True when the quote really is in the named source and really contains the value."""
    quote, index = flat(str(item.get("quote") or "")), item.get("source")
    if not isinstance(index, int) or not 0 <= index < len(sources) or len(quote) < 12:
        return False
    wanted = numbers(value)
    return bool(wanted) and wanted <= numbers(quote) and quote in flat(sources[index]["text"])


def keep_verified(article: dict, sources: list) -> dict:
    """Drop any figure or chart that can't be traced to the exact words of a source."""
    stats = [s for s in article.get("stats") or [] if isinstance(s, dict) and s.get("label")
             and quoted(s, str(s.get("value", "")), sources)]
    article["stats"] = stats[:3]
    chart = article.get("chart")
    bars = []
    if isinstance(chart, dict):
        for b in chart.get("bars") or []:
            if isinstance(b, dict) and isinstance(b.get("value"), (int, float)) and b["value"] >= 0 and b.get("label"):
                if quoted(b, f"{b['value']:g}", sources):
                    bars.append(b)
    # One bad bar makes the comparison misleading, so the whole chart goes.
    complete = isinstance(chart, dict) and 2 <= len(bars) == len(chart.get("bars") or []) <= 6
    article["chart"] = {**chart, "bars": bars} if complete and max(b["value"] for b in bars) > 0 else None
    return article


def company_mentions(candidates: list, top: int = 6) -> list:
    """How many of today's stories name each company. Counted in code, not by the model."""
    counts = Counter()
    for c in candidates:
        text = f"{c['title']} {c.get('fulltext') or c['snippet']}"
        counts.update(name for name, pattern in COMPANIES.items() if re.search(rf"\b(?:{pattern})", text))
    return [(name, n) for name, n in counts.most_common(top) if n >= 2]
