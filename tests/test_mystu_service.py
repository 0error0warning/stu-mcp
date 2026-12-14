from copy import deepcopy
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from stu_mcp.features.mystu.service import mystu
from stu_mcp.parsing import item_id
from stu_mcp.runtime import AppError

COURSE = {"id": "1", "name": "合成课程", "attendanceYear": 2026, "attendanceSemester": 1,
          "url": "https://my.stu.edu.cn/course/view.php?id=1", "teacher": "合成教师"}
ASSIGNMENT = "https://my.stu.edu.cn/courses/elc/mod/assign/view.php?id=11"


@pytest.fixture
def synthetic_school():
    state = {"courses": [deepcopy(COURSE)], "activities": {"1": [
        {"activityTitle": "合成作业", "activityCategory": "assignment", "activityUrl": ASSIGNMENT}]},
        "detail": {ASSIGNMENT: '<div id="intro">合成作业说明</div>'}, "schedule": {"items": []}, "requests": []}
    session = {"synthetic": "never-a-real-school-session"}

    class HTTP:
        def __init__(self, source, loaded):
            assert source == "mystu" and loaded is session

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def json(self, url):
            state["requests"].append(("json", url))
            parsed, query = urlparse(url), parse_qs(urlparse(url).query)
            assert parsed.scheme == "https" and parsed.hostname == "my.stu.edu.cn"
            if parsed.path.endswith("/user/validate"):
                return {"errcode": 0}
            if parsed.path.endswith("/course/query"):
                return {"items": state["courses"], **state.get("inventory_metadata", {})}
            if parsed.path.endswith("/courseactivity/query"):
                response = state["activities"][query["moodleCourseId"][0]]
                if isinstance(response, AppError):
                    raise response
                return {"courseActivities": response} if isinstance(response, list) else response
            assert parsed.path.endswith("/userschedule/query")
            response = state["schedule"]
            if isinstance(response, AppError):
                raise response
            return response

        def text(self, url):
            state["requests"].append(("text", url))
            response = state["detail"][url]
            if isinstance(response, AppError):
                raise response
            return response

    return state, SimpleNamespace(load=lambda source: session), HTTP


def task_items(result):
    return [item for item in result.items if item["kind"] == "task"]


def test_cross_term_course_id_reads_only_current_activities_and_preserves_resource_and_schedule(synthetic_school):
    state, vault, factory = synthetic_school
    state["courses"].insert(0, {**COURSE, "attendanceYear": 2025, "name": "合成旧课程",
                              "url": "https://my.stu.edu.cn/course/view.php?id=99"})
    state["activities"]["1"].append({"activityTitle": "合成参考资料", "activityCategory": "resource",
                                      "activityUrl": "https://my.stu.edu.cn/mod/resource/view.php?id=12"})
    result = mystu(vault, 10, http_factory=factory)
    assert result.status == "ok" and result.sync.complete
    assert result.coverage["semester"] == "2026-1" and result.coverage["selected_courses"] == 1
    assert {item["kind"] for item in result.items} == {"course", "task", "resource"}
    assert len(task_items(result)) == 1 and task_items(result)[0]["detail_status"] == "read"
    assert not any("moodleCourseId=99" in url for _, url in state["requests"])
    assert any("/userschedule/query" in url for _, url in state["requests"])


def test_tool_records_keep_ids_fields_and_read_without_deadline_distinction(synthetic_school):
    state, vault, factory = synthetic_school
    result = mystu(vault, 10, http_factory=factory)
    task = task_items(result)[0]
    assert result.private and result.status == "ok"
    assert task == {"id": item_id("mystu", "task", "1", ASSIGNMENT), "kind": "task",
                    "detail_status": "read", "due_at_status": "not_found_in_detail", "title": "合成作业",
                    "moodle_type": "assign",
                    "course": "合成课程", "course_id": "1", "semester": "2026-1", "year": 2026, "term": 1,
                    "url": ASSIGNMENT, "category": "assignment", "due_at": None, "school_status": None,
                    "status": "todo", "body": "合成作业说明"}
    assert result.sync.complete and result.sync.complete_courses == {"1"}
    assert len(state["requests"]) == 5


@pytest.mark.parametrize("detail,code", [
    ("<h1>合成错误页面</h1>", "schema_changed"),
    ('<input type="password">', "resource_login_required"),
    (AppError("login_expired", "合成登录失败", "mystu"), "resource_login_required"),
])
def test_unknown_or_login_detail_is_unavailable_without_poisoning_course_session(synthetic_school, detail, code):
    state, vault, factory = synthetic_school
    state["detail"][ASSIGNMENT] = detail
    result = mystu(vault, 10, http_factory=factory)
    task = task_items(result)[0]
    assert task["detail_status"] == "unavailable" and task["due_at_status"] == "detail_unavailable"
    assert task["detail_error"]["status"] == code
    assert result.status == "partial" and result.errors[0]["stage"] == "task_detail"
    assert result.errors[0]["item_id"] == task["id"]
    assert result.sync.complete


def test_one_unavailable_detail_does_not_suppress_next_task_or_api_due_date(synthetic_school):
    state, vault, factory = synthetic_school
    second = ASSIGNMENT.replace("11", "12")
    state["activities"]["1"] += [{"activityTitle": "第二合成作业", "activityCategory": "quiz", "activityUrl": second}]
    state["activities"]["1"][0]["additionalDueDate"] = 1780000000000
    state["detail"][ASSIGNMENT] = "<h1>合成错误页</h1>"
    state["detail"][second] = '<dl><dt>截止时间</dt><dd>2026年10月10日 23:59</dd></dl>'
    result = mystu(vault, 10, http_factory=factory)
    first, other = task_items(result)
    assert first["detail_status"] == "unavailable" and first["due_at_status"] == "available"
    assert other["detail_status"] == "read" and other["due_at"] == "2026-10-10T23:59:00+08:00"
    assert len(result.errors) == 1


@pytest.mark.parametrize("response", [{}, {"courseActivities": None},
                                      {"courseActivities": [{"unknown": "changed"}]}])
def test_broken_activity_schema_does_not_authorize_task_pruning(synthetic_school, response):
    state, vault, factory = synthetic_school
    state["activities"]["1"] = response
    result = mystu(vault, 10, http_factory=factory)
    assert result.status == "partial" and result.errors[0]["status"] == "schema_changed"
    assert result.sync.course_ids == frozenset({"1"}) and not result.sync.complete_courses
    assert not result.sync.obsolete({"id": "old-task", "kind": "task", "course_id": "1"}, set())


def test_elc_html_never_claims_complete_course_or_removes_unseen_tasks(synthetic_school):
    state, vault, factory = synthetic_school
    url = "https://my.stu.edu.cn/courses/elc/course/view.php?id=1"
    state["courses"][0]["url"] = url
    state["detail"][url] = '<main><div class="course-content"></div></main>'
    result = mystu(vault, 10, http_factory=factory)
    assert result.limited and not result.sync.complete
    assert not result.sync.obsolete({"id": "old-task", "kind": "task", "course_id": "1"}, set())


def test_schedule_schema_error_is_partial_and_does_not_block_activity_cleanup(synthetic_school):
    state, vault, factory = synthetic_school
    state["activities"]["1"] = []
    state["schedule"] = {"changed": []}
    result = mystu(vault, 10, http_factory=factory)
    assert result.status == "partial" and result.errors[0]["stage"] == "schedule"
    assert result.sync.complete and result.sync.obsolete({"id": "old-task", "kind": "task"}, set())


def test_course_limit_and_partial_pages_keep_unseen_courses_tasks(synthetic_school):
    state, vault, factory = synthetic_school
    state["courses"] += [{**COURSE, "id": "2", "url": COURSE["url"].replace("1", "2")}]
    state["activities"]["1"] = {"courseActivities": [], "hasMore": True}
    result = mystu(vault, 1, http_factory=factory)
    assert result.limited and result.sync.course_ids == frozenset({"1", "2"})
    assert not result.sync.complete_courses
    assert not result.sync.obsolete({"id": "unseen", "kind": "task", "course_id": "2"}, set())


def test_unsafe_course_and_activity_links_are_rejected_before_reading(synthetic_school):
    state, vault, factory = synthetic_school
    state["activities"]["1"][0]["activityUrl"] = "https://evil.example/synthetic"
    result = mystu(vault, 10, http_factory=factory)
    assert result.errors[0]["status"] == "unsafe_url" and not result.sync.complete_courses
    assert not any(method == "text" for method, _ in state["requests"])
    state["requests"].clear()
    state["courses"][0]["url"] = "https://evil.example/synthetic"
    result = mystu(vault, 10, http_factory=factory)
    assert result.errors[0]["status"] == "unsafe_url"
    assert not any("courseactivity" in url or method == "text" for method, url in state["requests"])


@pytest.mark.parametrize("field", ["attendanceYear", "attendanceSemester"])
def test_boolean_term_change_preserves_previous_cached_course_and_tasks(app, session, monkeypatch,
                                                                      synthetic_school, field):
    from stu_mcp import collectors

    state, vault, factory = synthetic_school
    # Use the normal App/store transaction with only the source HTTP factory replaced.
    app.vault.save("mystu", session)
    monkeypatch.setattr(collectors, "mystu", lambda _vault, limit: mystu(vault, limit, http_factory=factory))
    app.refresh("mystu")
    cached = {item["id"] for item in app.query("task", source="mystu")["items"]}
    assert cached
    state["courses"][0][field] = True
    with pytest.raises(AppError) as error:
        app.refresh("mystu")
    assert error.value.code == "schema_changed"
    assert {item["id"] for item in app.query("task", source="mystu")["items"]} == cached
    assert app.query("course", source="mystu")["items"][0]["semester"] == "2026-1"


def test_detail_loss_keeps_only_same_occurrence_last_known_date(app, session, monkeypatch, synthetic_school):
    from stu_mcp import collectors

    state, vault, factory = synthetic_school
    app.vault.save("mystu", session)
    monkeypatch.setattr(collectors, "mystu", lambda _v, limit: mystu(vault, limit, http_factory=factory))

    def refresh(html):
        state["detail"][ASSIGNMENT] = html
        app.refresh("mystu")
        return app.query("task", source="mystu")["items"][0]

    first = refresh("<dl><dt>截止时间</dt><dd>2026年12月21日 23:59</dd><dt>提交状态</dt><dd>未提交</dd></dl>")
    app.store.set_task_status(first["id"], "done")
    for _ in range(2):
        stale = refresh(AppError("request_timeout", "合成超时", "mystu"))
        assert stale["due_at_status"] == "last_known" and stale["due_at"] == first["due_at"]
        assert stale["due_at_checked_at"] == first["collected_at"] and stale["status"] == "done"
        assert stale["school_status"] is None and stale["last_known_school_status"] == "未提交"
    no_field = refresh('<div id="intro">说明</div>')
    assert no_field["due_at_status"] == "not_found_in_detail" and no_field["due_at"] is None
    assert refresh("<dl><dt>截止时间</dt><dd>无截止时间</dd></dl>")["due_at"] is None
    refresh("<dl><dt>截止时间</dt><dd>2027-01-23 20:30</dd></dl>")
    state["courses"][0]["attendanceYear"] = 2027
    assert refresh('<div id="intro">说明</div>')["due_at"] is None


def test_agent_can_inspect_one_task_and_refresh_it_without_changing_cache(app, session, monkeypatch, synthetic_school):
    from stu_mcp import collectors

    state, vault, factory = synthetic_school
    app.vault.save("mystu", session)
    monkeypatch.setattr(collectors, "mystu", lambda _v, limit: mystu(vault, limit, http_factory=factory))
    state["detail"][ASSIGNMENT] = '<div id="intro">' + "说明" * 200 + '</div><button>查看文件</button>'
    app.refresh("mystu")
    preview = app.query("task", source="mystu")["items"][0]
    tid = preview["id"]
    assert preview["next_call"] == {"tool": "get_task_detail", "arguments": {"item_id": tid}}
    assert len(preview["body"]) == 240 and preview["body_truncated"] and "evidence" not in preview
    app.store.set_task_status(tid, "done")
    state["requests"].clear()
    cached = app.task_detail(tid)
    assert cached["cached"] and cached["content_trust"] == "untrusted_source_data"
    assert cached["item"]["status"] == "done" and len(cached["item"]["body"]) == 400
    assert cached["item"]["evidence"] == {"actions": ["查看文件"]}
    assert not state["requests"]
    monkeypatch.setattr("stu_mcp.app.CampusHTTP", factory)
    monkeypatch.setattr(app.vault, "load", vault.load)
    state["detail"][ASSIGNMENT] = '<div id="intro">修改后的要求</div>'
    fresh = app.task_detail(tid, True)
    assert state["requests"] == [("text", ASSIGNMENT)]
    assert not fresh["cached"] and fresh["item"]["status"] == "done" and fresh["item"]["body"] == "修改后的要求"
    assert fresh["item"]["due_at_status"] == "not_found_in_detail"
    assert "evidence" not in fresh["item"] and app.task_detail(tid) == cached


def test_ambiguous_detail_disagrees_with_activity_and_last_known_time(app, session, monkeypatch, synthetic_school):
    from stu_mcp import collectors

    state, vault, factory = synthetic_school
    app.vault.save("mystu", session)
    monkeypatch.setattr(collectors, "mystu", lambda _v, limit: mystu(vault, limit, http_factory=factory))
    state["activities"]["1"][0]["additionalDueDate"] = 1800000000
    app.refresh("mystu")
    state["detail"][ASSIGNMENT] = "<dl><dt>截止时间</dt><dd>延期，等待通知</dd></dl>"
    app.refresh("mystu")
    item = app.query("task", source="mystu")["items"][0]
    assert item["due_at"] is None and item["due_at_status"] == "unparsed"
    assert item["due_at_raw"] == "延期，等待通知" and item["activity_due_at"]


@pytest.mark.parametrize("path", ["/mod/resource/view.php?id=11", "/profile/view.php?id=11",
                                  "/mod/quiz/view.php?id=11&action=start", "/mod/assign/view.php?id=11&id=12"])
def test_non_task_or_action_urls_are_never_fetched(synthetic_school, path):
    from stu_mcp.features.mystu.adapter import MystuAdapter

    state, vault, factory = synthetic_school
    with MystuAdapter(vault, http_factory=factory) as adapter, pytest.raises(AppError) as error:
        adapter.assignment("https://my.stu.edu.cn" + path, "assignment")
    assert error.value.code == "unsupported_activity" and not state["requests"]


def test_previous_detail_and_receipt_survive_bad_legacy_date_and_later_errors(app):
    from stu_mcp.sync import CourseSync

    scope = CourseSync(frozenset({"1"}), "2026-1")
    base = {"kind": "task", "id": "sample", "course_id": "1", "semester": "2026-1", "url": ASSIGNMENT}
    good = base | {"detail_status": "read", "due_at": "旧版日期", "body": "上次正文",
                   "evidence": {"actions": ["保存"]}, "school_status": "未提交"}
    app.store.save_batch("mystu", [good], private=True, sync=scope)
    then = app.store.get("sample")["collected_at"]
    for reason in ("limit_reached", "unavailable"):
        app.store.save_batch("mystu", [base | {"detail_status": reason, "body": "摘要" * 200}],
                             private=True, sync=scope)
        task = app.query("task", source="mystu")["items"][0]
        assert task["next_call"]["arguments"] == {"item_id": "sample", "refresh": True}
        assert "last_known_detail" not in task and not task.get("due_at")
        assert task["last_known_school_status"] == "未提交"
        old = app.task_detail("sample")["item"]["last_known_detail"]
        assert old == {"body": "上次正文", "evidence": good["evidence"], "collected_at": then}
    app.store.save_batch("mystu", [base | {"detail_status": "read", "body": "更新"}], private=True, sync=scope)
    assert "last_known_detail" not in app.task_detail("sample")["item"]
