"""Course budgets and independent activity/announcement failure boundaries."""
from __future__ import annotations

from ...collection import Collection
from ...network import CampusHTTP
from ...parsing import item_id
from ...runtime import AppError
from ...sync import CourseSync
from ...vault import Vault
from .adapter import YuketangAdapter
from .parser import Course
from .schema import ACTIVITY_LIMIT, ANNOUNCEMENT_LIMIT, MAX_FEED_PAGES

BUDGET_ERRORS = {"request_limit", "request_deadline"}


def _feed(adapter: YuketangAdapter, course: Course, semester: str | None, result: Collection,
          *, announcements: bool) -> dict:
    size = ANNOUNCEMENT_LIMIT if announcements else ACTIVITY_LIMIT
    part, stage = ("课程公告", "course_announcements") if announcements else ("课程活动", "course_activities")
    coverage = {"pages": 0, "count": 0, "complete": False}
    seen = set()
    total = pages = None
    for index in range(MAX_FEED_PAGES):
        try:
            page = adapter.page(course, semester, index, announcements=announcements)
        except AppError as exc:
            result.fail(part, exc, stage=stage, course_id=course.id)
            coverage["reason"] = exc.code
            if exc.code in BUDGET_ERRORS:
                result.coverage["stopped_reason"] = exc.code
            return coverage
        if seen.intersection(page.identities):
            coverage["reason"] = "repeated_id"
            return coverage
        seen.update(page.identities)
        result.items.extend(page.items)
        coverage["pages"] += 1
        coverage["count"] += len(page.items)
        if not page.reliable:
            coverage["reason"] = "uncertain_page"
            return coverage
        if ((total is not None and page.total not in (total, None))
                or (pages is not None and page.pages not in (pages, None))):
            coverage["reason"] = "changed_total"
            return coverage
        total = page.total if total is None else total
        pages = page.pages if pages is None else pages
        signals = {page.more} if page.more is not None else set()
        if total is not None:
            coverage["total"] = total
            signals.add(total > coverage["count"])
        if pages is not None:
            signals.add(pages > index + 1)
        if (len(signals) > 1 or (total is not None and total < coverage["count"])
                or (pages is not None and pages < index + 1)):
            coverage["reason"] = "conflicting_pagination"
            return coverage
        if len(page.items) < size and True in signals:
            coverage["reason"] = "truncated_page"
            return coverage
        if len(page.items) < size or False in signals:
            coverage["complete"] = True
            return coverage
    coverage["reason"] = "page_limit"
    return coverage


def _progress(adapter: YuketangAdapter, result: Collection, feeds: dict) -> None:
    # Optional observations come last, so they cannot starve course/notice reads.
    by_course = {}
    for item in result.items:
        if item["kind"] != "task":
            continue
        item["progress"] = {"state": "unknown"}
        leaf = item.get("leaf_id")
        if leaf and leaf.isascii() and leaf.isdigit():
            by_course.setdefault(item["course_id"], []).append(item)
    if "stopped_reason" in result.coverage:
        return
    for cid, tasks in by_course.items():
        leaves = {item["leaf_id"] for item in tasks}
        coverage = feeds[cid]["progress"] = {"requested": len(leaves), "known": 0, "complete": False}
        try:
            values = adapter.progress(cid, leaves)
        except AppError as exc:
            coverage["reason"] = exc.code
            result.fail("学习进度", exc, stage="course_progress", course_id=cid)
            if exc.code in BUDGET_ERRORS:
                result.coverage["stopped_reason"] = exc.code
                break
            continue
        coverage.update(known=len(values), complete=len(values) == len(leaves))
        for task in tasks:
            if task["leaf_id"] in values:
                task["progress"] = values[task["leaf_id"]]


def yuketang(vault: Vault, limit: int, *, http_factory=CampusHTTP,
             retain: frozenset[tuple[str, str]] = frozenset()) -> Collection:
    feeds = {}
    result = Collection(private=True, limited=True, coverage={
        "scope": "latest_available_term", "courses": limit, "feeds": feeds,
        "activities_per_course": ACTIVITY_LIMIT * MAX_FEED_PAGES,
        "announcements_per_course": ANNOUNCEMENT_LIMIT * MAX_FEED_PAGES,
    })
    with YuketangAdapter(vault, http_factory=http_factory) as adapter:
        # Inventory failure aborts before Store can replace any cached course scope.
        inventory = adapter.inventory(retain)
        authoritative = inventory.complete and not inventory.warning
        terms = {c.id: str(c.term) for c in inventory.courses} if inventory.expected_terms else {}
        result.sync = CourseSync(
            course_ids=frozenset(course.id for course in inventory.courses) if authoritative else None,
            semester=inventory.semester, course_terms=terms, unresolved=inventory.unresolved,
        )
        if inventory.expected_terms:
            result.coverage.update(scope="active_terms", expected_terms=list(inventory.expected_terms),
                                   selected_terms=sorted(set(terms.values())))
        if inventory.warning:
            result.coverage["term_warning"] = inventory.warning
        if inventory.unresolved:
            result.coverage["unresolved_term_courses"] = len(inventory.unresolved)
            result.coverage.setdefault("term_warning", "部分课堂学期无法识别，已单独保留其缓存。")
        result.coverage.update(semester=inventory.semester, inventory_complete=authoritative and not inventory.unresolved,
                               selected_courses=len(inventory.courses))
        for course in inventory.courses[:limit]:
            semester = terms.get(course.id, inventory.semester)
            result.items.append({
                "id": item_id("yuketang", "course", course.id), "kind": "course", "title": course.title,
                "url": course.url, "term": course.term, "semester": semester,
                "course_id": course.id, "teacher": course.teacher,
            })
            feed = feeds[course.id] = {}
            feed["activities"] = _feed(adapter, course, semester, result, announcements=False)
            if feed["activities"]["complete"] and authoritative:
                result.sync.complete_courses.add(course.id)
            if "stopped_reason" not in result.coverage:
                feed["announcements"] = _feed(adapter, course, semester, result, announcements=True)
            if "stopped_reason" in result.coverage:
                break
        _progress(adapter, result, feeds)
    result.coverage.update(complete_activity_courses=len(result.sync.complete_courses),
                           course_snapshot_complete=result.sync.complete)
    return result
