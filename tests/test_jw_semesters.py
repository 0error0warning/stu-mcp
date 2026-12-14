"""Known semester aliases must not broaden a requested grade scope."""
import pytest

from stu_mcp.features.jw.semesters import semester_matches


@pytest.mark.parametrize("label,code", [("2026年秋季学期", "2026-2027-1"),
                                       ("2026年春季学期", "2025-2026-2"),
                                       (" 2026 年 秋季学期 ", "2026-2027-1"),
                                       ("2025-2026-3", "2025-2026-3")])
def test_known_labels_match_in_both_directions(label, code):
    assert semester_matches(label, code)
    assert semester_matches(code, label)


@pytest.mark.parametrize("label,code", [("2026年秋季学期", "2025-2026-1"),
                                       ("2026年春季学期", "2026-2027-2"),
                                       ("2026年春季学期", "2025-2026-3"),
                                       ("2026年夏季学期", "2025-2026-3"),
                                       ("2026年秋季学期（实践周）", "2026-2027-1"),
                                       ("2026年春季学期", "2024-2026-2"),
                                       ("待定", "2026-2027-1"), (None, "2026-2027-1"),
                                       (True, "2026-2027-1")])
def test_other_years_seasons_and_unknown_labels_do_not_match(label, code):
    assert not semester_matches(label, code)
