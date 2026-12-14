"""Bounded source reads and URL policy. This adapter never stores credentials."""
from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlparse

from ...network import CampusHTTP, checked_url
from ...parsing import CST
from ...runtime import AppError
from ...vault import Vault
from .parser import (
    Activities,
    Course,
    Inventory,
    decode_activities,
    parse_activities,
    parse_assignment,
    parse_elc,
    parse_inventory,
    parse_schedule,
)
from .schema import (
    ACTIVITIES_URL,
    ACTIVITY_QUERY_DEFAULTS,
    COURSES_URL,
    ELC_COURSE_PATH,
    SCHEDULE_URL,
    TASK_CATEGORIES,
    VALIDATE_URL,
)


class MystuAdapter:
    def __init__(self, vault: Vault, *, http_factory=CampusHTTP):
        self._manager = http_factory("mystu", vault.load("mystu"))
        self._http = None

    def __enter__(self):
        self._http = self._manager.__enter__()
        return self

    def __exit__(self, *args):
        return self._manager.__exit__(*args)

    def inventory(self) -> Inventory:
        self._http.json(VALIDATE_URL)
        return parse_inventory(self._http.json(COURSES_URL))

    def check_url(self, url: str):
        if url:
            checked_url("mystu", url)

    def activities(self, course: Course) -> Activities | None:
        if ELC_COURSE_PATH in course.url:
            # Recognizing an ELC page does not prove all sections were loaded.
            return decode_activities(parse_elc(self._http.text(course.url), course.url), complete=False)
        moodle_id = parse_qs(urlparse(course.url).query).get("id", [""])[0]
        if not moodle_id:
            return None
        query = {"moodleCourseId": moodle_id, **ACTIVITY_QUERY_DEFAULTS}
        return parse_activities(self._http.json(ACTIVITIES_URL + "?" + urlencode(query)))

    def assignment(self, url: str, moodle_type: str | None = None) -> dict:
        self.check_url(url)
        page = urlparse(url)
        module = page.path.partition("/mod/")[2].partition("/")[0]
        query = parse_qs(page.query, keep_blank_values=True)
        ids = query.get("id", [])
        if (page.hostname != "my.stu.edu.cn" or module not in TASK_CATEGORIES or page.params
                or not page.path.endswith(f"/mod/{module}/view.php")
                or set(query) != {"id"} or len(ids) != 1 or not ids[0].isascii() or not ids[0].isdigit()):
            raise AppError("unsupported_activity", "只读取 MySTU 作业和测验的查看页面。", "mystu")
        try:
            return parse_assignment(self._http.text(url), moodle_type)
        except AppError as exc:
            if exc.code not in {"login_expired", "needs_login", "needs_elc_login"}:
                raise
            raise AppError("resource_login_required",
                           "此活动返回登录页，请核对该活动原页面，MySTU 整体会话仍待确认。",
                           "mystu", http_status=exc.http_status) from None

    def schedule(self) -> tuple[list[dict], bool]:
        start, end = datetime.now(CST) - timedelta(days=7), datetime.now(CST) + timedelta(days=31)
        query = {"startTime": int(start.timestamp() * 1000),
                 "endTime": int(end.timestamp() * 1000), "category": "all"}
        return parse_schedule(self._http.json(SCHEDULE_URL + "?" + urlencode(query)))
