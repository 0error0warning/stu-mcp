"""Extract article text, never execute scripts or mistake an interstitial for it."""
from __future__ import annotations

import re
from html import unescape

from bs4 import BeautifulSoup

from ...parsing import clean, readable_text, stamp
from ...runtime import AppError


def _literal(scripts: str, key: str) -> str:
    # Only a quoted string RHS, optionally inside the known HTML decoder. No eval.
    pattern = (r"(?<![\w$])" + re.escape(key) + r"\s*=\s*(?:htmlDecode\(\s*)?"
               r'''("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')(?=\s*\)?\s*;)''')
    match = re.search(pattern, scripts, re.S)
    if not match:
        return ""

    def escape(m):
        value = m[0][1:]
        if value.startswith(("u", "x")):
            return chr(int(value[1:], 16))
        return {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
                "v": "\v", "0": "\0", "\n": "", "\r\n": ""}.get(value, value)

    value = re.sub(r"\\(?:u[\da-fA-F]{4}|x[\da-fA-F]{2}|\r\n|.)", escape,
                   match[1][1:-1], flags=re.S)
    # Combine valid JS UTF-16 surrogate pairs and replace malformed lone surrogates.
    return value.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def _check_interstitial(soup) -> None:
    """Only classify an isolated service message, never phrases in article prose."""
    gate = soup.select_one(".weui-msg__text-area, #js_verify, .weui_msg")
    if gate and gate.get("id") == "js_verify":
        raise AppError("captcha_required", "来源要求人工验证，请在原文页面检查。", "wechat")
    if gate:
        prompt = gate.select_one(".weui-msg__title, h1, h2") or gate
    elif soup.select_one("#activity-name, #js_content"):
        return
    else:
        prompt = soup.select_one("h1, h2") or soup.select_one("title") or soup
    message = clean(prompt.get_text(" ", strip=True)).rstrip("。！!")
    if message in {"访问过于频繁", "操作过于频繁"}:
        raise AppError("rate_limited", "来源限制访问频率，请稍后重试。", "wechat")
    if message in {"环境异常", "完成验证后即可继续访问", "安全验证", "请输入验证码"}:
        raise AppError("captcha_required", "来源要求人工验证，请在原文页面检查。", "wechat")
    if message in {"参数错误", "该内容已被发布者删除", "此内容已被删除", "内容已被删除",
                   "该内容无法查看", "此内容因违规无法查看", "链接已过期"}:
        raise AppError("article_unavailable", "文章链接无效、已删除或当前不可查看，请核对原文。", "wechat")


def parse_article(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    scripts = "\n".join(script.get_text() for script in soup.select("script:not([src])"))

    def text(selector):
        node = soup.select_one(selector)
        return clean(node.get_text()) if node else ""

    def meta(name):
        node = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        return clean(node.get("content")) if node else ""

    title = text("#activity-name") or meta("og:title") or clean(unescape(_literal(scripts, "msg_title")))
    account = text("#js_name") or clean(unescape(_literal(scripts, "nickname")))
    author = meta("author") or text("#js_author_name, #meta_content > .rich_media_meta_text:not(#publish_time)")
    ct = re.search(r'''\b(?:var\s+)?ct\s*=\s*["']?(\d{10})\b''', scripts)
    # Prefer the source epoch over browser-localized display dates.
    published = (stamp(ct[1]) if ct else None) or meta("article:published_time") or text("#publish_time")

    node = soup.select_one("#js_content")
    method, body, image_count = "dom", "", 0
    if node is not None:
        image_count = len(node.select("img"))
        body = readable_text(node)
    if len("".join(body.split())) < 20:
        literal = _literal(scripts, "content_noencode")
        if literal:
            method = "content_noencode"
            fragment = BeautifulSoup(unescape(literal), "html.parser")
            image_count = len(fragment.select("img"))
            body = readable_text(fragment)

    short = len("".join(body.split())) < 20
    if short or not title or not (account or published):
        _check_interstitial(soup)
    if not title or not (account or published):
        raise AppError("schema_changed", "未识别到完整文章元数据；未把页面当成正文。", "wechat")
    if short:
        raise AppError("insufficient_content", "正文不足 20 个非空白字符，可能是纯图片、音视频或尚未加载；未做 OCR。", "wechat")
    return {"title": title, "account": account or None, "author": author or None,
            "published_at": published or None, "text": body, "extraction": method,
            "image_count": image_count, "identity_verified": False}
