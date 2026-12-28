"""Public application service. No provider/network calls are performed here."""
import re, uuid, threading, json, hashlib
from functools import wraps
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .errors import ApprovalRequiredError, NotFoundError, ValidationError
from .models import MemoryCandidate, MemoryRecord, ContextPackage, utc_now
from .store import EncryptedStore, _contains_secret_like
import math

_WORD = re.compile(r"[\w'-]{2,}", re.UNICODE)
_UNSET = object()

def _id(prefix): return f"{prefix}_{uuid.uuid4().hex}"

def _synchronized(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapped

def _text(value, field, limit=20000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit: raise ValidationError(f"Invalid {field}")
    if _contains_secret_like(value):
        raise ValidationError("Content appears to contain a credential; it was not stored")
    return value.strip()
def _tokens(s): return {w.casefold() for w in _WORD.findall(s)}

_SYNONYM_GROUPS = (
    {"coding", "code", "kode", "ngoding", "pemrograman", "program", "script", "skrip"},
    {"preferensi", "preference", "suka", "favorit", "biasanya", "lebih"},
    {"ringkas", "singkat", "padat", "concise", "short", "brief"},
    {"keputusan", "decision", "sepakat", "memutuskan", "putuskan"},
    {"aturan", "constraint", "batasan", "larangan", "wajib"},
    {"proyek", "project", "rencana", "roadmap", "tugas", "task"},
    {"bahasa", "language", "indonesia", "inggris", "english"},
    {"database", "basisdata", "sqlite", "penyimpanan", "storage"},
    {"server", "port", "host", "termux", "android", "hp"},
)
_SYNONYM_MAP = {}
for _grp in _SYNONYM_GROUPS:
    _canon = min(_grp)
    for _w in _grp:
        _SYNONYM_MAP[_w] = _canon


def _expand_tokens(words):
    expanded = []
    for raw in words:
        w = raw.casefold()
        expanded.append(w)
        if w in _SYNONYM_MAP:
            expanded.append(_SYNONYM_MAP[w])
        stem = w
        for suffix in ("nya", "kan", "lah", "ing", "ed", "s"):
            if len(stem) > len(suffix) + 3 and stem.endswith(suffix):
                stem = stem[:-len(suffix)]
                break
        for prefix in ("meng", "meny", "mem", "men", "me", "ber", "ter", "di", "pe"):
            if len(stem) > len(prefix) + 3 and stem.startswith(prefix):
                stem = stem[len(prefix):]
                break
        if stem != w:
            expanded.append(stem)
            if stem in _SYNONYM_MAP:
                expanded.append(_SYNONYM_MAP[stem])
    return expanded


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_CONTINUITY_USER_RULES = (
    (re.compile(r"\b(i decided|we decided|our decision is|we have decided|saya memutuskan|kita memutuskan|kami sepakat|kita sepakat|keputusan kita adalah)\b", re.I), "DECISION", "DECIDED"),
    (re.compile(r"\b(i assume|assuming|my assumption|saya berasumsi|asumsi saya|anggap bahwa|saya menganggap)\b", re.I), "ASSUMPTION", "OPEN"),
    (re.compile(r"\b(i am|i use|i work|i prefer|i usually|saya menggunakan|saya bekerja|saya lebih suka|saya biasanya|saya memakai)\b", re.I), "FACT", "CONFIRMED"),
)
_CONTINUITY_ASSISTANT_RULES = (
    (re.compile(r"\b(i suggest|my suggestion|we could|i recommend|saran saya|sebaiknya|kita bisa|saya menyarankan)\b", re.I), "SUGGESTION", "PROPOSED"),
)


def _extract_questions(text):
    found = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        sentence = sentence.strip()
        if sentence.endswith("?") and 8 <= len(sentence) <= 1000:
            if sentence.casefold() not in {x.casefold() for x in found}:
                found.append(sentence)
        if len(found) >= 4:
            break
    return found


def _extract_continuity_ledger(role, text):
    if role not in {"user", "assistant"}:
        return []

    rules = _CONTINUITY_USER_RULES if role == "user" else _CONTINUITY_ASSISTANT_RULES

    results = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        sentence = sentence.strip()
        if not sentence or sentence.endswith("?"):
            continue
        for pattern, kind, status in rules:
            if pattern.search(sentence):
                results.append({
                    "kind": kind,
                    "text": sentence[:1000],
                    "status": status,
                })
                break
        if len(results) >= 4:
            break
    return results


def _validate_import_text(value, field, limit, *, optional=False):
    if optional and value is None:
        return
    normalized = _text(value, field, limit)
    if normalized != value:
        raise ValidationError(f"Imported {field} is not normalized")


def _validate_import_text_list(payload, field, limit, max_items):
    values = payload.get(field)
    if not isinstance(values, list) or len(values) > max_items:
        raise ValidationError(f"Imported {field} list is invalid")
    for value in values:
        _validate_import_text(value, field, limit)


def _validate_import_keys(payload, expected, kind):
    if not isinstance(payload, dict) or set(payload) != set(expected):
        raise ValidationError(f"Imported {kind} payload has an invalid structure")


def _validate_import_records(records):
    projects = {}
    threads = {}
    messages = {}

    for record in records:
        kind = record["kind"]
        payload = record["payload"]
        record_id = record["record_id"]
        project_id = record["project_id"]
        thread_id = record["thread_id"]

        if kind == "project":
            _validate_import_keys(
                payload,
                {
                    "name", "purpose", "status", "constraints",
                    "decisions", "milestones", "pending_tasks",
                },
                kind,
            )
            if project_id != record_id or thread_id is not None:
                raise ValidationError("Imported project references are invalid")

            _validate_import_text(payload["name"], "project name", 200)
            _validate_import_text(payload["purpose"], "project purpose", 2000)
            _validate_import_text(payload["status"], "project status", 100)
            _validate_import_text_list(payload, "constraints", 1000, 100)
            _validate_import_text_list(payload, "decisions", 2000, 100)
            _validate_import_text_list(payload, "milestones", 1000, 100)
            _validate_import_text_list(payload, "pending_tasks", 1000, 100)
            projects[record_id] = record

        elif kind == "thread":
            _validate_import_keys(
                payload,
                {
                    "title", "summary", "current_topics",
                    "unresolved_questions", "decisions",
                    "decision_records", "status",
                },
                kind,
            )
            if thread_id != record_id:
                raise ValidationError("Imported conversation reference is invalid")

            _validate_import_text(payload["title"], "conversation title", 300)
            _validate_import_text(payload["status"], "conversation status", 100)
            _validate_import_text(
                payload["summary"], "conversation summary", 20000,
                optional=True,
            )
            _validate_import_text_list(payload, "current_topics", 50000, 12)
            _validate_import_text_list(
                payload, "unresolved_questions", 1000, 100
            )
            _validate_import_text_list(payload, "decisions", 1000, 100)

            decision_records = payload["decision_records"]
            if not isinstance(decision_records, list) or len(decision_records) > 100:
                raise ValidationError("Imported decision records are invalid")

            for item in decision_records:
                if not isinstance(item, dict) or set(item) != {"text", "status"}:
                    raise ValidationError("Imported decision record is invalid")
                _validate_import_text(item["text"], "decision", 1000)
                if (
                    not isinstance(item["status"], str)
                    or item["status"] not in {
                        "proposed", "confirmed", "rejected", "superseded"
                    }
                ):
                    raise ValidationError("Imported decision status is invalid")

            threads[record_id] = record

        elif kind == "message":
            _validate_import_keys(
                payload, {"role", "content", "source_ref"}, kind
            )
            if not isinstance(thread_id, str) or not thread_id:
                raise ValidationError("Imported message has no conversation reference")
            if (
                not isinstance(payload["role"], str)
                or payload["role"] not in {"user", "assistant", "system", "tool"}
            ):
                raise ValidationError("Imported message role is invalid")
            _validate_import_text(payload["content"], "message", 50000)
            _validate_import_text(
                payload["source_ref"], "source reference", 500, optional=True
            )
            messages[record_id] = record

        elif kind in {"ledger", "question"}:
            if not isinstance(thread_id, str) or not thread_id:
                raise ValidationError("Imported continuity record has no conversation reference")

            if kind == "ledger":
                _validate_import_keys(
                    payload,
                    {"kind", "text", "status", "source_message_id"},
                    kind,
                )
                if not isinstance(payload["kind"], str) or payload["kind"] not in {
                    "FACT", "DECISION", "ASSUMPTION", "SUGGESTION"
                }:
                    raise ValidationError("Imported ledger kind is invalid")
                if not isinstance(payload["status"], str) or payload["status"] not in {
                    "OPEN", "PROPOSED", "DECIDED", "CONFIRMED",
                    "DONE", "SUPERSEDED", "DROPPED",
                }:
                    raise ValidationError("Imported ledger status is invalid")
                _validate_import_text(payload["text"], "ledger text", 1000)
            else:
                _validate_import_keys(
                    payload,
                    {"text", "status", "resolution", "source_message_id"},
                    kind,
                )
                if not isinstance(payload["status"], str) or payload["status"] not in {
                    "open", "resolved", "stale"
                }:
                    raise ValidationError("Imported question status is invalid")
                resolution = payload["resolution"]
                if resolution is not None and resolution != "manual":
                    raise ValidationError("Imported question resolution is invalid")
                _validate_import_text(payload["text"], "question", 1000)

            source_id = payload["source_message_id"]
            if source_id is not None:
                _validate_import_text(source_id, "source message ID", 256)

        elif kind == "memory":
            _validate_import_keys(
                payload,
                {"content", "category", "source_ref", "history", "approved"},
                kind,
            )
            if thread_id is not None:
                raise ValidationError("Imported memory has an invalid conversation reference")
            if payload["approved"] is not True:
                raise ValidationError("Imported memory is not approved")

            _validate_import_text(payload["content"], "memory", 10000)
            _validate_import_text(payload["category"], "category", 100)
            _validate_import_text(
                payload["source_ref"], "source reference", 500, optional=True
            )

            history = payload["history"]
            if not isinstance(history, list) or len(history) > 100:
                raise ValidationError("Imported memory history is invalid")

            for item in history:
                if not isinstance(item, dict) or set(item) != {
                    "content", "updated_at", "version"
                }:
                    raise ValidationError("Imported memory revision is invalid")
                _validate_import_text(item["content"], "memory revision", 10000)
                _validate_import_text(item["updated_at"], "revision timestamp", 128)
                version = item["version"]
                if isinstance(version, bool) or not isinstance(version, int) or version < 1:
                    raise ValidationError("Imported memory revision version is invalid")

        elif kind == "history_link":
            _validate_import_keys(
                payload,
                {"history_session_id", "thread_id"},
                kind,
            )
            _validate_import_text(payload["history_session_id"], "history session ID", 256)
            _validate_import_text(payload["thread_id"], "thread ID", 256)
            if thread_id != payload["thread_id"]:
                raise ValidationError("Imported history link thread reference is invalid")

        else:
            raise ValidationError("Unsupported SmartMemory record kind")

    # Validate references only after all records have been inspected.
    for record in records:
        kind = record["kind"]
        project_id = record["project_id"]
        thread_id = record["thread_id"]

        if kind == "thread":
            if project_id is not None and project_id not in projects:
                raise ValidationError("Imported conversation references a missing project")

        elif kind == "message":
            thread = threads.get(thread_id)
            if thread is None:
                raise ValidationError("Imported message references a missing conversation")
            if project_id != thread["project_id"]:
                raise ValidationError("Imported message project reference does not match")

        elif kind in {"ledger", "question"}:
            thread = threads.get(thread_id)
            if thread is None:
                raise ValidationError("Imported continuity record references a missing conversation")
            if project_id != thread["project_id"]:
                raise ValidationError("Imported continuity project reference does not match")
            source_id = record["payload"]["source_message_id"]
            if source_id is not None:
                message = messages.get(source_id)
                if message is None or message["thread_id"] != thread_id:
                    raise ValidationError("Imported continuity source message is invalid")

        elif kind == "memory":
            if project_id is not None and project_id not in projects:
                raise ValidationError("Imported memory references a missing project")


class SmartMemory:
    """Approval-based encrypted memory service. Candidate queue exists only in RAM."""
    def __init__(
        self,
        database: str | Path,
        passphrase: str | None = None,
        *,
        key_factory=None,
    ):
        self._lock = threading.RLock()
        self.store = EncryptedStore(
            database,
            passphrase,
            key_factory=key_factory,
        )
        self._pending: dict[str,MemoryCandidate]={}
        self.MAX_PENDING_CANDIDATES = 1000
        self.MAX_TRACKING_ITEMS = 100
        self.MAX_HISTORY_ITEMS = 100

    @_synchronized
    def create_project(self, name: str, purpose: str, constraints: list[str] | None=None) -> str:
        name=_text(name,"project name",200); purpose=_text(purpose,"project purpose",2000)
        if constraints is not None and not isinstance(constraints,list):
            raise ValidationError("Invalid project constraints")
        if constraints is not None and len(constraints) > self.MAX_TRACKING_ITEMS:
            raise ValidationError("Project constraints are limited to 100 items")
        constraints=[_text(x,"project constraint",1000) for x in (constraints or [])]
        pid=_id("prj"); now=utc_now()
        self.store.put(pid,"project",{"name":name,"purpose":purpose,"status":"active","constraints":constraints or [],"decisions":[],"milestones":[],"pending_tasks":[]},project_id=pid,created_at=now,updated_at=now)
        return pid

    @_synchronized
    def get_project(self, project_id: str):
        r=self.store.get(project_id)
        if not r or r["kind"]!="project": raise NotFoundError("Project not found")
        return {"project_id":project_id,**r["payload"],"updated_at":r["updated_at"]}

    @_synchronized
    def list_projects(self, *, status: str | None = None):
        if status is not None:
            status = _text(status, "status", 100).casefold()
        records = self.store.list("project")
        projects = []
        for r in records:
            payload = r["payload"]
            if status is not None and str(payload.get("status", "")).casefold() != status:
                continue
            projects.append({
                "project_id": r["record_id"],
                **payload,
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            })
        projects.sort(key=lambda x: (x.get("updated_at") or "", x["project_id"]), reverse=True)
        return projects

    @_synchronized
    def delete_project(self, project_id: str, *, approved: bool = False) -> bool:
        if approved is not True:
            raise ApprovalRequiredError("Explicit approval is required to delete a project")
        r = self.store.get(project_id)
        if not r or r["kind"] != "project":
            raise NotFoundError("Project not found")
        return self.store.delete(project_id, expected_version=r["version"])

    @_synchronized
    def update_project(self, project_id: str, *, status=None, decision=None, milestone=None, pending_task=None, remove_task=None):
        r=self.store.get(project_id)
        if not r or r["kind"]!="project": raise NotFoundError("Project not found")
        p=r["payload"]
        for field in ("decisions", "milestones", "pending_tasks"):
            values = p.get(field, [])
            if not isinstance(values, list) or len(values) > self.MAX_TRACKING_ITEMS:
                raise ValidationError(f"Stored project {field} is invalid or exceeds its limit")
        p.setdefault("decisions", [])
        p.setdefault("milestones", [])
        p.setdefault("pending_tasks", [])
        if remove_task is not None:
            remove_task = _text(remove_task, "task to remove", 1000)
        if remove_task is not None:
            p["pending_tasks"] = [x for x in p["pending_tasks"] if x != remove_task]
        if status is not None: p["status"]=_text(status,"status",100)
        if decision is not None:
            if len(p.get("decisions", [])) >= self.MAX_TRACKING_ITEMS:
                raise ValidationError("Project decisions are limited to 100 items")
            p["decisions"].append(_text(decision,"decision",2000))
        if milestone is not None:
            if len(p.get("milestones", [])) >= self.MAX_TRACKING_ITEMS:
                raise ValidationError("Project milestones are limited to 100 items")
            p["milestones"].append(_text(milestone,"milestone",1000))
        if pending_task is not None:
            if len(p.get("pending_tasks", [])) >= self.MAX_TRACKING_ITEMS:
                raise ValidationError("Project pending tasks are limited to 100 items")
            p["pending_tasks"].append(_text(pending_task,"pending task",1000))
        self.store.put(project_id,"project",p,project_id=project_id,created_at=r["created_at"],version=r["version"]+1)

    @_synchronized
    def get_history_thread(self, history_session_id: str) -> str | None:
        """Return the Smart Memory thread linked to a HISTORY session."""
        session_id = _text(history_session_id, "HISTORY session ID", 128)
        digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
        record = self.store.get("hlink_" + digest)

        if record is None:
            return None
        if record["kind"] != "history_link":
            raise ValidationError("HISTORY link record has an invalid kind")

        payload = record["payload"]
        if (
            not isinstance(payload, dict)
            or payload.get("history_session_id") != session_id
            or not isinstance(payload.get("thread_id"), str)
        ):
            raise ValidationError("HISTORY link record is invalid")

        thread_id = _text(payload["thread_id"], "thread ID", 256)
        thread = self.store.get(thread_id)
        if thread is None or thread["kind"] != "thread":
            raise NotFoundError("Linked Smart Memory thread not found")

        return thread_id

    @_synchronized
    def get_or_create_history_thread(
        self,
        history_session_id: str,
        title: str,
        project_id: str | None = None,
    ) -> str:
        """Atomically create a thread and stable link to a HISTORY session."""
        session_id = _text(history_session_id, "HISTORY session ID", 128)
        existing = self.get_history_thread(session_id)
        if existing is not None:
            return existing

        title = _text(title, "conversation title", 300)
        if project_id is not None:
            self.get_project(project_id)

        digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
        link_id = "hlink_" + digest
        thread_id = _id("thr")
        now = utc_now()

        self.store.put_batch([
            {
                "record_id": thread_id,
                "kind": "thread",
                "payload": {
                    "title": title,
                    "summary": None,
                    "current_topics": [],
                    "unresolved_questions": [],
                    "decisions": [],
                    "decision_records": [],
                    "status": "active",
                },
                "project_id": project_id,
                "thread_id": thread_id,
                "created_at": now,
                "updated_at": now,
                "version": 1,
            },
            {
                "record_id": link_id,
                "kind": "history_link",
                "payload": {
                    "history_session_id": session_id,
                    "thread_id": thread_id,
                },
                "project_id": project_id,
                "thread_id": thread_id,
                "created_at": now,
                "updated_at": now,
                "version": 1,
            },
        ])
        return thread_id

    @_synchronized
    def get_history_thread_info(self, history_session_id: str):
        """Return lightweight summary/project metadata for a linked HISTORY session."""
        thread_id = self.get_history_thread(history_session_id)
        if thread_id is None:
            return None
        thread = self.store.get(thread_id)
        if not thread or thread["kind"] != "thread":
            return None
        payload = thread["payload"]
        return {
            "thread_id": thread_id,
            "project_id": thread.get("project_id"),
            "title": payload.get("title"),
            "summary": payload.get("summary"),
            "current_topics": list(payload.get("current_topics", [])),
            "updated_at": thread.get("updated_at"),
        }

    @_synchronized
    def link_thread_project(self, thread_id: str, project_id: str | None) -> None:
        """Associate an existing thread and its tracking records with a project."""
        thread = self.store.get(thread_id)
        if not thread or thread["kind"] != "thread":
            raise NotFoundError("Conversation not found")
        if project_id is not None:
            self.get_project(project_id)
        self.store.put(
            thread_id,
            "thread",
            thread["payload"],
            project_id=project_id,
            thread_id=thread_id,
            created_at=thread["created_at"],
            version=thread["version"] + 1,
        )
        for kind in ("ledger", "question"):
            for item in self.store.list(kind, thread_id=thread_id):
                self.store.put(
                    item["record_id"],
                    kind,
                    item["payload"],
                    project_id=project_id,
                    thread_id=thread_id,
                    created_at=item["created_at"],
                    version=item["version"] + 1,
                )

    @_synchronized
    def delete_history_thread(self, history_session_id: str) -> bool:
        """Delete the Smart Memory thread, tracking items, and pending candidates for a HISTORY session."""
        session_id = _text(history_session_id, "HISTORY session ID", 128)
        digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
        link_id = "hlink_" + digest
        record = self.store.get(link_id)

        thread_id = None
        if record is not None and record.get("kind") == "history_link":
            payload = record.get("payload") or {}
            if isinstance(payload.get("thread_id"), str):
                thread_id = payload["thread_id"]

        refs_to_clear = {session_id, f"history:{session_id}"}
        if thread_id:
            refs_to_clear.add(thread_id)
        for cid in [
            c.candidate_id
            for c in self._pending.values()
            if c.source_ref in refs_to_clear
        ]:
            self._pending.pop(cid, None)

        if record is None:
            return False

        if thread_id:
            for kind in ("ledger", "question"):
                for item in self.store.list(kind, thread_id=thread_id):
                    self.store.delete(item["record_id"])
            self.store.delete(thread_id)

        self.store.delete(link_id)
        return True

    @_synchronized
    def update_summary_from_history(
        self,
        thread_id: str,
        messages: list,
        *,
        keep_recent: int = 8,
    ) -> str:
        """Store a deterministic summary without copying HISTORY messages."""
        if (
            isinstance(keep_recent, bool)
            or not isinstance(keep_recent, int)
            or not 0 <= keep_recent <= 100
        ):
            raise ValidationError("Invalid keep_recent")
        if not isinstance(messages, list):
            raise ValidationError("HISTORY messages must be a list")

        thread = self.store.get(thread_id)
        if thread is None or thread["kind"] != "thread":
            raise NotFoundError("Conversation not found")

        older = messages[:-keep_recent] if keep_recent else messages
        lines = []

        for item in older:
            if not isinstance(item, dict):
                raise ValidationError("Invalid HISTORY message")
            role = item.get("role")
            content = item.get("content")
            if role not in {"user", "assistant"}:
                raise ValidationError("Invalid HISTORY message role")
            if (
                not isinstance(content, str)
                or not content.strip()
                or len(content) > 50000
            ):
                raise ValidationError("Invalid HISTORY message content")

            excerpt = content.strip().replace("\n", " ")
            if len(excerpt) > 420:
                excerpt = excerpt[:417] + "..."
            lines.append(f"{role}: {excerpt}")

        if not lines:
            return thread["payload"].get("summary") or ""

        summary = _text("\n".join(lines[-40:]), "summary", 20000)
        payload = dict(thread["payload"])
        payload["summary"] = summary

        self.store.put(
            thread_id,
            "thread",
            payload,
            project_id=thread["project_id"],
            thread_id=thread_id,
            created_at=thread["created_at"],
            version=thread["version"] + 1,
        )
        return summary

    @_synchronized
    def start_conversation(self, title: str, project_id: str | None=None) -> str:
        title=_text(title,"conversation title",300)
        if project_id is not None: self.get_project(project_id)
        tid=_id("thr"); now=utc_now()
        self.store.put(tid,"thread",{"title":title,"summary":None,"current_topics":[],"unresolved_questions":[],"decisions":[],"decision_records":[],"status":"active"},project_id=project_id,thread_id=tid,created_at=now,updated_at=now)
        return tid

    @_synchronized
    def add_message(self, thread_id: str, role: str, content: str, *, source_ref: str | None=None) -> str:
        thread = self.store.get(thread_id)
        if not thread or thread["kind"] != "thread":
            raise NotFoundError("Conversation not found")
        if role not in {"user", "assistant", "system", "tool"}:
            raise ValidationError("Invalid message role")

        content = _text(content, "message", 50000)
        if source_ref is not None:
            source_ref = _text(source_ref, "source reference", 500)

        mid = _id("msg")
        now = utc_now()
        thread_payload = dict(thread["payload"])
        topics = thread_payload.get("current_topics", [])
        if (
            not isinstance(topics, list)
            or len(topics) > 12
            or any(not isinstance(topic, str) for topic in topics)
        ):
            raise ValidationError("Stored conversation topics are invalid")

        thread_payload["current_topics"] = list(dict.fromkeys(
            topics + self._extract_topics(content)
        ))[:12]

        batch = [
            {
                "record_id": mid,
                "kind": "message",
                "payload": {
                    "role": role,
                    "content": content,
                    "source_ref": source_ref,
                },
                "project_id": thread["project_id"],
                "thread_id": thread_id,
                "created_at": now,
                "updated_at": now,
                "version": 1,
            },
            {
                "record_id": thread_id,
                "kind": "thread",
                "payload": thread_payload,
                "project_id": thread["project_id"],
                "thread_id": thread_id,
                "created_at": thread["created_at"],
                "updated_at": now,
                "version": thread["version"] + 1,
            },
        ]

        if role in {"user", "assistant"}:
            old_ledger = self.store.list("ledger", thread_id=thread_id)
            old_questions = self.store.list("question", thread_id=thread_id)

            ledger_seen = {
                (x["payload"]["kind"], x["payload"]["text"].casefold())
                for x in old_ledger
            }
            question_seen = {
                x["payload"]["text"].casefold() for x in old_questions
            }

            ledger_count = len(old_ledger)
            for item in _extract_continuity_ledger(role, content):
                key = (item["kind"], item["text"].casefold())
                if key in ledger_seen or ledger_count >= self.MAX_TRACKING_ITEMS:
                    continue
                ledger_seen.add(key)
                ledger_count += 1
                batch.append({
                    "record_id": _id("led"),
                    "kind": "ledger",
                    "payload": {**item, "source_message_id": mid},
                    "project_id": thread["project_id"],
                    "thread_id": thread_id,
                    "created_at": now,
                    "updated_at": now,
                    "version": 1,
                })

            question_count = len(old_questions)
            if role == "user":
                for question in _extract_questions(content):
                    key = question.casefold()
                    if key in question_seen or question_count >= self.MAX_TRACKING_ITEMS:
                        continue
                    question_seen.add(key)
                    question_count += 1
                    batch.append({
                        "record_id": _id("qst"),
                        "kind": "question",
                        "payload": {
                            "text": question,
                            "status": "open",
                            "resolution": None,
                            "source_message_id": mid,
                        },
                        "project_id": thread["project_id"],
                        "thread_id": thread_id,
                        "created_at": now,
                        "updated_at": now,
                        "version": 1,
                    })

        self.store.put_batch(batch)
        return mid

    @staticmethod
    def _extract_topics(text: str):
        words=[w.casefold() for w in _WORD.findall(text) if len(w)>4]
        return [w for w,_ in Counter(words).most_common(4)]

    @_synchronized
    def conversation(self, thread_id: str):
        t=self.store.get(thread_id)
        if not t or t["kind"]!="thread": raise NotFoundError("Conversation not found")
        messages = self.store.list("message", thread_id=thread_id)
        ledger = self.store.list("ledger", thread_id=thread_id)
        questions = self.store.list("question", thread_id=thread_id)
        return {
            "thread_id": thread_id,
            "project_id": t["project_id"],
            **t["payload"],
            "messages": [
                {"message_id": m["record_id"], **m["payload"], "created_at": m["created_at"]}
                for m in messages
            ],
            "ledger": [
                {"ledger_id": x["record_id"], **x["payload"]}
                for x in ledger
            ],
            "questions": [
                {"question_id": x["record_id"], **x["payload"]}
                for x in questions
            ],
        }

    @_synchronized
    def summarize_conversation(self, thread_id: str, *, keep_recent: int=8) -> str:
        if isinstance(keep_recent, bool) or not isinstance(keep_recent,int) or not 0<=keep_recent<=100: raise ValidationError("Invalid keep_recent")
        t=self.store.get(thread_id)
        if not t or t["kind"]!="thread": raise NotFoundError("Conversation not found")
        msgs=self.store.list("message",thread_id=thread_id)
        older=msgs[:-keep_recent] if keep_recent else msgs
        if not older: return t["payload"].get("summary") or ""
        # Deterministic extractive summary; it does not invent facts or call an AI.
        lines=[]
        for m in older:
            p=m["payload"]; excerpt=p["content"].strip().replace("\n"," ")
            if len(excerpt)>420: excerpt=excerpt[:417]+"..."
            lines.append(f"{p['role']}: {excerpt}")
        summary="\n".join(lines[-40:])
        t["payload"]["summary"]=summary
        self.store.put(thread_id,"thread",t["payload"],project_id=t["project_id"],thread_id=thread_id,created_at=t["created_at"],version=t["version"]+1)
        return summary

    @_synchronized
    def set_thread_tracking(self, thread_id: str, *, unresolved_questions=None, decisions=None, decision_records=None):
        t=self.store.get(thread_id)
        if not t or t["kind"]!="thread": raise NotFoundError("Conversation not found")
        p=t["payload"]
        if unresolved_questions is not None:
            if not isinstance(unresolved_questions, list) or len(unresolved_questions) > self.MAX_TRACKING_ITEMS:
                raise ValidationError("unresolved_questions must be a list of at most 100 items")
            p["unresolved_questions"] = [
                _text(x, "question", 1000) for x in unresolved_questions
            ]

        if decisions is not None:
            if not isinstance(decisions, list) or len(decisions) > self.MAX_TRACKING_ITEMS:
                raise ValidationError("decisions must be a list of at most 100 items")
            p["decisions"] = [
                _text(x, "decision", 1000) for x in decisions
            ]

        if decision_records is not None:
            if not isinstance(decision_records, list) or len(decision_records) > self.MAX_TRACKING_ITEMS:
                raise ValidationError("decision_records must be a list of at most 100 items")

            records = []
            for item in decision_records:
                if not isinstance(item, dict):
                    raise ValidationError("Invalid decision record")

                status = item.get("status")
                if not isinstance(status, str) or status not in {
                    "proposed", "confirmed", "rejected", "superseded"
                }:
                    raise ValidationError("Invalid decision record")

                records.append({
                    "text": _text(item.get("text"), "decision", 1000),
                    "status": status,
                })

            p["decision_records"] = records
        self.store.put(thread_id,"thread",p,project_id=t["project_id"],thread_id=thread_id,created_at=t["created_at"],version=t["version"]+1)

    @_synchronized
    def add_ledger_item(self, thread_id: str, kind: str, text: str, *, status=None):
        thread = self.store.get(thread_id)
        if not thread or thread["kind"] != "thread":
            raise NotFoundError("Conversation not found")
        defaults = {
            "FACT": "CONFIRMED",
            "DECISION": "DECIDED",
            "ASSUMPTION": "OPEN",
            "SUGGESTION": "PROPOSED",
        }
        if kind not in defaults:
            raise ValidationError("Invalid ledger kind")
        if status is None:
            status = defaults[kind]
        if status not in {
            "OPEN", "PROPOSED", "DECIDED", "CONFIRMED",
            "DONE", "SUPERSEDED", "DROPPED",
        }:
            raise ValidationError("Invalid ledger status")
        text = _text(text, "ledger text", 1000)
        current = self.store.list("ledger", thread_id=thread_id)
        if len(current) >= self.MAX_TRACKING_ITEMS:
            raise ValidationError("Ledger item limit reached")
        if any(
            x["payload"]["kind"] == kind
            and x["payload"]["text"].casefold() == text.casefold()
            for x in current
        ):
            raise ValidationError("Duplicate ledger item")
        item_id = _id("led")
        now = utc_now()
        self.store.put(
            item_id, "ledger",
            {"kind": kind, "text": text, "status": status, "source_message_id": None},
            project_id=thread["project_id"], thread_id=thread_id,
            created_at=now, updated_at=now, version=1,
        )
        return item_id

    @_synchronized
    def set_ledger_status(self, ledger_id: str, status: str):
        if status not in {
            "OPEN", "PROPOSED", "DECIDED", "CONFIRMED",
            "DONE", "SUPERSEDED", "DROPPED",
        }:
            raise ValidationError("Invalid ledger status")
        item = self.store.get(ledger_id)
        if not item or item["kind"] != "ledger":
            raise NotFoundError("Ledger item not found")
        item["payload"]["status"] = status
        self.store.put(
            ledger_id, "ledger", item["payload"],
            project_id=item["project_id"], thread_id=item["thread_id"],
            created_at=item["created_at"], version=item["version"] + 1,
        )

    @_synchronized
    def add_question(self, thread_id: str, text: str):
        thread = self.store.get(thread_id)
        if not thread or thread["kind"] != "thread":
            raise NotFoundError("Conversation not found")
        text = _text(text, "question", 1000)
        current = self.store.list("question", thread_id=thread_id)
        if len(current) >= self.MAX_TRACKING_ITEMS:
            raise ValidationError("Question limit reached")
        if any(x["payload"]["text"].casefold() == text.casefold() for x in current):
            raise ValidationError("Duplicate question")
        question_id = _id("qst")
        now = utc_now()
        self.store.put(
            question_id, "question",
            {
                "text": text, "status": "open",
                "resolution": None, "source_message_id": None,
            },
            project_id=thread["project_id"], thread_id=thread_id,
            created_at=now, updated_at=now, version=1,
        )
        return question_id

    @_synchronized
    def resolve_question(self, question_id: str, *, status="resolved"):
        if status not in {"resolved", "stale"}:
            raise ValidationError("Invalid question status")
        item = self.store.get(question_id)
        if not item or item["kind"] != "question":
            raise NotFoundError("Question not found")
        item["payload"]["status"] = status
        item["payload"]["resolution"] = "manual"
        self.store.put(
            question_id, "question", item["payload"],
            project_id=item["project_id"], thread_id=item["thread_id"],
            created_at=item["created_at"], version=item["version"] + 1,
        )

    # Nilai rahasia: ditolak untuk semua penyimpanan memori.
    _SECRET_VALUE_RE = re.compile(
        r"(?:\b(?:sk-|gsk_|ghp_|gho_|github_pat_|hf_|AIza|xox[baprs]-)[A-Za-z0-9_-]{8,}"
        r"|\bAKIA[0-9A-Z]{16}\b"
        r"|\b\d{6,12}:[A-Za-z0-9_-]{30,}"
        r"|\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\."
        r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
        r"|(?<!\d)\d(?:[ -]?\d){11,}(?!\d)"
        r"|(?:api[_ -]?key|token|secret|password|passwd|pwd|sandi|(?<![a-z])pin)\s*[:=]\s*\S{4,})",
        re.I,
    )
    # Sekadar menyebut: cukup untuk melewati simpan otomatis.
    _SECRET_MENTION_RE = re.compile(
        r"(?<![A-Za-z])(?:api[_ -]?key|password|passwd|pwd|kata[_ -]?sandi|sandi|secret|"
        r"(?:access|auth|refresh)[_ -]?token|bearer|otp|cvv)(?![A-Za-z])"
        r"|(?<![A-Za-z])pin(?![A-Za-z])[^.\n]{0,30}\d{4,}",
        re.I,
    )
    _RANDOM_STRING_RE = re.compile(
        r"\b(?=[A-Za-z0-9_-]*[a-z])(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}\b"
    )

    _QUESTION_START_RE = re.compile(
        r"^(?:apa|apakah|bagaimana|kenapa|mengapa|siapa|kapan|dimana|di\s+mana|"
        r"berapa|mana|bisakah|bolehkah|tolong|bisa\s+kah|"
        r"what|how|why|who|when|where|which|can\s+you|could\s+you|would\s+you|please)\b",
        re.I,
    )
    _TRANSIENT_RE = re.compile(
        r"\b(?:hari\s+ini\s+saja|untuk\s+sekarang|sementara\s+ini|kali\s+ini\s+saja|"
        r"for\s+now|just\s+this\s+once|today\s+only)\b",
        re.I,
    )
    _MEMORY_RULES = (
        (re.compile(
            r"\b(i\s+prefer|i\s+always\s+prefer|my\s+preference\s+is|"
            r"preferensi\s+saya|saya\s+lebih\s+suka|aku\s+lebih\s+suka|"
            r"saya\s+selalu\s+memilih|favorit\s+saya|"
            r"saya\s+biasanya\s+(?:pakai|memakai|menggunakan)|"
            r"aku\s+biasanya\s+(?:pakai|memakai|menggunakan))\b",
            re.I,
        ), "preference"),
        (re.compile(
            r"\b(i\s+decided|we\s+decided|we\s+have\s+decided|our\s+decision\s+is|"
            r"saya\s+(?:telah\s+|sudah\s+)?memutuskan|kita\s+(?:telah\s+|sudah\s+)?memutuskan|"
            r"kami\s+(?:telah\s+|sudah\s+)?sepakat|kita\s+(?:telah\s+|sudah\s+)?sepakat|"
            r"keputusan\s+(?:saya|kita|kami)\s+adalah)\b",
            re.I,
        ), "decision"),
        (re.compile(
            r"\b(from\s+now\s+on|going\s+forward|must\s+always|must\s+never|do\s+not\s+change|"
            r"always\s+use|never\s+use|"
            r"mulai\s+sekarang|ke\s+depannya|harus\s+selalu|jangan\s+pernah|"
            r"tidak\s+boleh\s+diubah|aturan\s+(?:tetap|wajib|baru))\b",
            re.I,
        ), "constraint"),
        (re.compile(
            r"\b(project|roadmap|milestone|proyek)\b.*\b(uses|will\s+use|completed|finished|must|"
            r"menggunakan|akan\s+menggunakan|selesai|rampung|harus|fokus)\b",
            re.I,
        ), "project"),
    )

    _PASTED_CONTENT_RE = re.compile(
        r"(?:forwarded\s+message|pesan\s+diteruskan|begin\s+forwarded|"
        r"(?:tolong\s+|bisa\s+|coba\s+)?(?:ringkas|rangkum|terjemah(?:kan)?|analisis|koreksi|cek|review|baca|periksa)"
        r"\s+(?:pesan|chat|email|surel|teks|artikel|dokumen|kutipan|kalimat|catatan)\s+(?:ini|berikut|di\s+bawah))",
        re.I,
    )
    _ATTRIBUTION_RE = re.compile(
        r"\b(?:kata\s+(?:dia|mereka|klien|teman|bos|atasan|rekan)|menurut(?:nya|\s+mereka)|"
        r"(?:pesan|email|surel|chat)\s+dari\s+\S+|dikutip\s+dari)\b",
        re.I,
    )

    @classmethod
    def _is_pasted_message(cls, content: str) -> bool:
        if "```" in content:
            return True
        return bool(cls._PASTED_CONTENT_RE.search(content[:400]))

    @classmethod
    def _is_blocked_for_auto_memory(cls, sentence: str) -> bool:
        s = (sentence or "").strip()
        if len(s) < 15 or len(s) > 300:
            return True
        if s.startswith(">"):
            return True
        if (s[0] in ('"', "'", "“") and s[-1] in ('"', "'", "”")) or cls._ATTRIBUTION_RE.search(s):
            return True
        if s.endswith("?") or cls._QUESTION_START_RE.search(s):
            return True
        if "```" in s or "`" in s or "http://" in s or "https://" in s or "Traceback (most recent" in s:
            return True
        if (
            cls._SECRET_VALUE_RE.search(s)
            or cls._SECRET_MENTION_RE.search(s)
            or cls._RANDOM_STRING_RE.search(s)
        ):
            return True
        if cls._TRANSIENT_RE.search(s):
            return True
        return False

    def _match_durable_memories(self, content: str, *, role="user", project_id=None):
        if role != "user" or not isinstance(content, str) or not content.strip():
            return []
        content = content.strip()[:20000]
        if self._is_pasted_message(content):
            return []
        if project_id is not None:
            self.get_project(project_id)
        existing_memories = {m.content.casefold() for m in self.all_memories()}
        matched = []
        seen_norms = set()
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", content):
            sentence = sentence.strip()
            if not sentence or self._is_blocked_for_auto_memory(sentence):
                continue
            norm = sentence.casefold()
            if norm in existing_memories or norm in seen_norms:
                continue
            for pattern, category in self._MEMORY_RULES:
                if pattern.search(sentence):
                    target_id = self._find_patch_target(sentence, category=category, project_id=project_id)
                    matched.append((sentence, category, target_id))
                    seen_norms.add(norm)
                    break
        return matched

    @_synchronized
    def detect_memory_candidates(self, content: str, *, role="user", project_id=None, source_ref=None):
        """Create review-only candidates from strict phrase heuristics."""
        candidates = []
        for sentence, category, target_id in self._match_durable_memories(
            content, role=role, project_id=project_id
        ):
            norm = sentence.casefold()
            if any(c.content.casefold() == norm for c in self._pending.values()):
                continue
            candidates.append(self.propose_memory(
                sentence,
                category=category,
                project_id=project_id,
                source_ref=source_ref,
                target_memory_id=target_id,
            ))
        return tuple(candidates)

    @_synchronized
    def auto_save_memories(self, content: str, *, role="user", project_id=None, source_ref=None):
        """Detect durable user statements with strict filters and persist them directly.

        Updates an existing memory in-place only when a clear polarity contradiction
        is detected on the same core topic (preserving history for restore_memory),
        so distinct rules with similar boilerplate words are never overwritten.
        """
        saved = []
        for sentence, category, _target in self._match_durable_memories(
            content, role=role, project_id=project_id
        ):
            conflict_target = self._find_contradiction_target(
                sentence, category=category, project_id=project_id
            )
            old_content = None
            if conflict_target is not None:
                prev = self.store.get(conflict_target)
                if prev and prev.get("kind") == "memory":
                    old_content = (prev.get("payload") or {}).get("content")
            mid, action = self.save_memory(
                sentence,
                category=category,
                project_id=project_id,
                source_ref=source_ref,
                target_memory_id=conflict_target,
            )
            saved.append({
                "memory_id": mid,
                "action": action,
                "category": category,
                "content": sentence,
                "old_content": old_content,
            })
        return saved

    @_synchronized
    def save_memory(self, content: str, *, category="general", project_id=None, source_ref=None, target_memory_id=None):
        """Persist or update a long-term memory directly without pending approval."""
        content = _text(content, "memory", 10000)
        if self._SECRET_VALUE_RE.search(content):
            raise ValidationError("Content appears to contain a credential; it was not stored")
        category = _text(category, "category", 100)
        if source_ref is not None:
            source_ref = _text(source_ref, "source reference", 500)
        if project_id is not None:
            self.get_project(project_id)
        if target_memory_id is not None:
            self.update_memory(
                target_memory_id,
                content,
                category=category,
                project_id=project_id if project_id is not None else _UNSET,
                approved=True,
            )
            return target_memory_id, "updated"
        mid = _id("mem")
        now = utc_now()
        payload = {
            "content": content,
            "category": category,
            "source_ref": source_ref,
            "history": [],
            "approved": True,
        }
        self.store.put(
            mid,
            "memory",
            payload,
            project_id=project_id,
            created_at=now,
            updated_at=now,
        )
        return mid, "created"

    @_synchronized
    def has_memory_history(self, memory_id: str) -> bool:
        r = self.store.get(memory_id)
        if not r or r["kind"] != "memory":
            return False
        history = (r.get("payload") or {}).get("history")
        return isinstance(history, list) and len(history) > 0

    @_synchronized
    def restore_memory(self, memory_id: str) -> str:
        """Restore the previous version of a memory from its saved history."""
        r = self.store.get(memory_id)
        if not r or r["kind"] != "memory":
            raise NotFoundError("Memory not found")
        p = dict(r["payload"])
        history = list(p.get("history") or [])
        if not history:
            raise ValidationError("Tidak ada versi sebelumnya untuk dipulihkan.")
        prev = history.pop()
        prev_content = _text(prev["content"], "memory", 10000)
        p["content"] = prev_content
        p["history"] = history
        self.store.put(
            memory_id,
            "memory",
            p,
            project_id=r["project_id"],
            created_at=r["created_at"],
            version=r["version"] + 1,
        )
        return prev_content

    @_synchronized
    def edit_candidate(self, candidate_id: str, new_content: str, *, category=None) -> MemoryCandidate:
        old=self._pending.get(candidate_id)
        if old is None: raise NotFoundError("Pending candidate not found")
        content=_text(new_content,"memory candidate",10000)
        cat=_text(category,"category",100) if category is not None else old.category
        edited=MemoryCandidate(old.candidate_id,content,cat,old.project_id,old.source_ref,old.confidence,old.created_at)
        self._pending[candidate_id]=edited
        return edited

    @_synchronized
    def delete_candidate(self, candidate_id: str) -> bool:
        return self.reject_memory(candidate_id)

    def _find_contradiction_target(self, content: str, *, category: str | None = None, project_id: str | None = None) -> str | None:
        """Find an existing memory with the same core topic but opposite polarity."""
        neg_words = {
            "tidak", "tak", "nggak", "gak", "bukan", "jangan", "berhenti",
            "stop", "hindari", "dilarang", "tanpa",
            "not", "no", "never", "dont", "don't", "avoid", "stop", "without",
        }
        boiler_words = {
            "saya", "aku", "kami", "kita", "yang", "dan", "atau", "dengan",
            "di", "ke", "dari", "untuk", "pada", "ini", "itu", "adalah",
            "mulai", "sekarang", "lebih", "lagi", "pernah", "selalu", "harus",
            "akan", "bisa", "boleh", "suka", "ingin", "mau", "tolong", "pakai",
            "gunakan", "berikan", "ubah", "ganti", "jadi",
            "i", "my", "we", "our", "the", "a", "an", "is", "are", "to",
            "of", "with", "and", "or", "in", "on", "for", "that", "this",
            "now", "prefer", "always", "please", "use", "instead", "more",
        }

        def _analyze(text: str) -> tuple[bool, set[str]]:
            toks = {_SYNONYM_MAP.get(t, t) for t in _tokens(text)}
            # "don't" bisa terpecah menjadi {"don", "t"} oleh regex kata
            is_neg = bool(toks & neg_words) or ("don't" in text.casefold())
            core = {t for t in toks if t not in neg_words and t not in boiler_words and len(t) > 1}
            return is_neg, core

        new_neg, new_core = _analyze(content)
        if len(new_core) < 2:
            return None
        best_id = None
        best_score = 0.0
        for rec in self.memories(project_id=project_id):
            if category and rec.category != category:
                continue
            if rec.content.casefold() == content.casefold():
                continue
            old_neg, old_core = _analyze(rec.content)
            if old_neg == new_neg or len(old_core) < 2:
                continue
            shared = new_core & old_core
            if len(shared) < 2:
                continue
            jaccard = len(shared) / len(new_core | old_core)
            if (new_core == old_core or jaccard >= 0.70) and jaccard > best_score:
                best_score = jaccard
                best_id = rec.memory_id
        return best_id

    def _find_patch_target(self, content: str, *, category: str | None = None, project_id: str | None = None) -> str | None:
        stopwords = {
            "saya", "aku", "kami", "kita", "yang", "dan", "atau", "dengan",
            "di", "ke", "dari", "untuk", "pada", "ini", "itu", "adalah",
            "i", "my", "we", "our", "the", "a", "an", "is", "are", "to",
            "of", "with", "and", "or", "in", "on", "for", "that", "this",
        }
        def _norm_set(text: str) -> set[str]:
            return {
                _SYNONYM_MAP.get(t, t)
                for t in _tokens(text)
                if t not in stopwords
            }

        new_tokens = _norm_set(content)
        if len(new_tokens) < 2:
            return None
        best_id = None
        best_score = 0.0
        for rec in self.memories(project_id=project_id):
            if category and rec.category != category:
                continue
            if rec.content.casefold() == content.casefold():
                continue
            old_tokens = _norm_set(rec.content)
            if not old_tokens:
                continue
            shared = new_tokens & old_tokens
            if len(shared) < 2:
                continue
            union = new_tokens | old_tokens
            jaccard = len(shared) / len(union)
            contain = len(shared) / min(len(new_tokens), len(old_tokens))
            score = max(jaccard, contain)
            if (jaccard >= 0.40 or contain >= 0.60) and score > best_score:
                best_score = score
                best_id = rec.memory_id
        return best_id

    @_synchronized
    def propose_memory(self, content: str, *, category="general", project_id=None, source_ref=None, confidence=1.0, target_memory_id=None) -> MemoryCandidate:
        content=_text(content,"memory",10000); category=_text(category,"category",100)
        if source_ref is not None: source_ref=_text(source_ref,"source reference",500)
        if project_id is not None: self.get_project(project_id)
        if target_memory_id is not None:
            target = self.store.get(target_memory_id)
            if not target or target["kind"] != "memory":
                raise NotFoundError("Target memory for patch not found")
        if isinstance(confidence, bool) or not isinstance(confidence,(int,float)) or not 0<=confidence<=1: raise ValidationError("Confidence must be between 0 and 1")
        if len(self._pending) >= self.MAX_PENDING_CANDIDATES:
            raise ValidationError("Pending candidate queue is full")
        c=MemoryCandidate(_id("cand"),content,category,project_id,source_ref,float(confidence),target_memory_id=target_memory_id)
        self._pending[c.candidate_id]=c
        return c

    @_synchronized
    def pending_candidates(self): return tuple(self._pending.values())

    @_synchronized
    def reject_memory(self, candidate_id: str) -> bool:
        return self._pending.pop(candidate_id,None) is not None

    @_synchronized
    def approve_memory(self, candidate_id: str) -> str:
        c = self._pending.get(candidate_id)
        if c is None:
            raise NotFoundError("Pending candidate not found")

        target_id = getattr(c, "target_memory_id", None)
        if target_id:
            self.update_memory(
                target_id,
                c.content,
                category=c.category,
                project_id=c.project_id if c.project_id is not None else _UNSET,
                approved=True,
            )
            self._pending.pop(candidate_id, None)
            return target_id

        mid = _id("mem")
        now = utc_now()
        payload = {
            "content": c.content,
            "category": c.category,
            "source_ref": c.source_ref,
            "history": [],
            "approved": True,
        }

        # Keep the candidate pending unless encrypted persistence succeeds.
        self.store.put(
            mid,
            "memory",
            payload,
            project_id=c.project_id,
            created_at=now,
            updated_at=now,
        )
        self._pending.pop(candidate_id, None)
        return mid

    @_synchronized
    def memories(self, project_id=None):
        if project_id is not None:
            self.get_project(project_id)
            records = self.store.list("memory", project_id=project_id)
        else:
            records = self.store.list("memory", global_only=True)

        return [
            MemoryRecord(
                r["record_id"],
                r["payload"]["content"],
                r["payload"]["category"],
                r["project_id"],
                r["payload"].get("source_ref"),
                r["created_at"],
                r["updated_at"],
                r["version"],
            )
            for r in records
        ]

    @_synchronized
    def all_memories(self, search=None):
        """Return global and project memories, optionally filtered by text."""
        if search is not None:
            search = _text(search, "search", 500).casefold()

        records = self.store.list("memory")
        memories = [
            MemoryRecord(
                r["record_id"],
                r["payload"]["content"],
                r["payload"]["category"],
                r["project_id"],
                r["payload"].get("source_ref"),
                r["created_at"],
                r["updated_at"],
                r["version"],
            )
            for r in records
        ]

        if not search:
            return memories

        return [
            item for item in memories
            if search in item.memory_id.casefold()
            or search in item.content.casefold()
            or search in item.category.casefold()
            or search in (item.project_id or "").casefold()
        ]

    @_synchronized
    def update_memory(self, memory_id: str, new_content: str, *, category: str | None=None, project_id: Any=_UNSET, approved: bool=False) -> None:
        if approved is not True: raise ApprovalRequiredError("Explicit approval is required to update an approved memory")
        r=self.store.get(memory_id)
        if not r or r["kind"]!="memory": raise NotFoundError("Memory not found")
        content=_text(new_content,"memory",10000); p=r["payload"]
        if self._SECRET_VALUE_RE.search(content):
            raise ValidationError("Content appears to contain a credential; it was not stored")
        history = p.setdefault("history", [])
        if not isinstance(history, list):
            raise ValidationError("Stored memory history is invalid")
        history.append({"content":p["content"],"updated_at":utc_now(),"version":r["version"]})
        p["history"] = history[-self.MAX_HISTORY_ITEMS:]
        p["content"]=content
        if category is not None:
            p["category"] = _text(category, "category", 100)
        next_project_id = r["project_id"]
        if project_id is not _UNSET:
            if project_id is not None:
                self.get_project(project_id)
            next_project_id = project_id
        self.store.put(memory_id,"memory",p,project_id=next_project_id,created_at=r["created_at"],version=r["version"]+1)

    @_synchronized
    def delete_memory(self, memory_id: str, *, approved: bool=False) -> bool:
        if approved is not True: raise ApprovalRequiredError("Explicit approval is required to delete an approved memory")
        r=self.store.get(memory_id)
        if not r or r["kind"]!="memory": raise NotFoundError("Memory not found")
        return self.store.delete(memory_id, expected_version=r["version"])

    @_synchronized
    def retrieve(self, query: str, *, project_id=None, limit=8):
        query = _text(query, "query", 5000)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValidationError("Invalid retrieval limit")
        if project_id is not None:
            self.get_project(project_id)

        raw_query_tokens = _WORD.findall(query.casefold())
        if not raw_query_tokens:
            return []
        query_tokens = _expand_tokens(raw_query_tokens)

        # Daftar memori dibatasi oleh scope sebelum statistik BM25 dihitung.
        records = self.store.list(
            "memory",
            project_id=project_id,
            global_only=project_id is None,
        )
        if not records:
            return []

        query_terms = set(query_tokens)
        documents = []
        document_frequency = Counter()

        def trigrams(value):
            normalized = " ".join(value.casefold().split())
            if len(normalized) < 3:
                return set()
            return {
                normalized[index:index + 3]
                for index in range(len(normalized) - 2)
            }

        query_grams = trigrams(query)

        for record in records:
            payload = record["payload"]
            text = payload["content"] + " " + payload["category"]
            tokens = _expand_tokens(_WORD.findall(text))
            frequencies = Counter(tokens)
            grams = trigrams(text)

            document_frequency.update(set(frequencies))
            documents.append({
                "record": record,
                "frequencies": frequencies,
                "length": len(tokens),
                "grams": grams,
            })

        total_documents = len(documents)
        average_length = (
            sum(document["length"] for document in documents)
            / total_documents
        ) or 1.0

        k1 = 1.5
        b = 0.75
        scored = []

        for document in documents:
            frequencies = document["frequencies"]
            length = document["length"]
            bm25 = 0.0

            for term in query_terms:
                frequency = frequencies.get(term, 0)
                if not frequency:
                    continue

                df = document_frequency[term]
                idf = math.log(
                    1.0 + (total_documents - df + 0.5) / (df + 0.5)
                )
                denominator = frequency + k1 * (
                    1.0 - b + b * length / average_length
                )
                bm25 += idf * (
                    frequency * (k1 + 1.0) / denominator
                )

            document_grams = document["grams"]
            if query_grams and document_grams:
                union = query_grams | document_grams
                trigram_score = (
                    len(query_grams & document_grams) / len(union)
                    if union else 0.0
                )
            else:
                trigram_score = 0.0

            # Normalisasi BM25 menjaga skor gabungan tetap terbatas.
            # Trigram hanya membantu jika ada kecocokan istilah BM25.
            # Ini mencegah kemiripan potongan karakter menghasilkan
            # memori yang tidak relevan.
            if bm25 <= 0 and trigram_score < 0.22:
                continue

            normalized_bm25 = bm25 / (bm25 + 1.0) if bm25 > 0 else 0.0
            score = 0.80 * normalized_bm25 + 0.20 * trigram_score

            if score > 0:
                scored.append((score, document["record"]))

        # Waktu hanya memecahkan seri; tidak mengalahkan relevansi isi.
        scored.sort(
            key=lambda item: (item[0], item[1]["updated_at"]),
            reverse=True,
        )

        return [
            {
                "memory_id": record["record_id"],
                "content": record["payload"]["content"],
                "category": record["payload"]["category"],
                "score": round(score, 4),
                "updated_at": record["updated_at"],
            }
            for score, record in scored[:limit]
        ]

    @_synchronized
    def assemble_context(self, thread_id: str | None, query: str, *, project_id: str | None=None, max_characters=12000, recent_messages=8):
        if isinstance(max_characters, bool) or not isinstance(max_characters, int) or not 500 <= max_characters <= 100000:
            raise ValidationError("max_characters must be 500..100000")
        if isinstance(recent_messages, bool) or not isinstance(recent_messages, int) or not 0 <= recent_messages <= 50:
            raise ValidationError("recent_messages must be an integer from 0 to 50")

        if thread_id is not None:
            conv = self.conversation(thread_id)
            thread = self.store.get(thread_id)
            effective_project_id = project_id if project_id is not None else thread["project_id"]
            messages = conv["messages"][-recent_messages:] if recent_messages else []
        else:
            conv = {
                "summary": None,
                "current_topics": [],
                "unresolved_questions": [],
                "questions": [],
                "decisions": [],
                "decision_records": [],
                "ledger": [],
            }
            effective_project_id = project_id
            messages = []

        if effective_project_id is not None:
            project = self.get_project(effective_project_id)
        else:
            project = None

        memories = self.retrieve(query, project_id=effective_project_id, limit=12)
        if effective_project_id is not None:
            seen_mids = {m["memory_id"] for m in memories}
            for gm in self.retrieve(query, project_id=None, limit=6):
                if gm["memory_id"] not in seen_mids:
                    memories.append(gm)
                    seen_mids.add(gm["memory_id"])
            memories = memories[:12]

        # Gabungkan tracking thread aktif + lintas sesi dalam proyek yang sama tanpa duplikasi.
        unresolved = list(conv.get("unresolved_questions", []))
        seen_questions = {item.casefold() for item in unresolved}
        for item in conv.get("questions", []):
            text = item.get("text")
            if item.get("status") == "open" and isinstance(text, str):
                if text.casefold() not in seen_questions:
                    unresolved.append(text)
                    seen_questions.add(text.casefold())
        if effective_project_id is not None:
            for item in self.store.list("question", project_id=effective_project_id):
                q_payload = item.get("payload") or {}
                text = q_payload.get("text")
                if q_payload.get("status") == "open" and isinstance(text, str):
                    if text.casefold() not in seen_questions:
                        unresolved.append(text)
                        seen_questions.add(text.casefold())
        unresolved = unresolved[-12:]

        decisions = list(conv.get("decisions", []))
        decisions.extend(
            item["text"]
            for item in conv.get("decision_records", [])
            if item.get("status") == "confirmed"
        )
        if project:
            for d in project.get("decisions", []):
                if d not in decisions:
                    decisions.append(d)

        # Hanya item aktif yang relevan untuk konteks. Jenis dan status
        # dipertahankan agar saran tidak tertukar dengan keputusan.
        active_statuses = {"OPEN", "PROPOSED", "DECIDED", "CONFIRMED"}
        continuity = []
        seen_ledger = set()
        for item in conv.get("ledger", []):
            if item.get("status") in active_statuses:
                key = (item.get("kind"), str(item.get("text", "")).casefold())
                if key not in seen_ledger:
                    seen_ledger.add(key)
                    continuity.append({
                        "kind": item["kind"],
                        "text": item["text"],
                        "status": item["status"],
                    })
        if effective_project_id is not None:
            for item in self.store.list("ledger", project_id=effective_project_id):
                lp = item.get("payload") or {}
                if lp.get("status") in active_statuses:
                    key = (lp.get("kind"), str(lp.get("text", "")).casefold())
                    if key not in seen_ledger:
                        seen_ledger.add(key)
                        continuity.append({
                            "kind": lp["kind"],
                            "text": lp["text"],
                            "status": lp["status"],
                        })
        continuity = continuity[-12:]

        tasks = project.get("pending_tasks", []) if project else []

        package = {
            "recent_messages": messages,
            "previous_summary": conv.get("summary"),
            "current_topics": list(conv.get("current_topics", [])),
            "unresolved_questions": unresolved,
            "relevant_memories": memories,
            "project_context": project,
            "confirmed_decisions": decisions,
            "pending_tasks": tasks,
            "continuity_ledger": continuity,
        }

        def size():
            try:
                return len(json.dumps(
                    package, ensure_ascii=False, separators=(",", ":")
                ))
            except (TypeError, ValueError) as exc:
                raise ValidationError("Context contains invalid data") from exc

        # Pemangkasan deterministik: materi paling baru dan memori relevan
        # dipertahankan lebih lama daripada tracking tambahan.
        while size() > max_characters and package["recent_messages"]:
            package["recent_messages"].pop(0)
        while size() > max_characters and package["relevant_memories"]:
            package["relevant_memories"].pop()
        while size() > max_characters and package["continuity_ledger"]:
            package["continuity_ledger"].pop(0)
        if size() > max_characters:
            package["project_context"] = None
        if size() > max_characters:
            package["previous_summary"] = None
        if size() > max_characters:
            package["current_topics"] = []
        if size() > max_characters:
            package["unresolved_questions"] = []
        if size() > max_characters:
            package["confirmed_decisions"] = []
            package["pending_tasks"] = []
        if size() > max_characters:
            raise ValidationError("Context metadata exceeds the configured size limit")

        return ContextPackage(
            thread_id or "",
            effective_project_id,
            tuple(package["recent_messages"]),
            package["previous_summary"],
            tuple(package["current_topics"]),
            tuple(package["unresolved_questions"]),
            tuple(package["relevant_memories"]),
            package["project_context"],
            tuple(package["confirmed_decisions"]),
            tuple(package["pending_tasks"]),
            tuple(package["continuity_ledger"]),
            size(),
        )

    @_synchronized
    def export_encrypted(self, destination): self.store.export_encrypted(destination)
    @_synchronized
    def import_encrypted(self, source, *, source_passphrase: str, authorized: bool=False):
        if authorized is not True: raise ApprovalRequiredError("Explicit authorization is required for import")
        self.store.import_encrypted(
            source, source_passphrase, record_validator=_validate_import_records
        )
    @_synchronized
    def close(self): self._pending.clear(); self.store.close()
