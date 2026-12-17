"""Fetch and parse RSS 2.0 and Atom feeds with the standard library only."""
from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

USER_AGENT = "MusicRadar/0.2 (personal new-music aggregator; +https://github.com/gregariouslocust/music-radar)"
TIMEOUT = 20

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.5"


def fetch(url: str, accept: str = FEED_ACCEPT) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read()


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = _TAG_RE.sub(" ", text)
    return _WS_RE.sub(" ", html.unescape(text)).strip()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _child_text(el: ET.Element, *names: str) -> str:
    for child in el:
        if _local(child.tag) in names and child.text:
            return child.text.strip()
    return ""


def _parse_date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        dt = None
    if dt is None:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


_FEED_LINK = re.compile(r"<link\b[^>]*>", re.I)
_ATTR = re.compile(r'(\w+)\s*=\s*["\']([^"\']*)["\']')


def discover(site_url: str) -> list[str]:
    """Find RSS/Atom feeds a site advertises in its <head> (rel="alternate")."""
    page = fetch(site_url, "text/html").decode("utf-8", "replace")
    found = []
    for tag in _FEED_LINK.findall(page):
        attrs = {k.lower(): v for k, v in _ATTR.findall(tag)}
        if attrs.get("rel", "").lower() == "alternate" and "xml" in attrs.get("type", "") and attrs.get("href"):
            found.append(urllib.parse.urljoin(site_url, html.unescape(attrs["href"])))
    return found


_BAD_AMP = re.compile(r"&(?!#\d+;|#x[0-9a-fA-F]+;|[a-zA-Z][a-zA-Z0-9]{1,31};)")
_NAMED = re.compile(r"&([a-zA-Z][a-zA-Z0-9]{1,31});")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_XML_ENTITIES = {"amp", "lt", "gt", "quot", "apos"}


def _sanitize(data: bytes) -> bytes:
    """Repair common feed mistakes: bare '&', HTML entities and control characters."""
    text = data.decode("utf-8", "replace")
    text = _CTRL.sub("", text)
    text = _BAD_AMP.sub("&amp;", text)

    def named(m):
        name = m.group(1)
        if name in _XML_ENTITIES:
            return m.group(0)
        ch = html.unescape(m.group(0))
        return ch if ch != m.group(0) else "&amp;" + name + ";"
    text = _NAMED.sub(named, text)
    return text.encode("utf-8")


def parse(data: bytes) -> list[dict]:
    """Return a list of {title, link, summary, published, categories} dicts."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        try:
            root = ET.fromstring(_sanitize(data))
        except ET.ParseError:
            return _parse_loose(data)
    items: list[dict] = []
    for el in root.iter():
        name = _local(el.tag)
        if name not in ("item", "entry"):
            continue
        title = strip_html(_child_text(el, "title"))
        link = ""
        categories: list[str] = []
        for child in el:
            cname = _local(child.tag)
            if cname == "link":
                href = child.get("href")
                if href and child.get("rel", "alternate") == "alternate":
                    link = link or href
                elif child.text and child.text.strip():
                    link = link or child.text.strip()
            elif cname == "category":
                term = child.get("term") or (child.text or "")
                if term.strip():
                    categories.append(strip_html(term))
        summary = strip_html(_child_text(el, "description", "summary", "encoded", "content"))
        published = _parse_date(_child_text(el, "pubDate", "published", "updated", "date"))
        items.append({
            "title": title,
            "link": link,
            "summary": summary[:1500],
            "published": published,
            "categories": categories,
        })
    return items


_BLOCK = re.compile(r"<(item|entry)\b[^>]*>(.*?)</\1>", re.S | re.I)
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)


def _field(block: str, *names: str) -> str:
    for n in names:
        m = re.search(rf"<{n}\b[^>]*>(.*?)</{n}>", block, re.S | re.I)
        if m:
            return _CDATA.sub(lambda x: x.group(1), m.group(1)).strip()
        if n == "link":
            m = re.search(r'<link\b[^>]*href="([^"]+)"', block, re.I)
            if m:
                return m.group(1)
    return ""


def _parse_loose(data: bytes) -> list[dict]:
    """Last resort for feeds that aren't valid XML: pull items out with regexes."""
    text = data.decode("utf-8", "replace")
    items = []
    for _, block in _BLOCK.findall(text):
        items.append({
            "title": strip_html(_field(block, "title")),
            "link": html.unescape(_field(block, "link")),
            "summary": strip_html(_field(block, "description", "summary", "content"))[:1500],
            "published": _parse_date(_field(block, "pubDate", "published", "updated")),
            "categories": [strip_html(_CDATA.sub(lambda x: x.group(1), c)) for c in re.findall(r"<category\b[^>]*>(.*?)</category>", block, re.S)],
        })
    return items
