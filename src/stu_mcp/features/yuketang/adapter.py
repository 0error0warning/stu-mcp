"""Fixed Rain Classroom reads; decoding stays outside transport and orchestration."""
from __future__ import annotations

import json
from urllib.parse import urlencode

from ...network import CampusHTTP
from ...runtime import AppError
from ...vault import Vault
from ...yuketang_readiness import inspect_exercise, read_homework
from .parser import (
    Course,
    FeedPage,
    Inventory,
    classroom_sign,
    parse_feed_page,
    parse_inventory,
    parse_progress,
)
from .schema import (
    ACTIVITIES_PAGE,
    ANNOUNCEMENT_LIMIT,
    ANNOUNCEMENTS_PAGE,
    CLASSROOM_URL,
    COURSES_URL,
    SCHEDULE_URL,
)


class YuketangAdapter:
    def __init__(self, vault: Vault, *, http_factory=CampusHTTP):
        self._manager = http_factory("yuketang", vault.load("yuketang"))
        self._http = None

    def __enter__(self):
        self._http = self._manager.__enter__()
        return self

    def __exit__(self, *args):
        return self._manager.__exit__(*args)

    def homework(self, item: dict) -> dict:
        report = inspect_exercise(read_homework(self._http, item)).report
        if len(json.dumps(report, ensure_ascii=False)) > 60000:
            raise AppError("response_too_large", "作业题面过长，请在雨课堂原页面核对。", "yuketang")
        return report

    def inventory(self, retain: frozenset[tuple[str, str]] = frozenset()) -> Inventory:
        return parse_inventory(self._http.json(COURSES_URL), retain=retain)

    def page(self, course: Course, semester: str | None, page: int, *, announcements: bool) -> FeedPage:
        url = (ANNOUNCEMENTS_PAGE.format(course_id=course.id, offset=page * ANNOUNCEMENT_LIMIT)
               if announcements else ACTIVITIES_PAGE.format(course_id=course.id, page=page))
        return parse_feed_page(self._http.json(url), course, semester, announcements=announcements)

    def progress(self, course_id: str, leaves: set[str]) -> dict[str, dict]:
        sign = classroom_sign(self._http.json(CLASSROOM_URL.format(course_id=course_id)))
        query = urlencode({"cid": course_id, "sign": sign, "classroom_id": course_id, "is_h5": "true"})
        return parse_progress(self._http.json(SCHEDULE_URL + "?" + query), leaves)
