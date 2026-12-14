"""Synthetic Moodle evidence. Never use live courses or user files."""

import pytest

from stu_mcp.features.mystu.parser import decode_activities, parse_assignment, parse_elc
from stu_mcp.runtime import AppError


def row(key, value):
    return f"<table><tr><th>{key}</th><td>{value}</td></tr></table>"


INTRO = '<div id="intro">已提交的同学请忽略，等待评分，不能再修改<button>发送评分请求</button></div>'
UPLOAD = '<div id="userfiles"><div class="files"><a href="/file.php/1/a.txt">a</a></div></div>'
LOCK = "等待评分，不能再修改"


@pytest.mark.parametrize("control", [
    '<input type="hidden" name="action" value="finalize">',
    '<input type="submit" name="formarking" value="发送评分请求">',
    '<button>Send for marking</button>', '<input type="submit" value="编辑文件">',
])
def test_finalize_outweighs_status_and_file(control):
    detail = parse_assignment(INTRO + UPLOAD + LOCK + row("提交状态", "已提交") + control, "assignment")
    assert detail["school_status"] == "草稿（未提交）"
    assert detail["submission_status_raw"] == "已提交"


def test_introduction_and_navigation_are_not_receipts():
    sample = '<div class="activity-description">' + row("提交状态", "已提交") + UPLOAD + LOCK + '</div>'
    assert parse_assignment(sample + "<nav>" + row("提交状态", "已提交") + "</nav>")["school_status"] is None
    assert parse_assignment(INTRO + UPLOAD)["school_status"] == "文件已上传，待核实"
    assert parse_assignment(INTRO + UPLOAD + LOCK)["school_status"] == "已提交"
    assert parse_assignment(INTRO + '<div id="userfiles">还没有提交文件</div>')["school_status"] == "还没有提交文件"


def test_group_upload_requires_unique_membership():
    account = '<nav><div class="logininfo"><a href="/user/view.php?id=1">甲</a></div></nav>'
    group = ('<table class="groupmanagementtable"><tr><td>团队成员<span>甲</span></td></tr>'
             '<tr><td>提交的作业<div class="files"><a href="/a/mod_assignment/b">甲</a></div></td></tr></table>')
    for html in (group, account + group * 2, account + group.replace("<span>甲", "<span>乙")):
        assert parse_assignment(html + LOCK, "assignment")["school_status"] is None
    assert parse_assignment(account + group + LOCK, "assignment")["school_status"] == "已提交"


@pytest.mark.parametrize("raw,normalized", [("已提交请评分", "已提交"), ("没有尝试", "未提交"),
                                            ("Submitted for grading", "已提交"), ("No attempt", "未提交")])
def test_submission_completion_and_dates_are_independent(raw, normalized):
    html = (row("作业状态", raw) + row("完成状态", "已完成") + row("截止时间", "2026年12月20日 23:59")
            + row("关闭时间", "2026-12-22 23:59"))
    detail = parse_assignment(html, "assign")
    assert detail["school_status"] == normalized and detail["completion_status"] == "已完成"
    assert detail["due_at"].startswith("2026-12-20") and detail["closes_at"].startswith("2026-12-22")
    with pytest.raises(AppError):
        parse_assignment(html + row("提交状态", "未提交"), "assign")


def test_quiz_same_attempt_and_closed_time():
    def attempt(state, text):
        return f'<tr><td>{state}<span class="statedetails">{text}</span></td></tr>'
    start = '<table class="quizattemptsummary">'
    html = start + attempt("已结束", "未提交") + attempt("进行中", "已提交") + "</table>"
    assert parse_assignment(html, "quiz")["school_status"] is None
    done = start + attempt("Finished", "Submitted on Monday") + "</table>"
    detail = parse_assignment(done + row("结束时间", "2026年12月27日 20:00"), "quiz")
    assert detail["school_status"] == "已提交" and detail["due_at_source"] == "close_time"
    assert detail["due_at"] == "2026-12-27T20:00:00+08:00"
    assert parse_assignment(done, "assign")["school_status"] is None


def test_elc_stable_labels_do_not_alias_quoted_resource_and_quiz_keeps_type():
    base = "https://my.stu.edu.cn/courses/elc/course/view.php?id=4"
    page = ('<div class="course-content"><li class="activity modtype_label" id="module-2">'
            '<a href="/courses/elc/mod/quiz/view.php?id=7">说明</a></li>'
            '<li class="activity modtype_quiz"><a href="/courses/elc/mod/quiz/view.php?id=7">测验</a></li></div>')
    label, quiz = decode_activities(parse_elc(page, base), complete=False).items
    assert label.inline_id == "module-2" and label.kind == "resource" and label.url == base
    assert not label.due_at and quiz.kind == "task" and quiz.moodle_type == "quiz"


def test_unparseable_date_is_not_available():
    result = parse_assignment(row("截止时间", "待定"))
    assert result["due_at"] is None and result["due_at_status"] == "unparsed"
