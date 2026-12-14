"""Explicit course inventory and activity coverage; never infer deletion from an empty batch."""
from __future__ import annotations

from dataclasses import dataclass, field

COURSE_KINDS = frozenset({"course", "task", "resource"})


@dataclass
class CourseSync:
    # None means the inventory is incomplete/unknown; an empty set means confirmed empty.
    course_ids: frozenset[str] | None = None
    semester: str | None = None
    complete_courses: set[str] = field(default_factory=set)
    course_terms: dict[str, str] = field(default_factory=dict)
    # Known classroom IDs with no usable term stay cached, outside the verified scope.
    unresolved: frozenset[str] = frozenset()

    @property
    def complete(self) -> bool:
        return self.course_ids is not None and not self.unresolved and self.course_ids.issubset(self.complete_courses)

    def scope(self) -> dict:
        return {"course_ids": sorted(self.course_ids or ()), "semester": self.semester,
                **({"course_terms": self.course_terms} if self.course_terms else {})}

    def obsolete(self, item: dict, incoming_ids: set[str]) -> bool:
        if item["kind"] not in COURSE_KINDS or self.course_ids is None:
            return False
        cid = item.get("course_id")
        if cid in self.unresolved:
            return False
        expected = self.course_terms.get(cid, self.semester)
        # A reused ID in a new term must retire the old local override too.
        if (cid and cid not in self.course_ids) or (expected and item.get("semester") and item["semester"] != expected):
            return True
        if item["id"] in incoming_ids:
            return False
        return self.complete or (item["kind"] in {"task", "resource"} and cid in self.complete_courses)


def in_scope(item: dict, scope: dict) -> bool:
    if item["kind"] not in COURSE_KINDS:
        return True
    # Legacy records lack course provenance: retain them, but don't present them as current.
    cid = item.get("course_id")
    if not cid or cid not in scope["course_ids"]:
        return False
    expected = scope.get("course_terms", {}).get(cid, scope["semester"])
    return not expected or item.get("semester") == expected
