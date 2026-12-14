"""One pagination contract for both course sources. Conflicts never authorize deletion."""
import re

MORE_FIELDS = ("has_more", "hasMore", "has_next", "hasNext", "has_next_page", "next", "nextPage")
TOTAL_FIELDS = ("total", "total_count", "totalCount", "count")
PAGE_COUNT_FIELDS = ("total_pages", "totalPages", "page_count", "pageCount")


def page_metadata(*documents: dict) -> tuple[int | None, int | None, bool | None]:
    """A contradictory outer/inner count cannot be used to prove completeness."""
    layers = list(documents)
    for parent in documents:
        nested = parent.get("pagination")
        if nested is not None:
            if not isinstance(nested, dict) or nested.get("pagination") is not None:
                raise ValueError("invalid pagination")
            layers.append(nested)

    def value(keys, boolean=False):
        values = set()
        for layer in layers:
            for key in keys:
                raw = layer.get(key)
                if raw is None:
                    continue
                if boolean and isinstance(raw, bool):
                    values.add(raw)
                elif not boolean and isinstance(raw, (str, int)) and re.fullmatch(r"[0-9]{1,12}", str(raw)):
                    values.add(int(raw))
                else:
                    raise ValueError("invalid page field")
        if len(values) > 1:
            raise ValueError("conflicting page fields")
        return next(iter(values), None)

    return value(TOTAL_FIELDS), value(PAGE_COUNT_FIELDS), value(MORE_FIELDS, True)


def complete_list(payload: dict, size: int, capacity: int | None = None) -> bool:
    if capacity is not None and size >= capacity:
        return False
    try:
        total, pages, more = page_metadata(payload)
    except ValueError:
        return False
    return total in (None, size) and pages in (None, 1) and more is not True
