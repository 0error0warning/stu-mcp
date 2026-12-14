from __future__ import annotations

import copy
import io
import math
import re
import threading
from contextlib import nullcontext
from urllib.parse import urljoin

from . import __version__, collectors
from .agent_guidance import query_guidance
from .capability_catalog import build_capability_catalog
from .charging import ChargingService
from .clients import detected_clients
from .connectivity import CAPABILITY as NETWORK_CAPABILITY
from .credentials import backend_name
from .features.jw.semesters import semester_matches
from .features.mystu.adapter import MystuAdapter
from .features.notices.parser import validate_attachment_page
from .features.notices.presentation import (
    BODY_PAGE_CHARS,
    detail_call,
    notice_page,
    notice_preview,
    source_link_result,
    validate_body_page,
)
from .features.notices.schema import is_oa_webvpn_url
from .features.repair import CAPABILITY as REPAIR_CAPABILITY
from .features.takeout import TakeoutService
from .features.yuketang import parser as yuketang_parser
from .features.yuketang.adapter import YuketangAdapter
from .huyou import (
    DEFAULT_CIRCLE,
    HuyouClient,
    empty_discussion,
    feed_id,
    merge_post,
    numeric_id,
    post_preview,
    search_plan,
    searchable_text,
)
from .network import CampusHTTP
from .network_audit import CAPABILITY as NETWORK_AUDIT_CAPABILITY
from .parsing import text_body
from .runtime import AppError, Runtime, key_lock
from .services import service_results
from .sources import SOURCES
from .store import Store, now
from .sync import CourseSync
from .vault import Vault
from .webvpn import WebVPNConfig, protected_access
from .yuketang_readiness import valid_id as valid_yuketang_id


class App:
    def __init__(self, runtime: Runtime | None = None, vault: Vault | None = None):
        self.runtime = runtime or Runtime.default()
        self.vault = vault or Vault(self.runtime)
        self.store = Store(self.runtime, self.vault)
        self._refresh_lock = threading.Lock()
        self.takeout = TakeoutService(self.vault)

    def status(self) -> dict:
        features = []
        for name, source in SOURCES.items():
            auth = self.vault.status(source.session) if source.session else {"status": "not_required"}
            features.append({"source": name, "label": source.label, "features": list(source.features),
                             "auth": auth, "login_required": name in {"jw", "mystu", "yuketang", "smartcard", "med_jw"},
                             "login_available": bool(source.session),
                             "refresh_requires_query": name in {"huyou", "charging", "smartcard", "med_jw"},
                             "access": "anonymous_first" if name == "oa" else "community_public" if name == "huyou"
                             else "third_party_public" if name == "charging"
                             else "public" if name == "public" else "personal"})
        result = {"ok": True, "version": __version__, "sources": features, "freshness": self.store.freshness(),
                "clients": detected_clients(), "profile": self.runtime.profile(), "transport": self.runtime.preferences(),
                "webvpn_auto_login": WebVPNConfig(self.vault).status(),
                "repair": {**REPAIR_CAPABILITY, "auth": self.vault.status("repair")},
                "network_diagnostics": dict(NETWORK_CAPABILITY),
                "network_audit": copy.deepcopy(NETWORK_AUDIT_CAPABILITY),
                "takeout": self.takeout.status(),
                "privacy": {"model_api_key_required": False, "background_ai": False,
                            "private_wechat": False, "storage": "os_keyring_and_encrypted_sessions"
                            if backend_name() == "os_keyring" else "external_key_and_encrypted_sessions",
                            "credential_backend": backend_name(), "credential_backend_verified": False}}
        result["capability_catalog"] = build_capability_catalog(
            features, repair_status=result["repair"]["auth"], takeout_status=result["takeout"],
            freshness=result["freshness"])
        return result

    def refresh(self, source: str, limit: int = 20, semester: str = "") -> dict:
        if source == "med_jw":
            raise AppError("query_required", "医学院课表请使用 get_medical_timetable 或 stu-mcp timetable --source med_jw。", source)
        if source == "huyou":
            raise AppError("query_required", "狐友需要关键词；请使用 search_huyou_posts 或 stu-mcp huyou search。", source)
        if source == "charging":
            raise AppError("query_required", "充电查询请使用 get_charging_overview/get_charging_device 或 stu-mcp charging。", source)
        if source == "smartcard":
            raise AppError("query_required", "一卡通请使用 get_campus_card/get_campus_card_transactions 或 stu-mcp card。", source)
        if source not in SOURCES:
            raise AppError("invalid_source", "请选择 public、oa、jw、mystu 或 yuketang。")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise AppError("invalid_limit", "每次刷新数量为 1–100 的整数。", source)
        if semester and not re.fullmatch(r"20\d{2}-20\d{2}-[123]", semester):
            raise AppError("invalid_semester", "学期格式为 2026-2027-1，支持 1/2/3 学期；留空时考试使用学校选定学期。")
        if not self._refresh_lock.acquire(blocking=False):
            raise AppError("refresh_running", "已有刷新正在进行，请稍后重试。", source)
        try:
            service = SOURCES[source].session
            def session_version():
                return self.vault.fingerprint(service) if service else None
            initial_session = session_version()
            if source in {"jw", "mystu", "yuketang"}:
                auth = self.vault.status(SOURCES[source].session)
                if auth["status"] != "session_saved":
                    command = "stu-mcp login yuketang" if source == "yuketang" else "stu-mcp login school"
                    raise AppError(auth["status"], f"请本人在设置页登录，或在 MCP 宿主终端运行 {command}；公开功能可直接使用。", source)
            if source == "public":
                result = collectors.public(limit)
            elif source == "oa":
                result = collectors.oa(self.vault, limit)
            elif source == "jw":
                result = collectors.jw(self.vault, limit, semester)
            elif source == "mystu":
                result = collectors.mystu(self.vault, limit)
            else:
                prior = self.store.list(sources=("yuketang",), kind="task", _all_items=True)
                today = yuketang_parser.campus_today().isoformat()
                retain = frozenset((task["course_id"], task["semester"]) for task in prior["items"]
                                   if task.get("course_id") and task.get("semester")
                                   and task.get("status") == "todo" and (task.get("due_at") or "")[:10] >= today)
                result = collectors.yuketang(self.vault, limit, retain=retain)
                if prior["scan_capped"] or prior["unavailable"]:
                    result.sync = CourseSync()
                    result.coverage.update(course_snapshot_complete=False, cache_scope_incomplete=True,
                                           inventory_complete=False, complete_activity_courses=0)
            unique = {item["id"]: item for item in result.items}
            with key_lock(self.runtime.home, service) if service else nullcontext():
                expected = result.session_version if result.session_version is not None else initial_session
                if result.private and expected != session_version():
                    raise AppError("session_changed", "登录状态在刷新期间改变；已丢弃此次个人结果，请重新刷新。", source)
                saved = self.store.save_batch(source, list(unique.values()), private=result.private, sync=result.sync)
            self.store.record_status(source, result.status, saved)
            return {"ok": True, "status": result.status, "source": source, "saved": saved,
                    "limited": result.limited, "coverage": result.coverage, "errors": result.errors,
                    "freshness": self.store.freshness()}
        except AppError as exc:
            self.store.record_status(source, exc.code)
            raise
        except Exception:
            self.store.record_status(source, "source_error")
            raise AppError("source_error", "来源数据未能处理；未把解析失败当作空结果，也未输出认证信息。", source) from None
        finally:
            self._refresh_lock.release()

    def query(self, kind: str, query: str = "", limit: int = 20, offset: int = 0,
              source: str = "all") -> dict:
        if kind not in {"notice", "grade", "exam", "course", "task", "resource", "event", "service", "post"}:
            raise AppError("invalid_kind", "不支持此记录类型。")
        if len(query) > 200:
            raise AppError("invalid_query", "查询文字最长 200 字。")
        sources = tuple(SOURCES) if source == "all" else (source,)
        if not set(sources).issubset(SOURCES):
            raise AppError("invalid_source", "数据来源不受支持。")
        service_directory = kind == "service" and "public" in sources
        result = self.store.list(sources=sources, kind=kind, limit=limit,
                                 query="" if service_directory else query, offset=offset,
                                 _all_items=service_directory)
        if service_directory:
            result.update(service_results(result["items"], query, limit, offset))
        dependencies = {"notice": {"yuketang"}, "grade": {"jw"}, "exam": {"jw"}, "course": {"mystu", "yuketang"},
                        "task": {"mystu", "yuketang"}, "resource": {"mystu", "yuketang"}, "event": {"mystu"}}
        needed = dependencies.get(kind, set()).intersection(sources)
        result["auth"] = [{"source": name, **self.vault.status(SOURCES[name].session)} for name in sorted(needed)]
        if not result["total_count"] and len(needed) == 1 and (kind != "notice" or source != "all"):
            auth = result["auth"][0]
            if auth["status"] != "session_saved":
                raise AppError(auth["status"], "此来源还需要本地登录和刷新；其他功能可独立使用。", auth["source"])
        if not result["total_count"]:
            result["message"] = "缓存中没有匹配记录；请按需刷新对应来源，不能据此判断学校没有该事项。"
        if result["unverified_count"]:
            result["scope_message"] = ("旧教务缓存的列可能错位，未列为成绩/考试；请刷新 jw 后再查询或统计。"
                                       if kind in {"grade", "exam"} else
                                       "旧缓存有记录无法确认属于最新课程范围，未列为当前待办/资料；请完整刷新对应来源。")
        if kind == "post":
            result["items"] = [post_preview(i) for i in result["items"]]
            result["official"] = False
        elif kind == "notice":
            result["items"] = [notice_preview(item) for item in result["items"]]
        elif kind == "task":
            for item in result["items"]:
                evidence = item.pop("evidence", None)
                previous = item.pop("last_known_detail", None)
                body = item.get("body") or ""
                if len(body) > 240:
                    item.update(body=body[:240], body_truncated=True)
                homework = (item["source"] == "yuketang" and type(item.get("activity_type")) is int
                            and item["activity_type"] == 19 and valid_yuketang_id(item.get("course_id"))
                            and valid_yuketang_id(item.get("leaf_id")))
                missing = (item["source"] == "mystu" and item.get("url")
                           and item.get("detail_status") in {"limit_reached", "unavailable"}
                           and item.get("detail_error", {}).get("status") != "unsupported_activity")
                if homework or missing:
                    item["next_call"] = {"tool": "get_task_detail", "arguments": {"item_id": item["id"], "refresh": True}}
                elif evidence or previous or len(body) > 240:
                    item["next_call"] = {"tool": "get_task_detail", "arguments": {"item_id": item["id"]}}
        result["content_trust"] = "untrusted_source_data"
        return query_guidance(result, kind, sources)

    def task_detail(self, item_id: str, refresh: bool = False, question_offset: int = 0) -> dict:
        item = self.store.get(item_id, current_task=True)
        if (type(question_offset) is not int or not 0 <= question_offset < 200
                or question_offset and (not refresh or item["source"] != "yuketang")):
            raise AppError("invalid_offset", "仅在联网读取雨课堂作业时可指定题目偏移，范围为 0–199。")
        if refresh:
            source = item["source"]
            if source not in {"mystu", "yuketang"}:
                raise AppError("unsupported_refresh", "此任务没有可单独读取的学校页面。", source)
            with key_lock(self.runtime.home, source):
                revision = self.vault.login_revision(source)
                item = self.store.get(item_id, current_task=True)
            if source == "mystu":
                if not item.get("url"):
                    raise AppError("unsupported_activity", "此活动没有可读取的详情页。", source)
                with MystuAdapter(self.vault, http_factory=CampusHTTP) as adapter:
                    detail = adapter.assignment(item["url"], item.get("moodle_type"))
                detail["body"] = detail.pop("description")
            else:
                with YuketangAdapter(self.vault, http_factory=CampusHTTP) as adapter:
                    detail = {"exercise": adapter.homework(item, question_offset)}
            with key_lock(self.runtime.home, source):
                if self.vault.login_revision(source) != revision:
                    raise AppError("session_changed", "登录状态已变化，未返回活动详情。", source)
            # Do not mix a new observation with cached dates, progress or receipts.
            item = {key: item[key] for key in ("id", "source", "kind", "title", "course", "course_id",
                    "semester", "url", "moodle_type", "activity_type", "leaf_id", "status", "status_source") if key in item}
            item.update(detail_status="read", collected_at=now(), **detail)
        result = {"ok": True, "cached": not refresh, "item": item, "content_trust": "untrusted_source_data"}
        offset = item.get("exercise", {}).get("next_question_offset")
        if offset is not None:
            result["next_call"] = {"tool": "get_task_detail", "arguments": {
                "item_id": item_id, "refresh": True, "question_offset": offset}}
        return result

    def charging_overview(self, location: str = "", limit: int = 4, offset: int = 0, refresh: bool = True) -> dict:
        return ChargingService(self.store).overview(location, limit, offset, refresh)

    def charging_device(self, device_code: str, refresh: bool = True) -> dict:
        return ChargingService(self.store).detail(device_code, refresh)

    def huyou_search(self, query: str, keywords: list[str] | None = None, circle_id: str = DEFAULT_CIRCLE,
                     limit: int = 10, pages: int = 2, with_discussion: bool = False,
                     local: bool = False, offset: int = 0) -> dict:
        plan = search_plan(query, keywords)
        numeric_id(circle_id, "圈子")
        if type(limit) is not int or not 1 <= limit <= 20 or type(pages) is not int or not 1 <= pages <= 3:
            raise AppError("invalid_limit", "狐友每次返回 1–20 帖，每词读取 1–3 页。", "huyou")
        if type(offset) is not int or not 0 <= offset <= 10000 or offset and not local:
            raise AppError("invalid_offset", "偏移量 0–10000，仅用于本地狐友缓存查询。", "huyou")
        if local:
            result = self.store.list(sources=("huyou",), kind="post", _all_items=True)
            items = [i for i in result["items"] if i.get("circle_id") == circle_id and
                     any(t.casefold() in searchable_text(i).casefold() for t in plan["keywords"])]
            return {**result, "source": "huyou",
                    "items": [post_preview(i, with_discussion) for i in items[offset:offset + limit]], "plan": plan,
                    "circle_id": circle_id, "total_count": len(items), "has_more": len(items) > offset + limit,
                    "next_offset": offset + limit if len(items) > offset + limit else None,
                    "offset": offset, "official": False, "content_trust": "untrusted_source_data"}
        if not self._refresh_lock.acquire(blocking=False):
            raise AppError("refresh_running", "已有读取正在进行，请稍后重试。", "huyou")
        try:
            with HuyouClient() as http:
                result = http.search(plan, circle_id, limit=limit, pages=pages)
                if with_discussion:
                    for index, preview in enumerate(result["items"]):
                        if http.stopped:
                            break
                        try:
                            detailed = merge_post(preview, http.detail(preview["feed_id"]))
                            # Search context stays small; a single-post read can request larger limits.
                            detailed["discussion"] = http.discussion(preview["feed_id"], comment_limit=5,
                                                                     reply_limit=5, reported_total=detailed["comment_count"])
                            result["items"][index] = detailed
                            result["errors"].extend(detailed["discussion"]["errors"])
                            result["limited"] |= detailed["discussion"]["truncated"]
                        except AppError as exc:
                            result["errors"].append(exc.result())
                            preview["detail_error"] = exc.result()
                result["status"] = "partial" if result["errors"] or result["limited"] else "ok"
                result.update(request_count=http.requests, retry_count=http.retries)
            result["items"] = self.store.save_community(result["items"])
            self.store.record_status("huyou", result["status"], len(result["items"]))
            result["items"] = [post_preview(i, with_discussion) for i in result["items"]]
            result["coverage"]["discussion_requested"] = with_discussion
            result["freshness"] = self.store.freshness()
            if not result["items"]:
                result["message"] = "本次关键词在所读范围内无匹配，不能据此判断圈子没有相关讨论。"
            return result
        except AppError as exc:
            self.store.record_status("huyou", exc.code)
            raise
        finally:
            self._refresh_lock.release()

    def huyou_post(self, target: str, refresh: bool = True, with_discussion: bool = True,
                   comment_limit: int = 20, reply_limit: int = 10) -> dict:
        fid = feed_id(target)
        if (type(comment_limit) is not int or not 1 <= comment_limit <= 40
                or type(reply_limit) is not int or not 0 <= reply_limit <= 20):
            raise AppError("invalid_limit", "每帖主评论上限 1–40，楼中楼回复总上限 0–20。", "huyou")
        if not refresh:
            from .parsing import item_id
            item = self.store.get(item_id("huyou", "post", fid))
            return {"ok": True, "item": item, "cached": True, "source": "huyou", "official": False,
                    "content_trust": "untrusted_source_data"}
        if not self._refresh_lock.acquire(blocking=False):
            raise AppError("refresh_running", "已有读取正在进行，请稍后重试。", "huyou")
        try:
            with HuyouClient() as http:
                item = http.detail(fid)
                discussion = empty_discussion(comment_limit, reply_limit)
                if with_discussion:
                    discussion = item["discussion"] = http.discussion(fid, comment_limit=comment_limit,
                                                                      reply_limit=reply_limit,
                                                                      reported_total=item["comment_count"])
                errors = discussion["errors"]
                limited = discussion["truncated"] or item["content_truncated"]
                status = "partial" if errors or limited else "ok"
                requests = http.requests
            item = self.store.save_community([item])[0]
            self.store.record_status("huyou", status, 1)
            return {"ok": True, "status": status, "item": item, "cached": False, "source": "huyou",
                    "errors": errors, "limited": limited,
                    "request_count": requests, "content_trust": "untrusted_source_data", "official": False}
        except AppError as exc:
            self.store.record_status("huyou", exc.code)
            raise
        finally:
            self._refresh_lock.release()

    def huyou_circles(self, query: str = "汕大", page: int = 1) -> dict:
        with HuyouClient() as http:
            return http.circles(query, page)

    def notice(self, item_id: str, refresh: bool = False, offset: int = 0,
               max_chars: int = BODY_PAGE_CHARS) -> dict:
        validate_body_page(offset, max_chars)
        record = self.store.get(item_id)
        if record["kind"] != "notice":
            raise AppError("invalid_notice", "请选择通知记录。")
        if refresh:
            if record["source"] not in {"public", "oa"}:
                result = AppError("unsupported_article", "此来源的通知随课程刷新，请使用对应来源的刷新工具。", record["source"]).result()
                call = detail_call(record, refresh=True)
                if call:
                    result.update(next_action=call["tool"], next_call=call)
                return result
            parsed = collectors.article(record, self.vault)
            record.update(parsed.item)
            private = record["source"] == "oa" and is_oa_webvpn_url(record["url"])
            with key_lock(self.runtime.home, "webvpn") if private else nullcontext():
                if private and parsed.session_version != self.vault.fingerprint("webvpn"):
                    raise AppError("session_changed", "WebVPN 登录状态已改变，请重新读取通知。", "oa")
                self.store.save_batch(record["source"], [record], private=private)
                record = self.store.get(item_id)
        return notice_page(record, cached=not refresh, offset=offset, max_chars=max_chars)

    def attachment(self, item_id: str, index: int = 0) -> dict:
        if type(index) is not int or index < 0:
            raise AppError("invalid_attachment_index", "附件序号须为从 0 开始的整数。")
        record = self.store.get(item_id)
        if record["kind"] != "notice":
            raise AppError("invalid_notice", "请选择通知记录。")
        if "attachments" not in record:
            result = AppError("attachment_not_cached", "尚未读取此通知的附件列表。", record["source"]).result()
            result.update(content_ready=False, content_trust="untrusted_source_data")
            call = detail_call(record, refresh=True)
            if call:
                result.update(next_action=call["tool"], next_call=call)
            return result
        attachments = record.get("attachments", [])
        if not attachments:
            return {"ok": False, "status": "no_attachments", "content_ready": False, "next_action": "none",
                    "message": "此通知的详情已读取，页面没有可识别的附件。", "item_id": item_id}
        if index >= len(attachments):
            raise AppError("invalid_attachment_index", f"此通知有 {len(attachments)} 个附件，请使用 0–{len(attachments) - 1} 的序号。")
        source = record["source"]
        if source not in {"public", "oa"}:
            raise AppError("unsupported_source", "此来源暂不支持附件文字提取。")
        url = urljoin(record["url"], attachments[index]["url"])
        accessed = None
        if source == "oa" and is_oa_webvpn_url(url):
            accessed = protected_access(self.vault, url, lambda response: response)
            response = accessed.value
        else:
            with CampusHTTP(source) as http:
                response = http.request(url)
        content_type = response.headers.get("content-type", "").lower()
        data = response.content

        def unreadable(error: AppError) -> dict:
            if accessed and accessed.session_version != self.vault.fingerprint("webvpn"):
                raise AppError("session_changed", "WebVPN 登录状态已改变，请重新读取附件。", "oa")
            return source_link_result(record, error, attachment=attachments[index])

        if "html" in content_type or data.lstrip().lower().startswith((b"<!doctype html", b"<html")):
            try:
                validate_attachment_page(response.text, url, source)
            except AppError as exc:
                if exc.code not in {"interaction_required", "attachment_unreadable"}:
                    raise
                return unreadable(exc)
        if data.startswith(b"%PDF"):
            try:
                # Loading the PDF engine is unnecessary for MCP startup and non-PDF queries.
                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(data))
                if len(reader.pages) > 100:
                    raise AppError("attachment_too_long", "此 PDF 超过 100 页，请打开通知正文查看附件。", source)
                text = "\n".join((p.extract_text() or "") for p in reader.pages)
                if not text.strip():
                    raise AppError("attachment_unreadable", "此 PDF 没有可提取文字，请打开通知正文自行查看附件。", source)
            except AppError as exc:
                return unreadable(exc)
            except Exception:
                return unreadable(AppError("attachment_unreadable", "PDF 无法提取文字，请打开通知正文自行查看附件。", source))
        elif "html" in content_type:
            text = text_body(response.text, limit=60001)
        elif content_type.startswith("text/"):
            text = response.text
        else:
            return unreadable(AppError("unsupported_attachment", "此附件格式暂不支持提取文字，请打开通知正文自行查看附件。", source))
        if not text.strip():
            return unreadable(AppError("attachment_unreadable", "附件没有可提取文字，请打开通知正文自行查看附件。", source))
        if accessed and accessed.session_version != self.vault.fingerprint("webvpn"):
            raise AppError("session_changed", "WebVPN 登录状态已改变，请重新读取附件。", "oa")
        return {"ok": True, "status": "ok", "content_ready": True, "name": attachments[index]["name"], "text": text[:60000],
                "url": url, "content_trust": "untrusted_source_data", "truncated": len(text) > 60000}

    def academic_timetable(self, semester: str = "") -> dict:
        from .features.jw.service import academic_timetable

        return academic_timetable(self.vault, semester)

    def campus_card(self) -> dict:
        from .features.smartcard.service import card_overview

        return card_overview(self.vault)

    def medical_timetable(self, semester: str = "") -> dict:
        from .features.med_jw.service import academic_timetable

        return academic_timetable(self.vault, semester)

    def campus_card_transactions(self, start_date: str, end_date: str, transaction_type: str = "") -> dict:
        from .features.smartcard.service import card_transactions

        return card_transactions(self.vault, start_date, end_date, transaction_type)

    def academic_summary(self, semester: str = "") -> dict:
        # One internal scan; the MCP response contains aggregates, not an unbounded grade list.
        page = self.store.list(sources=("jw",), kind="grade", _all_items=True)
        items = page["items"]
        if not items and page["unverified_count"]:
            raise AppError("cache_needs_refresh", "旧教务缓存字段可能错位，请刷新 jw 后再计算成绩统计。", "jw")
        if not items:
            self.query("grade", source="jw")  # Report missing login / inaccessible encryption honestly.
        if semester:
            items = [i for i in items if semester_matches(i.get("semester"), semester)]
        def credit_of(item):
            try:
                credit = float(item["credits"])
                return credit if math.isfinite(credit) and credit > 0 else 0
            except (ValueError, TypeError, KeyError):
                return 0

        missing_credits = sum(not credit_of(item) for item in items)

        def weighted(field: str):
            eligible = []
            for item in items:
                try:
                    score, credit = float(item[field]), credit_of(item)
                    if credit and math.isfinite(score):
                        eligible.append((score, credit))
                except (ValueError, TypeError, KeyError):
                    pass
            credits = sum(c for _, c in eligible)
            return {"value": round(sum(s * c for s, c in eligible) / credits, 4) if credits else None,
                    "included_count": len(eligible), "included_credits": credits}
        return {"ok": True, "cached": True, "semester": semester or "all", "course_count": len(items),
                "status": "partial" if page["scan_capped"] or page["unverified_count"] or missing_credits else "ok",
                "source": "jw", "missing_credit_count": missing_credits,
                "warnings": [f"{missing_credits} 条成绩缺少有效正学分，未纳入加权统计。"] if missing_credits else [],
                "weighted_score": weighted("score"), "weighted_gpa": weighted("gpa"),
                "method": "按缓存中每条成绩的学分加权；非数值成绩排除，重修/补考逐条计入。不是学校官方绩点认定。",
                "freshness": self.store.freshness(), "scan_capped": page["scan_capped"],
                "unverified_count": page["unverified_count"]}

    def logout(self, service: str) -> dict:
        if service in {"repair", "smartcard"}:
            with key_lock(self.runtime.home, service):
                return self.vault.logout(service)
        source = "oa" if service == "webvpn" else service
        if source not in SOURCES or not SOURCES[source].session:
            raise AppError("unknown_service", "此来源没有需要移除的登录态。")
        with key_lock(self.runtime.home, SOURCES[source].session):
            try:
                if source == "oa":
                    WebVPNConfig(self.vault).remove_locked()
            finally:
                result = self.vault.logout(SOURCES[source].session)
                self.store.forget(source)
        return result
