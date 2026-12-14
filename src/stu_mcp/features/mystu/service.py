"""MySTU collection policy, independent of school API fields and HTML selectors."""
from __future__ import annotations

from ...collection import Collection
from ...network import CampusHTTP
from ...parsing import item_id
from ...runtime import AppError
from ...sync import CourseSync
from ...vault import Vault
from .adapter import MystuAdapter
from .schema import ACTIVITY_LIMIT, DETAIL_LIMIT


def mystu(vault: Vault, limit: int, *, http_factory=CampusHTTP) -> Collection:
    result = Collection(private=True, coverage={"scope": "latest_term", "max_courses": limit,
                                                "activities_per_course": ACTIVITY_LIMIT,
                                                "detail_limit": DETAIL_LIMIT})
    detail_count = 0
    with MystuAdapter(vault, http_factory=http_factory) as adapter:
        inventory = adapter.inventory()
        semester, selected = inventory.semester, inventory.courses
        result.sync = CourseSync(
            course_ids=frozenset(course.id for course in selected) if inventory.complete else None,
            semester=semester)
        result.coverage.update(semester=semester, inventory_complete=inventory.complete,
                               selected_courses=len(selected))
        result.limited = len(selected) > limit or not inventory.complete
        for course in selected[:limit]:
            cid, name = course.id, course.title
            try:
                adapter.check_url(course.url)
                provenance = {"course_id": cid, "semester": semester, "year": course.year, "term": course.term}
                result.items.append({"id": item_id("mystu", "course", cid), "kind": "course", "title": name,
                                     "url": course.url or None, **provenance, "teacher": course.teacher})
                activities = adapter.activities(course)
                if activities is None:
                    result.limited = True
                    continue
                result.limited |= not activities.complete
                for activity in activities.items:
                    link, kind = activity.url, activity.kind
                    aid = item_id("mystu", kind, cid, activity.inline_id or link or activity.title)
                    detail = {"detail_status": "not_read"} if kind == "task" else {}
                    if activity.moodle_type:
                        detail["moodle_type"] = activity.moodle_type
                    adapter.check_url(link)
                    if kind == "task" and link and detail_count < DETAIL_LIMIT:
                        detail_count += 1
                        try:
                            detail.update(adapter.assignment(link, activity.moodle_type), detail_status="read")
                        except AppError as exc:
                            detail.update(detail_status="unavailable", detail_error=exc.result())
                            result.fail("作业详情", exc, stage="task_detail", course_id=cid, item_id=aid)
                    elif kind == "task" and link:
                        result.limited = True
                        detail.update(detail_status="limit_reached")
                    if not detail.get("due_at") and not detail.get("due_at_status") and activity.due_at:
                        detail.update(due_at=activity.due_at, due_at_source="activity")
                    if kind == "task":
                        if activity.due_at and activity.due_at != detail.get("due_at"):
                            detail["activity_due_at"] = activity.due_at
                        if detail.get("due_at"):
                            detail["due_at_status"] = "available"
                        elif "due_at_status" not in detail:
                            status = detail["detail_status"]
                            detail["due_at_status"] = "not_found_in_detail" if status == "read" else "detail_" + status
                    body = detail.pop("description", None) or activity.description
                    result.items.append({"id": aid, "kind": kind, "title": activity.title, "course": name,
                                         **provenance, "url": link or None, "category": activity.category,
                                         "status": "todo", "body": body, "due_at": None, "school_status": None,
                                         **detail})
                if inventory.complete and activities.complete:
                    result.sync.complete_courses.add(cid)
            except AppError as exc:
                result.fail("课程活动", exc, stage="course_activities", course_id=cid)
        try:
            events, limited = adapter.schedule()
            result.limited |= limited
            result.items.extend(events)
        except AppError as exc:
            result.fail("个人日程", exc, stage="schedule")
    result.coverage.update(complete_activity_courses=len(result.sync.complete_courses),
                           course_snapshot_complete=result.sync.complete)
    return result
