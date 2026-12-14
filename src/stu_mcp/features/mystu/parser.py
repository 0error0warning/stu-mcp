"""Pure source decoders. Unknown pages and ambiguous identities are not empty snapshots."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup, NavigableString

from ...pagination import complete_list
from ...parsing import clean, is_login, item_id, parse_date, readable_text, stamp
from ...runtime import AppError
from .schema import (
    ACTIVITY_FIELDS,
    ACTIVITY_LIMIT,
    ACTIVITY_LINK_SELECTOR,
    ACTIVITY_LIST_FIELD,
    ACTIVITY_SELECTOR,
    ACTIVITY_TITLE_SELECTOR,
    ARRAY_FIELDS_FIELD,
    ASSIGNMENT_PAGE_SELECTOR,
    COURSE_CONTENT_SELECTOR,
    COURSE_FIELDS,
    DESCRIPTION_SELECTOR,
    DETAIL_FIELDS,
    EVENT_LIMIT,
    ITEMS_FIELD,
    NO_DUE_DATE,
    SCHEDULE_FIELDS,
    TASK_CATEGORIES,
)


def schema_error(message: str) -> AppError:
    return AppError("schema_changed", message, "mystu")


def payload_records(payload: dict) -> list[dict]:
    """Decode the observed object/column-array variants without dropping malformed rows."""
    if not isinstance(payload, dict) or not isinstance(payload.get(ITEMS_FIELD), list):
        raise schema_error("MySTU 未返回可识别的记录列表；未把结构变化当作空结果。")
    rows = payload[ITEMS_FIELD]
    fields = []
    if any(isinstance(row, list) for row in rows):
        raw_fields = payload.get(ARRAY_FIELDS_FIELD)
        if not isinstance(raw_fields, str):
            raise schema_error("MySTU 数组记录缺少列名。")
        fields = [field.strip() for field in raw_fields.split(",")]
        if not fields or any(not field for field in fields) or len(set(fields)) != len(fields):
            raise schema_error("MySTU 数组记录的列名缺失或重复。")
    result = []
    for row in rows:
        if isinstance(row, dict):
            result.append(dict(row))
        elif isinstance(row, list) and len(row) == len(fields):
            result.append(dict(zip(fields, row, strict=True)))
        else:
            raise schema_error("MySTU 记录与列名不匹配，保留原缓存。")
    return result


def current_courses(courses: list[dict]) -> list[dict]:
    dated = [course for course in courses if type(course.get(COURSE_FIELDS["year"])) is int
             and type(course.get(COURSE_FIELDS["term"])) is int]
    if not dated:
        return courses
    term = max((course[COURSE_FIELDS["year"]], course[COURSE_FIELDS["term"]]) for course in dated)
    return [course for course in dated
            if (course[COURSE_FIELDS["year"]], course[COURSE_FIELDS["term"]]) == term]


@dataclass(frozen=True)
class Course:
    id: str
    title: str
    url: str
    year: object
    term: object
    teacher: str


@dataclass(frozen=True)
class Inventory:
    courses: list[Course]
    complete: bool
    semester: str | None


@dataclass(frozen=True)
class Activity:
    title: str
    url: str
    category: str
    due_at: str | None
    description: str
    moodle_type: str | None = None
    inline_id: str | None = None

    @property
    def kind(self) -> str:
        return "task" if self.category in TASK_CATEGORIES else "resource"


@dataclass(frozen=True)
class Activities:
    items: list[Activity]
    complete: bool


def optional_text(value: object, label: str) -> str:
    if isinstance(value, bool) or value is not None and not isinstance(value, (str, int, float)):
        raise schema_error(f"MySTU {label}字段类型发生变化。")
    return clean(value)


def course_url(value: object) -> str:
    """Upgrade the observed legacy ELC link; never enable authenticated HTTP."""
    url = optional_text(value, "课程链接")
    try:
        parsed = urlparse(url)
        query = parse_qs(parsed.query, keep_blank_values=True)
        if (parsed.scheme == "http" and parsed.hostname == "my.stu.edu.cn"
                and parsed.port in {None, 80} and not parsed.username and not parsed.password
                and not parsed.fragment and parsed.path == "/courses/elc/course/view.php"
                and set(query) == {"id"} and len(query["id"]) == 1
                and re.fullmatch(r"[0-9]{1,20}", query["id"][0])):
            return urlunparse(parsed._replace(scheme="https", netloc="my.stu.edu.cn"))
    except ValueError:
        pass  # The adapter's existing URL policy rejects malformed/unknown links.
    return url


def parse_inventory(payload: dict) -> Inventory:
    courses = payload_records(payload)
    known_ids: dict[str, set[tuple[int, int] | None]] = {}
    for course in courses:
        if isinstance(course.get(COURSE_FIELDS["id"]), bool):
            raise schema_error("MySTU 课程标识变为布尔值，无法确认当前课程范围。")
        if any(isinstance(course.get(COURSE_FIELDS[field]), bool) for field in ("year", "term")):
            raise schema_error("MySTU 课程年份或学期变为布尔值，无法确认当前课程范围。")
        identity = course.get(COURSE_FIELDS["id"]) or course.get(COURSE_FIELDS["url"])
        if not isinstance(identity, (str, int)) or isinstance(identity, bool) or not str(identity).strip():
            raise schema_error("MySTU 课程缺少可识别的记录。")
        cid = str(identity)
        year, term = (course.get(COURSE_FIELDS[field]) for field in ("year", "term"))
        dated_term = (year, term) if type(year) is int and type(term) is int else None
        previous_terms = known_ids.setdefault(cid, set())
        # Reused IDs across known terms are legitimate; an unknown term cannot
        # establish that two records represent different course occurrences.
        if previous_terms and (dated_term is None or None in previous_terms or dated_term in previous_terms):
            raise schema_error("MySTU 课程标识重复，无法确认当前课程范围。")
        previous_terms.add(dated_term)
    selected = current_courses(courses)
    dated = [course for course in courses if type(course.get(COURSE_FIELDS["year"])) is int
             and type(course.get(COURSE_FIELDS["term"])) is int]
    complete = complete_list(payload, len(courses)) and len(dated) == len(courses)
    semester = (f"{selected[0][COURSE_FIELDS['year']]}-{selected[0][COURSE_FIELDS['term']]}"
                if selected and dated else None)
    result = []
    for course in selected:
        name = next((course.get(key) for key in COURSE_FIELDS["title"] if course.get(key)), None)
        title = optional_text(name, "课程名称")
        if not title:
            raise schema_error("MySTU 课程缺少名称，保留原缓存。")
        result.append(Course(
            id=str(course.get(COURSE_FIELDS["id"]) or course[COURSE_FIELDS["url"]]), title=title,
            url=course_url(course.get(COURSE_FIELDS["url"])),
            year=course.get(COURSE_FIELDS["year"]), term=course.get(COURSE_FIELDS["term"]),
            teacher=optional_text(course.get(COURSE_FIELDS["teacher"]), "教师")))
    return Inventory(result, complete, semester)


def _module(url: str) -> str:
    try:
        return urlparse(url).path.partition("/mod/")[2].partition("/")[0]
    except ValueError:
        raise schema_error("活动链接格式无法识别。") from None


def decode_activities(rows: list, *, complete: bool) -> Activities:
    if any(not isinstance(row, dict) for row in rows):
        raise schema_error("MySTU 活动字段发生变化。")
    result, identities = [], set()
    for row in rows[:ACTIVITY_LIMIT]:
        if isinstance(row.get(ACTIVITY_FIELDS["due_at"]), bool):
            raise schema_error("MySTU 活动截止时间字段类型发生变化。")
        title = optional_text(row.get(ACTIVITY_FIELDS["title"]), "活动标题")
        if not title:
            raise schema_error("MySTU 活动缺少标题，未把解析失败当作空列表。")
        link = optional_text(row.get(ACTIVITY_FIELDS["url"]), "活动链接")
        category = optional_text(row.get(ACTIVITY_FIELDS["category"]), "活动分类") or "resource"
        moodle_type = _module(link) or row.get("moodleType")
        if moodle_type not in ("assignment", "assign", "quiz", "label"):
            moodle_type = category if category in TASK_CATEGORIES else None
        inline_id = row.get("inlineId") if category == "label" else None
        if inline_id is not None and (not isinstance(inline_id, str) or not re.fullmatch(r"module-[0-9]+", inline_id)):
            raise schema_error("ELC 课程说明缺少稳定模块编号。")
        activity = Activity(
            title=title, url=link, category=category, moodle_type=moodle_type, inline_id=inline_id,
            due_at=stamp(row.get(ACTIVITY_FIELDS["due_at"])),
            description=(row["description"] if inline_id and isinstance(row.get("description"), str)
                         else optional_text(row.get(ACTIVITY_FIELDS["description"]), "活动内容"))[:6000])
        identity = (activity.kind, activity.inline_id or activity.url or activity.title)
        if identity in identities:
            raise schema_error("MySTU 活动标识重复，无法确认课程活动范围。")
        identities.add(identity)
        result.append(activity)
    return Activities(result, complete)


def parse_activities(payload: dict) -> Activities:
    rows = payload.get(ACTIVITY_LIST_FIELD) if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise schema_error("MySTU 活动字段发生变化。")
    return decode_activities(rows, complete=complete_list(payload, len(rows), ACTIVITY_LIMIT))


def parse_elc(html: str, base: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    if is_login(soup):
        raise AppError("needs_elc_login", "ELC 会话需要重新登录；请在 MCP 宿主终端运行 stu-mcp login mystu。", "mystu")
    if len(soup.select(COURSE_CONTENT_SELECTOR)) != 1:
        raise schema_error("ELC 未返回唯一可识别的课程内容。")
    records, seen = [], set()
    for node in soup.select(ACTIVITY_SELECTOR):
        if "modtype_label" in node.get("class", []):
            # Keep the label under its own stable module id, never a quoted link.
            key = node.get("id", "")
            content = node.select_one(".contentwithoutlink, .activity-description, .description") or node
            body = readable_text(content)
            if body and re.fullmatch(r"module-[0-9]+", key):
                records.append({"activityTitle": body[:90], "activityUrl": base,
                                "activityCategory": "label", "moodleType": "label",
                                "inlineId": key, "description": body[:4000]})
            continue
        link = node.select_one(ACTIVITY_LINK_SELECTOR)
        if link is None:
            raise schema_error("ELC 部分活动缺少链接，保留原缓存。")
        url = urljoin(base, str(link["href"]))
        category = _module(url) or "resource"
        title_node = node.select_one(ACTIVITY_TITLE_SELECTOR) or link
        title = clean(title_node.get_text(" ", strip=True))
        if not title or url in seen:
            raise schema_error("ELC 活动缺少标题或标识重复，保留原缓存。")
        records.append({"activityTitle": title, "activityUrl": url,
                        "activityCategory": "assignment" if category in {"assign", "quiz"} else category,
                        "moodleType": category, "description": clean(node.get_text(" ", strip=True))[:4000]})
        seen.add(url)
    return records


def _detail_rows(scope):
    for row in scope.select("tr"):
        if row.find_parent(class_=["quizattemptsummary", "groupmanagementtable"]):
            continue
        cells = row.find_all(["th", "td"], recursive=False)
        if len(cells) == 2 and not row.find("table"):
            yield cells[0], cells[1]
    for term in scope.select("dt"):
        sibling = term.find_next_sibling()
        if sibling and sibling.name == "dd":
            yield term, sibling


def _evidence(scope, kind: str | None) -> dict:
    """Collect bounded page observations, without form data, member lists or file URLs."""
    evidence = {}

    def collect(key, values, width=500):
        texts = []
        for value in values:
            text = clean(value)
            if not text:
                continue
            if len(texts) == 20:
                evidence["truncated"] = True
                break
            if len(text) > width:
                evidence["truncated"] = True
            texts.append(text[:width])
        if texts:
            evidence[key] = texts

    groups = scope.select("table.groupmanagementtable")
    assignment = kind in (None, "assignment", "assign")
    if assignment and len(groups) == 1:
        collect("group_files", (a.get_text(" ") for a in groups[0].select(".files a")), 200)
    elif assignment and groups:
        evidence["group_files_ambiguous"] = True
    for group in groups:
        group.decompose()

    messages = []
    if assignment:
        files = scope.select("#userfiles .files a, .submissionstatustable .fileuploadsubmission a")
        collect("files", (a.get_text(" ") for a in files), 200)
        if scope.select_one("input[name=action][value=finalize], [name=formarking]"):
            evidence["finalize_control"] = True
        upload = scope.select_one("#userfiles")
        if upload:
            for node in upload.select(".files"):
                node.decompose()
            messages.append(upload.get_text(" "))
            # Older Moodle may append a note directly after the upload container.
            if type(upload.next_sibling) is NavigableString:
                messages.append(upload.next_sibling)
    if kind in (None, "quiz"):
        cells = scope.select("table.quizattemptsummary td:has(.statedetails)")
        collect("attempts", (cell.get_text(" ") for cell in cells))
    buttons = scope.select("button, input[type=submit], input[type=button]")
    collect("actions", (b.get_text(" ") if b.name == "button" else b.get("value") for b in buttons), 150)
    messages.extend(node.get_text(" ") for node in
                    scope.select(".notifymessage, .notifyproblem, .quizinfo, [role=status]", limit=21))
    collect("messages", messages)
    return evidence


def parse_assignment(html: str, moodle_type: str | None = None) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    if is_login(soup):
        raise AppError("needs_elc_login", "作业详情需要学校页面登录。", "mystu")
    for node in soup.select("nav, aside, header, footer, .logininfo, .breadcrumb, .block_navigation, "
                            "script, style, template, noscript, [hidden], [aria-hidden=true]"):
        node.decompose()
    scope = soup.select_one("#region-main") or soup
    intros = scope.select(DESCRIPTION_SELECTOR)
    # Moodle may wrap #intro in .activity-description. Nested candidates are
    # one description region; independent regions have no unambiguous owner.
    roots = [node for node in intros if not any(parent in intros for parent in node.parents)]
    if len(roots) > 1:
        raise schema_error("ELC 作业说明出现多个候选区域，保留原缓存。")
    intro = roots[0] if roots else None
    recognized_page = bool(soup.select_one(ASSIGNMENT_PAGE_SELECTOR))
    description = readable_text(intro) if intro else ""
    if intro is not None:
        intro.decompose()
    evidence = _evidence(scope, moodle_type)
    fields, extra = {}, []
    for key, cell in _detail_rows(scope):
        label, value = clean(key.get_text(" ")), clean(cell.get_text(" "))
        field = DETAIL_FIELDS.get(label.casefold().rstrip(":：").strip())
        if not field:
            if label and key.find_parent(class_="submissionstatustable"):
                if len(extra) >= 20 or len(label) > 80 or len(value) > 500:
                    evidence["truncated"] = True
                if len(extra) < 20:
                    extra.append({"label": label[:80], "value": value[:500]})
            continue
        if field in fields:
            raise schema_error("ELC 作业详情的关键字段重复，无法确认实际内容。")
        if len(value) > 500:
            evidence["truncated"] = True
        fields[field] = value[:500]
    if not recognized_page and not fields:
        raise schema_error("ELC 未返回可识别的作业详情；未把错误页面当作已读取。")
    result = {"school_status": fields.get("school_status"), "description": description[:6000]}
    if len(description) > 6000:
        result["description_truncated"] = True
    if fields.get("completion_status"):
        result["completion_status"] = fields["completion_status"]
    if extra:
        evidence["other_fields"] = extra
    if evidence:
        result["evidence"] = evidence
    for field in ("opens_at", "closes_at", "due_at"):
        if field == "due_at" or fields.get(field):
            result[field] = parse_date(fields.get(field))
            if fields.get(field):
                result[field + "_raw"] = fields[field]
    if result["due_at"]:
        result["due_at_source"] = "due_date"
    elif fields.get("due_at"):
        result["due_at_status"] = "removed" if fields["due_at"].casefold() in NO_DUE_DATE else "unparsed"
    elif moodle_type == "quiz" and result.get("closes_at"):
        result.update(due_at=result["closes_at"], due_at_source="close_time")
    result.setdefault("due_at_status", "available" if result["due_at"] else "not_found_in_detail")
    return result


def parse_schedule(payload: dict) -> tuple[list[dict], bool]:
    events = payload_records(payload)
    result = []
    for event in events[:EVENT_LIMIT]:
        if any(isinstance(event.get(SCHEDULE_FIELDS[field]), bool) for field in ("id", "start_at", "end_at")):
            raise schema_error("MySTU 日程标识或时间字段类型发生变化。")
        title = optional_text(next((event.get(key) for key in SCHEDULE_FIELDS["title"] if event.get(key)), None),
                              "日程标题")
        if title:
            result.append({"id": item_id("mystu", "event", event.get(SCHEDULE_FIELDS["id"]), title),
                           "kind": "event", "title": title,
                           "start_at": stamp(event.get(SCHEDULE_FIELDS["start_at"])),
                           "end_at": stamp(event.get(SCHEDULE_FIELDS["end_at"])),
                           "location": optional_text(event.get(SCHEDULE_FIELDS["location"]), "日程地点")})
    return result, len(events) > EVENT_LIMIT
