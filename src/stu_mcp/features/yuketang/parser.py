"""Pure Rain Classroom decoders; malformed data never proves an empty snapshot."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime

from ...pagination import complete_list
from ...parsing import CST, clean, item_id, stamp, text_body
from ...runtime import AppError
from .schema import (
    ACTIVITY_LIMIT,
    ACTIVITY_LIST_FIELD,
    ANNOUNCEMENT_LIMIT,
    ANNOUNCEMENT_LIST_FIELD,
    COURSE_LIST_FIELD,
    COURSE_URL_TEMPLATE,
    EXERCISE_URL_TEMPLATE,
    MORE_FIELDS,
    PAGE_COUNT_FIELDS,
    TASK_TYPES,
    TOTAL_FIELDS,
)


@dataclass(frozen=True)
class Course:
    id: str
    title: str
    teacher: str
    term: int | str | None
    url: str


@dataclass(frozen=True)
class Inventory:
    courses: list[Course]
    semester: str | None
    complete: bool
    expected_terms: tuple[str, ...] = ()
    warning: str | None = None


@dataclass(frozen=True)
class Activities:
    items: list[dict]
    complete: bool


def _changed(message: str) -> AppError:
    return AppError("schema_changed", message, "yuketang")


def _records(payload: object, field: str, label: str) -> tuple[dict, dict, list[dict]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise _changed(f"雨课堂未返回可识别的{label}数据。")
    data = payload["data"]
    rows = data.get(field)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise _changed(f"雨课堂{label}列表字段发生变化；未把结构变化当作空结果。")
    return payload, data, rows


def _text(value: object, label: str) -> str:
    if value is not None and not isinstance(value, str):
        raise _changed(f"雨课堂{label}字段类型发生变化。")
    return clean(value)


def _object(value: object, label: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise _changed(f"雨课堂{label}字段类型发生变化。")
    return value


def _identity(value: object, label: str, *, numeric: bool = False) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise _changed(f"雨课堂{label}缺少可识别的标识。")
    identity = str(value)
    if not identity.strip() or numeric and re.fullmatch(r"[0-9]+", identity) is None:
        raise _changed(f"雨课堂{label}缺少可识别的标识。")
    return identity


def _time(value: object, label: str) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise _changed(f"雨课堂{label}字段类型发生变化。")
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        raise _changed(f"雨课堂{label}字段不是可识别的时间戳。") from None
    if not math.isfinite(number):
        raise _changed(f"雨课堂{label}字段不是可识别的时间戳。")
    result = stamp(value)
    if number > 0 and result is None:
        raise _changed(f"雨课堂{label}字段超出可识别的时间范围。")
    return result


def _page_complete(payload: dict, size: int, capacity: int | None = None) -> bool:
    """Unknown pagination types can retain records, but cannot authorize pruning."""
    if any(key in payload and payload[key] is not None and type(payload[key]) is not bool
           for key in MORE_FIELDS):
        return False
    for key in (*TOTAL_FIELDS, *PAGE_COUNT_FIELDS):
        if key not in payload or payload[key] is None:
            continue
        value = payload[key]
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            return False
        if re.fullmatch(r"[0-9]{1,12}", str(value)) is None:
            return False
        if key in TOTAL_FIELDS and int(value) != size:
            return False
    pagination = payload.get("pagination")
    if pagination is not None and (not isinstance(pagination, dict)
                                   or not _page_complete(pagination, size)):
        return False
    return complete_list(payload, size, capacity)


def campus_today() -> date:
    return datetime.now(CST).date()


def term_window(today: date) -> tuple[str, ...]:
    """Academic year starts in autumn. February and summer can span rosters."""
    year = today.year if today.month >= 9 else today.year - 1
    autumn, spring, summer = (f"{year}0{n}" for n in (1, 2, 3))
    if today.month == 2:
        return autumn, spring
    if 3 <= today.month <= 6:
        return (spring,)
    if today.month in (7, 8):
        return spring, summer, f"{year + 1}01"
    return (autumn,)


def parse_inventory(payload: object, *, retain: frozenset[tuple[str, str]] = frozenset(),
                    for_login: bool = False) -> Inventory:
    envelope, data, rows = _records(payload, COURSE_LIST_FIELD, "课程")
    courses, identities = [], set()
    for row in rows:
        cid = _identity(row.get("classroom_id"), "课程", numeric=True)
        if not cid.strip("0"):
            raise _changed("雨课堂课程缺少可识别的标识。")
        if cid in identities:
            raise _changed("雨课堂课程标识重复，无法确认当前课程范围。")
        identities.add(cid)
        nested = _object(row.get("course"), "课程名称")
        nested_title = _text(nested.get("name"), "课程名称")
        flat_title = _text(row.get("name"), "课程名称")
        title = nested_title or flat_title
        if not title:
            raise _changed("雨课堂课程缺少名称，保留原缓存。")
        teacher = _text(_object(row.get("teacher"), "教师").get("name"), "教师名称")
        term = row.get("term")
        if term is not None and (isinstance(term, bool) or not isinstance(term, (int, str))):
            raise _changed("雨课堂课程学期字段类型发生变化，无法确认当前课程范围。")
        courses.append(Course(cid, title, teacher, term, COURSE_URL_TEMPLATE.format(course_id=cid)))
    full = _page_complete(data, len(rows)) and _page_complete(envelope, len(rows))
    native = {str(c.term) for c in courses if re.fullmatch(r"20[0-9]{2}0[123]", str(c.term))}
    if not for_login and (native or not courses):
        expected = term_window(campus_today())
        present = native.intersection(expected)
        warning = None
        if not present:
            warning = "当前学期缺失，预期 " + "/".join(expected)
            # Historical fallback is readable but can never replace a reliable scope.
            previous = max((t for t in native if t < min(expected)), default=None)
            if previous:
                present.add(previous)
        selected = [c for c in courses if str(c.term) in present]
        selected.extend(c for c in courses if str(c.term) in native and str(c.term) < min(expected)
                        and str(c.term) not in present and (c.id, str(c.term)) in retain)
        if any(str(c.term) not in native for c in courses):
            warning = warning or "部分课堂学期无法识别"
        semester = next(iter(present)) if len(present) == 1 else None
        return Inventory(selected, semester, full and (not courses or warning is None), expected, warning)
    # Login proof describes the returned list independently of today's calendar.
    # Keep the legacy five-digit integer contract separate from six-digit terms.
    terms = [course.term for course in courses if type(course.term) is int]
    latest = max(terms) if terms else None
    complete = full and len(terms) == len(rows)
    selected = [course for course in courses if course.term == latest] if terms else courses
    unknown = not for_login and any(not re.fullmatch(r"20[0-9]{2}[123]", str(t)) for t in terms)
    return Inventory(selected, str(latest) if latest is not None else None, complete and not unknown,
                     warning="学期编码无法确认" if unknown else None)


def parse_activities(payload: object, course: Course, semester: str | None) -> Activities:
    envelope, data, rows = _records(payload, ACTIVITY_LIST_FIELD, "课程活动")
    items, identities = [], set()
    known_types = True
    for row in rows:
        title = _text(row.get("title"), "活动标题")
        if not title:
            raise _changed("雨课堂活动缺少标题，未把解析失败当作空列表。")
        content = _object(row.get("content"), "活动内容")
        raw_type = row.get("type")
        if raw_type is not None and (isinstance(raw_type, bool) or not isinstance(raw_type, (str, int))):
            raise _changed("雨课堂活动分类字段类型发生变化。")
        known_types &= type(raw_type) is int
        kind = "task" if type(raw_type) is int and raw_type in TASK_TYPES else "resource"
        raw_id = row.get("id")
        if isinstance(raw_id, bool) or raw_id is not None and not isinstance(raw_id, (str, int)):
            raise _changed("雨课堂活动标识字段类型发生变化。")
        identity = _identity(raw_id, "活动") if raw_id else title
        if identity in identities:
            raise _changed("雨课堂活动标识重复，无法唯一确定课程活动。")
        identities.add(identity)
        raw_leaf = content.get("leaf_id")
        if isinstance(raw_leaf, bool) or raw_leaf is not None and not isinstance(raw_leaf, (str, int)):
            raise _changed("雨课堂活动资源标识字段类型发生变化。")
        leaf = _identity(raw_leaf, "活动资源") if raw_leaf else ""
        url = (EXERCISE_URL_TEMPLATE.format(course_id=course.id, leaf_id=leaf)
               if re.fullmatch(r"[0-9]+", leaf) else course.url)
        items.append({
            "id": item_id("yuketang", kind, course.id, identity), "kind": kind, "title": title,
            "course": course.title, "url": url, "course_id": course.id, "semester": semester,
            "term": course.term, "activity_type": raw_type, "leaf_id": leaf or None,
            "due_at": _time(content.get("score_d"), "活动截止时间"), "status": "todo",
            "published_at": _time(row.get("create_time"), "活动发布时间"),
        })
    complete = (known_types and _page_complete(data, len(rows), ACTIVITY_LIMIT)
                and _page_complete(envelope, len(rows)))
    return Activities(items[:ACTIVITY_LIMIT], complete)


def parse_announcements(payload: object, course: Course) -> list[dict]:
    _, _, rows = _records(payload, ANNOUNCEMENT_LIST_FIELD, "课程公告")
    items, identities = [], set()
    for row in rows:
        identity = _identity(row.get("id"), "公告")
        if identity in identities:
            raise _changed("雨课堂公告标识重复，无法唯一确定课程公告。")
        identities.add(identity)
        content = row.get("content")
        if isinstance(content, dict):
            # Only the text field is content. Never serialize provider metadata.
            if not isinstance(content.get("text"), str):
                raise _changed("雨课堂公告正文结构无法识别。")
            content = content["text"]
        raw_body = _text(content, "公告正文")
        body = text_body(raw_body, 10000)
        title = _text(row.get("title"), "公告标题") or body
        if not title:
            raise _changed("雨课堂公告缺少标题和正文，保留原缓存。")
        published = _time(row.get("publish_time"), "公告发布时间")
        created = _time(row.get("create_time"), "公告创建时间")
        items.append({
            "id": item_id("yuketang", "notice", course.id, identity), "kind": "notice",
            "title": title[:200], "course": course.title, "body": body, "url": course.url,
            "published_at": published if row.get("publish_time") else created,
        })
    return items[:ANNOUNCEMENT_LIMIT]


@dataclass(frozen=True)
class FeedPage:
    items: list[dict]
    identities: set[str]
    total: int | None
    pages: int | None
    more: bool | None
    reliable: bool


def _page_metadata(envelope: dict, data: dict) -> tuple[int | None, int | None, bool | None]:
    """A contradictory outer/inner count cannot be used to prove completeness."""
    layers = [envelope, data]
    for parent in (envelope, data):
        nested = parent.get("pagination")
        if nested is not None:
            if not isinstance(nested, dict) or nested.get("pagination") is not None:
                raise _changed("雨课堂分页结构无法确认。")
            layers.append(nested)

    def value(keys, boolean=False):
        values = set()
        for layer in layers:
            for key in keys:
                raw = layer.get(key)
                if raw is None:
                    continue
                if boolean and type(raw) is bool:
                    values.add(raw)
                elif not boolean and isinstance(raw, (str, int)) and re.fullmatch(r"[0-9]{1,12}", str(raw)):
                    values.add(int(raw))
                else:
                    raise _changed("雨课堂分页标记无法识别。")
        if len(values) > 1:
            raise _changed("雨课堂分页标记相互冲突。")
        return next(iter(values), None)

    return value(TOTAL_FIELDS), value(PAGE_COUNT_FIELDS), value(MORE_FIELDS, True)


def parse_feed_page(payload: object, course: Course, semester: str | None, *, announcements: bool) -> FeedPage:
    if announcements:
        items = parse_announcements(payload, course)
        key = ANNOUNCEMENT_LIST_FIELD
    else:
        items = parse_activities(payload, course, semester).items
        key = ACTIVITY_LIST_FIELD
    data = payload["data"]
    rows = data[key]
    # Retain validated first-page rows even when paging metadata is unusable.
    identities = {str(row["id"]) for row in rows if row.get("id") is not None}
    reliable = len(identities) == len(rows) == len(items)
    if not announcements:
        reliable &= all(type(row.get("type")) is int and bool(row.get("id")) for row in rows)
    try:
        total, pages, more = _page_metadata(payload, data)
    except AppError:
        return FeedPage(items, identities, None, None, None, False)
    return FeedPage(items, identities, total, pages, more, reliable)


def classroom_sign(payload: dict) -> str:
    data = _object(payload.get("data"), "课堂")
    sign = data.get("course_sign")
    if not isinstance(sign, str) or not 0 < len(sign) <= 512 or not sign.strip():
        raise _changed("雨课堂没有返回可用的进度查询信息。")
    return sign


def parse_progress(payload: dict, leaves: set[str]) -> dict[str, dict]:
    schedules = _object(payload.get("data"), "进度").get("leaf_schedules")
    if not isinstance(schedules, dict):
        raise _changed("雨课堂未返回可识别的学习进度。")
    result = {}
    for leaf in leaves:
        entry = schedules.get(leaf)
        if type(entry) is int and entry == 1:
            done, total = 1, 1
        elif isinstance(entry, dict):
            done, total = entry.get("done"), entry.get("total")
        else:
            continue
        if type(done) is int and type(total) is int and 0 <= done <= total and total > 0:
            result[leaf] = {"done": done, "total": total,
                            "state": "complete" if done == total else "incomplete"}
    return result
