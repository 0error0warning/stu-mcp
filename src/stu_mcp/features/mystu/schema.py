"""Observed MySTU API and ELC page contracts; changes belong at this boundary."""

from ...sources import MYSTU_API

VALIDATE_URL = MYSTU_API + "/user/validate?ver=1.1"
COURSES_URL = MYSTU_API + "/course/query"
ACTIVITIES_URL = MYSTU_API + "/courseactivity/query"
SCHEDULE_URL = MYSTU_API + "/userschedule/query"

ITEMS_FIELD = "items"
ARRAY_FIELDS_FIELD = "fields"
COURSE_FIELDS = {
    "id": "id", "url": "url", "title": ("name", "groupName"),
    "year": "attendanceYear", "term": "attendanceSemester", "teacher": "teacher",
}
ACTIVITY_LIST_FIELD = "courseActivities"
ACTIVITY_FIELDS = {
    "title": "activityTitle", "url": "activityUrl", "category": "activityCategory",
    "due_at": "additionalDueDate", "description": "description",
}
SCHEDULE_FIELDS = {
    "id": "id", "title": ("title", "name"), "start_at": "startTime", "end_at": "endTime",
    "location": "location",
}
TASK_CATEGORIES = frozenset({"assignment", "assign", "quiz"})
ACTIVITY_LIMIT = 50
DETAIL_LIMIT = 20
EVENT_LIMIT = 50
ACTIVITY_QUERY_DEFAULTS = {"category": "undefined", "lang": "zh-CN"}

ELC_COURSE_PATH = "/courses/elc/"
COURSE_CONTENT_SELECTOR = ".course-content"
ACTIVITY_SELECTOR = ".course-content li.activity, .course-content .activity[class*='modtype_']"
ACTIVITY_LINK_SELECTOR = ".activityinstance a[href], a[href]"
ACTIVITY_TITLE_SELECTOR = ".instancename"
DESCRIPTION_SELECTOR = "#intro, .activity-description"
ASSIGNMENT_PAGE_SELECTOR = (
    "#page-mod-assign-view, #page-mod-quiz-view, .path-mod-assign, .path-mod-quiz, "
    "#intro, .activity-description, .submissionstatustable, .quizinfo, table.quizattemptsummary, "
    "#page-mod-assignment-view, .path-mod-assignment, #userfiles, table.groupmanagementtable"
)
DETAIL_LABELS = {
    "due_at": ("due date", "截止", "截止时间", "截止日期", "到期", "到期时间", "到期日期"),
    "closes_at": ("close", "closes", "关闭", "关闭时间", "关闭日期", "结束时间"),
    "opens_at": ("open", "opens", "opened", "开放时间", "开始时间", "允许提交的开始时间"),
    "school_status": ("submission status", "提交状态", "作业状态"),
    "completion_status": ("completion status", "完成状态"),
}
DETAIL_FIELDS = {label: field for field, labels in DETAIL_LABELS.items() for label in labels}
NO_DUE_DATE = {"无", "无截止时间", "未设置截止时间", "已取消", "no due date", "none"}
