"""Shared pure text, identity and page helpers; no source orchestration or I/O."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag

CST = timezone(timedelta(hours=8))


def clean(value: object) -> str:
    return " ".join(str(value or "").split())


def item_id(source: str, kind: str, *parts: object) -> str:
    digest = hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()[:24]
    return f"{source}:{kind}:{digest}"


def stamp(value: object) -> str | None:
    try:
        seconds = float(value)
        if seconds > 10_000_000_000:
            seconds /= 1000
        return datetime.fromtimestamp(seconds, CST).isoformat() if seconds > 0 else None
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def parse_date(value: str | None) -> str | None:
    if not value:
        return None
    value = clean(value)
    # Only a whole date field is a timestamp. Never splice times across prose.
    match = re.fullmatch(
        r"(20[0-9]{2})[年/.-]([0-9]{1,2})[月/.-]([0-9]{1,2})日?"
        r"(?:(?: (?:星期|周)[一二三四五六日天])?[ T]([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?)?", value)
    if match:
        try:
            date = datetime(*map(int, match.groups("0")), tzinfo=CST)
        except ValueError:
            return None
        return date.isoformat() if match[4] else date.date().isoformat()
    for fmt in ("%A, %d %B %Y, %I:%M %p", "%A, %d %B %Y, %H:%M",
                "%d %B %Y, %I:%M %p", "%d %B %Y, %H:%M"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=CST).isoformat()
        except ValueError:
            pass
    return None


def is_login(html: str | BeautifulSoup) -> bool:
    soup = BeautifulSoup(html, "html.parser") if isinstance(html, str) else html
    if soup.select_one("input[type=password]"):
        return True
    # The school gateway returns HTTP 200 plus a small immediate SSO redirect.
    for script in soup.select("script:not([src])"):
        match = re.fullmatch(r"\s*(?:(?:window|top|self)\.)?location(?:\.href)?\s*=\s*"
                             r"['\"]([^'\"]+)['\"]\s*;?\s*", script.get_text())
        if match and urlparse(match[1]).hostname == "sso.stu.edu.cn":
            return True
    return False


def readable_text(node: Tag) -> str:
    """Consume an isolated content node, keeping paragraphs and table cells separate."""
    for child in node.select("script, style, noscript, template, iframe, svg, nav, form, [hidden], [aria-hidden=true]"):
        child.decompose()
    for br in node.select("br"):
        br.replace_with("\n")
    for row in reversed(node.select("tr")):
        cells = row.find_all(["td", "th"], recursive=False)
        if cells:
            row.replace_with("\n" + " | ".join(clean(c.get_text(" ")) for c in cells) + "\n")
    for block in node.select("p, section, div, li, h1, h2, h3, h4, blockquote, header, footer, dt, dd"):
        block.append("\n")
    return "\n".join(filter(None, map(clean, node.get_text().splitlines())))


def text_body(html: str, limit: int = 60000) -> str:
    soup = BeautifulSoup(html, "html.parser")
    node = soup.select_one("#docContent, #content, #vsb_content, .v_news_content, article, main")
    if not node:
        for child in soup.select("header, footer"):
            child.decompose()
    return readable_text(node or soup)[:limit]


def message_label(message: str) -> str:
    """Read a short result label from an error field, excluding any explanatory suffix."""
    return re.split(r"[\s:：,，。!！]", message.strip(), maxsplit=1)[0]


def published(text: str) -> str | None:
    dates = re.findall(r"(?<![0-9])20[0-9]{2}[-/.年][0-9]{1,2}[-/.月][0-9]{1,2}日?(?![0-9])", text)
    return dates[0] if len(dates) == 1 and parse_date(dates[0]) else None
