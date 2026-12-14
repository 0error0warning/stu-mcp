"""Offline feeds, progress and encrypted cache regression tests."""
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from stu_mcp import collectors
from stu_mcp.features.yuketang import parser
from stu_mcp.features.yuketang.schema import MAX_FEED_PAGES
from stu_mcp.runtime import AppError


@pytest.fixture
def feed(app, session, monkeypatch):
    app.vault.save("yuketang", session)
    state = {"count": 51, "mode": "normal", "calls": []}
    monkeypatch.setattr(parser, "campus_today", lambda: date(2026, 12, 14))

    class HTTP:
        def __init__(self, source, _session):
            assert source == "yuketang"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def json(self, url):
            state["calls"].append(url)
            parts = urlparse(url)
            assert parts.scheme == "https" and parts.hostname == "changjiang.yuketang.cn"
            q = parse_qs(parts.query)
            if state.get("stop_at") == len(state["calls"]):
                raise AppError(state["mode"], "合成全局限制", "yuketang")
            if "/courses/list" in url:
                return {"data": {"list": [{"classroom_id": 1, "name": "本期", "term": "202601"}]}}
            if "/logs/learn/1?" in url:
                page = int(q["page"][0])
                assert q["offset"] == ["50"]
                if page and state["mode"] == "failed":
                    raise AppError("request_timeout", "合成超时", "yuketang")
                start = 0 if state["mode"] == "repeat" else page * 50
                rows = [{"id": i, "type": 19, "title": f"作业{i}", "content": {"leaf_id": i}}
                        for i in range(start + 1, min(state["count"], start + 50) + 1)]
                if state["mode"] == "short":
                    rows = rows[:3]
                total = state["count"] + int(page > 0 and state["mode"] == "drift")
                return {"data": {"activities": rows, "total": total}}
            if "/announcements/?" in url:
                start = int(q["offset"][0])
                assert start in (0, 20) and q["limit"] == ["20"]
                notices = [{"id": i, "title": "同名公告", "content": {"text": f"正文{i}", "token": "HIDDEN"}}
                           for i in range(start + 1, min(21, start + 20) + 1)]
                return {"data": {"data": notices, "count": 21}}
            if "/classrooms/1?" in url:
                if state["mode"] == "no_sign":
                    return {"data": {}}
                return {"data": {"course_sign": "HIDDEN+&cid=7"}}
            assert parts.path == "/mooc-api/v1/lms/learn/course/schedule"
            assert q == {"cid": ["1"], "sign": ["HIDDEN+&cid=7"], "is_h5": ["true"], "classroom_id": ["1"]}
            if state["mode"] == "progress_failed":
                raise AppError("request_timeout", "合成超时", "yuketang")
            return {"data": {"leaf_schedules": {
                "1": 1, "2": {"done": 2, "total": 3}, "3": {"done": True, "total": 1},
                "4": {"done": 4, "total": 3}, "5": {"done": 0, "total": 0}, "6": True,
                "51": {"done": 2, "total": 2}, "100": 1,
            }}}

    monkeypatch.setattr(collectors, "CampusHTTP", HTTP)
    return state


def test_continuation_per_endpoint_and_leaf_coverage(app, feed):
    result = app.refresh("yuketang")
    course = result["coverage"]["feeds"]["1"]
    assert course["activities"] == {"pages": 2, "count": 51, "complete": True, "total": 51}
    assert course["announcements"] == {"pages": 2, "count": 21, "complete": True, "total": 21}
    assert course["progress"] == {"requested": 51, "known": 3, "complete": False}
    assert len(feed["calls"]) == 7 and result["coverage"]["course_snapshot_complete"]
    tasks = {row["leaf_id"]: row for row in app.query("task", source="yuketang", limit=100)["items"]}
    assert tasks["1"]["progress"] == {"state": "complete", "done": 1, "total": 1}
    assert tasks["2"]["progress"] == {"state": "incomplete", "done": 2, "total": 3}
    assert all(tasks[k]["progress"] == {"state": "unknown"} for k in ("3", "4", "5", "6", "7"))
    assert tasks["51"]["status"] == "todo" and tasks["51"]["progress"]["done"] == 2
    notices = app.query("notice", source="yuketang")
    assert notices["total_count"] == 21
    assert "HIDDEN" not in repr((result, tasks, notices))


@pytest.mark.parametrize("mode,reason", [("repeat", "repeated_id"), ("short", "truncated_page"),
                                         ("failed", "request_timeout"), ("drift", "changed_total")])
def test_incomplete_page_keeps_unseen_task_and_override(app, feed, mode, reason):
    app.refresh("yuketang")
    task = next(t for t in app.query("task", source="yuketang", limit=100)["items"] if t["leaf_id"] == "51")
    app.store.set_task_status(task["id"], "done")
    feed["mode"] = mode
    result = app.refresh("yuketang")
    assert result["coverage"]["feeds"]["1"]["activities"]["reason"] == reason
    assert not result["coverage"]["course_snapshot_complete"]
    assert app.query("task", source="yuketang", query="作业51")["items"][0]["status"] == "done"
    assert app.query("notice", source="yuketang")["total_count"] == 21


@pytest.mark.parametrize("mode", ["no_sign", "progress_failed"])
def test_unavailable_progress_does_not_throw_away_tasks(app, feed, mode):
    feed["mode"] = mode
    result = app.refresh("yuketang")
    assert result["errors"][0]["stage"] == "course_progress"
    assert result["coverage"]["course_snapshot_complete"]
    assert app.query("task", source="yuketang")["total_count"] == 51


def test_five_page_budget_never_claims_full_coverage(app, feed):
    feed["count"] = MAX_FEED_PAGES * 50 + 1
    result = app.refresh("yuketang")
    coverage = result["coverage"]["feeds"]["1"]["activities"]
    assert coverage["pages"] == MAX_FEED_PAGES and coverage["reason"] == "page_limit"
    assert not coverage["complete"]


@pytest.mark.parametrize("month,expected", [(1, ("202601",)), (2, ("202601", "202602")),
                                             (3, ("202602",)), (7, ("202602", "202603", "202701")),
                                             (8, ("202602", "202603", "202701")), (9, ("202701",))])
def test_school_year_rollover(month, expected):
    assert parser.term_window(date(2027, month, 1)) == expected


@pytest.mark.parametrize("reason", ["request_limit", "request_deadline"])
@pytest.mark.parametrize("stop_at", [2, 3, 4, 6])
def test_global_budget_stops_following_reads_without_losing_completed_pages(app, feed, reason, stop_at):
    feed.update(mode=reason, stop_at=stop_at)
    result = app.refresh("yuketang")
    assert result["coverage"]["stopped_reason"] == reason
    assert len(feed["calls"]) == stop_at and len(result["errors"]) == 1
    assert app.store.list(sources=("yuketang",), kind="task")["total_count"] == min((stop_at - 2) * 50, 51)
    assert result["coverage"]["course_snapshot_complete"] is (stop_at >= 4)
