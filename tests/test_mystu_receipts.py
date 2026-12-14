"""Synthetic Moodle evidence. Never use live courses or user files."""

import pytest

from stu_mcp.features.mystu.parser import decode_activities, parse_assignment, parse_elc
from stu_mcp.runtime import AppError


def row(key, value):
    return f"<table><tr><th>{key}</th><td>{value}</td></tr></table>"


INTRO = '<div id="intro">已提交的同学请忽略，等待评分，不能再修改<button>发送评分请求</button></div>'
UPLOAD = '<div id="userfiles"><div class="files"><a href="/file.php/1/a.txt">a</a></div></div>'
LOCK = "等待评分，不能再修改"


def test_visible_controls_do_not_overwrite_a_school_field():
    control = ('<input type="hidden" name="action" value="finalize">'
               '<input type="hidden" name="sesskey" value="private">'
               '<input type="submit" name="formarking" value="发送评分请求">')
    detail = parse_assignment(INTRO + UPLOAD + LOCK + row("提交状态", "已提交") + control, "assignment")
    assert detail["school_status"] == "已提交"
    assert detail["evidence"] == {"files": ["a"], "finalize_control": True,
                                  "actions": ["发送评分请求"], "messages": [LOCK]}
    assert "private" not in str(detail)


@pytest.mark.parametrize("note", [LOCK, f"<p>提交后才会出现“{LOCK}”</p>", "<button>编辑文件</button>", ""])
def test_upload_and_prose_are_evidence_only(note):
    sample = INTRO + "<nav>" + row("提交状态", "已提交") + "</nav>" + UPLOAD + note
    detail = parse_assignment(sample, "assignment")
    assert detail["school_status"] is None and detail["evidence"]["files"] == ["a"]
    assert detail["evidence"].get("actions", []) == (["编辑文件"] if "button" in note else [])


def test_group_files_are_not_personal_receipts_or_member_lists():
    group = ('<table class="groupmanagementtable"><tr><td>团队成员<span>不公开姓名</span></td></tr>'
             '<tr><td>提交的作业<div class="files"><a href="/a/mod_assignment/b">报告</a></div></td></tr></table>')
    detail = parse_assignment(group + LOCK, "assignment")
    assert detail["school_status"] is None and detail["evidence"] == {"group_files": ["报告"]}


@pytest.mark.parametrize("raw", ["已提交请评分", "没有尝试", "Submitted for grading", "草稿已撤销", "No attempt"])
def test_submission_completion_and_dates_are_independent(raw):
    html = (row("作业状态", raw) + row("完成状态", "已完成") + row("截止时间", "2026年12月20日 23:59")
            + row("关闭时间", "2026-12-22 23:59"))
    detail = parse_assignment(html, "assign")
    assert detail["school_status"] == raw and detail["completion_status"] == "已完成"
    assert detail["due_at"].startswith("2026-12-20") and detail["closes_at"].startswith("2026-12-22")
    with pytest.raises(AppError):
        parse_assignment(html + row("提交状态", "未提交"), "assign")


def test_renamed_status_field_is_available_without_guessing_its_meaning():
    detail = parse_assignment('<div class="submissionstatustable">' + row("递交状态", "已收取") + '</div>', "assign")
    assert detail["school_status"] is None
    assert detail["evidence"]["other_fields"] == [{"label": "递交状态", "value": "已收取"}]


def test_quiz_preserves_attempts_separately_from_closing_time():
    def attempt(state, text):
        return f'<tr><td>{state}<span class="statedetails">{text}</span></td></tr>'
    html = ('<table class="quizattemptsummary">' + attempt("已结束", "未提交")
            + attempt("Finished", "Submitted on Monday") + "</table>")
    detail = parse_assignment(html + row("结束时间", "2026年12月27日 20:00"), "quiz")
    assert detail["school_status"] is None and detail["due_at_source"] == "close_time"
    assert detail["due_at"] == "2026-12-27T20:00:00+08:00"
    assert detail["evidence"]["attempts"] == ["已结束 未提交", "Finished Submitted on Monday"]
    assert "evidence" not in parse_assignment(html, "assign")


@pytest.mark.parametrize("value", ["2026年12月15日（原截止日期为2026年12月10日 16:00）",
                                   "2026-12-15 16:00 已延期", "2026年2月30日", "2026-12-15 25:70"])
def test_ambiguous_deadline_keeps_text_and_never_splices_a_timestamp(value):
    detail = parse_assignment(row("截止时间", value) + row("关闭时间", "2026-12-22 23:59"), "quiz")
    assert detail["due_at"] is None and detail["due_at_raw"] == value
    assert detail["due_at_status"] == "unparsed"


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


def test_ambiguous_group_tables_are_not_merged_or_reported_as_individual_files():
    group = ('<table class="groupmanagementtable"><tr><td><button>队员姓名</button>'
             '<div class="files"><a href="/file">组文件</a></div></td></tr></table>')
    result = parse_assignment(group * 2 + UPLOAD, "assignment")
    assert result["evidence"] == {"files": ["a"], "group_files_ambiguous": True}


def test_evidence_limits_are_visible_to_the_agent():
    files = '<div id="userfiles"><div class="files">' + '<a href="/file">样例</a>' * 21 + '</div></div>'
    evidence = parse_assignment(files, "assignment")["evidence"]
    assert evidence == {"files": ["样例"] * 20, "truncated": True}
    evidence = parse_assignment(INTRO + '<button>' + '长' * 200 + '</button>', "assign")["evidence"]
    assert evidence == {"actions": ["长" * 150], "truncated": True}
