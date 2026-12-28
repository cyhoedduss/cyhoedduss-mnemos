"""Built-in Termux-safe read-only tools for the Agent Tool Loop."""

from __future__ import annotations
import os

from functools import lru_cache
import re

from datetime import datetime
import asyncio
from pathlib import Path
from typing import Any

from .agent_loop import ToolRegistry, ToolSpec


_SENSITIVE_NAMES = {
    "vault.json",
    ".env",
    "id_rsa",
    "id_ed25519",
    "model_probe_cache.json",
    "model_discovery_cache.json",
}
_MAX_WORKSPACE_READ_BYTES = 2 * 1024 * 1024
_SENSITIVE_PREFIXES = (".env.",)
_SENSITIVE_SUFFIXES = (".db", ".sqlite", ".sqlite3", ".key", ".pem", ".p12", ".pfx")
_IGNORED_DIRS = {".git", "__pycache__", ".venv", ".venv-next", "venv", "node_modules", "build"}


_FORBIDDEN_WORKSPACE_ROOTS = frozenset({
    Path("/"),
    Path("/sdcard"),
    Path("/storage/emulated/0"),
})


def _default_workspace_root() -> Path:
    env_root = os.environ.get("CYHOEDDUSS_WORKSPACE_ROOT", "").strip()
    if env_root:
        return Path(env_root).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def _is_forbidden_workspace_root(root: Path) -> bool:
    try:
        resolved = root.resolve()
        home_resolved = Path.home().resolve()
    except OSError:
        return True
    if resolved == home_resolved:
        return True
    return resolved in _FORBIDDEN_WORKSPACE_ROOTS


def _is_sensitive_path(path: Path) -> bool:
    name = path.name.lower()
    if name in _SENSITIVE_NAMES:
        return True
    if any(name.startswith(prefix) for prefix in _SENSITIVE_PREFIXES):
        return True
    if any(name.endswith(suffix) for suffix in _SENSITIVE_SUFFIXES):
        return True
    return False


def _resolve_safe_path(root: Path, raw_path: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("Path tidak boleh kosong.")
    candidate = (root / raw_path.strip()).resolve()
    resolved_root = root.resolve()
    try:
        candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("Akses di luar folder kerja ditolak.") from exc
    hidden = any(part.startswith(".") for part in candidate.relative_to(resolved_root).parts)
    if hidden or _is_sensitive_path(candidate):
        raise ValueError("Akses ke file sensitif ditolak.")
    return candidate



_BASE_TOOLS = frozenset({
    "get_current_time",
    "web_search",
    "read_url",
    "memory_search",
    "history_search",
})
_STORAGE_BASIC_TOOLS = frozenset({
    "list_storage_files",
    "read_storage_file",
    "write_storage_file",
    "edit_storage_file",
    "search_storage",
})
_STORAGE_MANAGE_TOOLS = frozenset({
    "create_storage_dir",
    "move_storage_file",
    "copy_storage_file",
    "trash_storage_file",
})
_WORKSPACE_SYSTEM_TOOLS = frozenset({
    "get_system_status",
    "list_workspace_files",
    "read_workspace_file",
})
_TODO_TOOLS = frozenset({"manage_todo"})
_SKILL_DELEGATE_TOOLS = frozenset({
    "skill_view",
    "skill_propose",
    "delegate_task",
    "delegate_tasks",
})
_FILE_EXT_RE = re.compile(
    r"\.(?:txt|md|py|js|ts|json|csv|yaml|yml|toml|ini|log|html|css|sh|sql|pdf|docx|xlsx)\b",
    re.IGNORECASE,
)


@lru_cache(maxsize=256)
def _kw_pattern(word: str) -> re.Pattern[str]:
    return re.compile(rf"\b{re.escape(word)}(?:nya|ku|mu|kan|lah)?\b")


def _matches_any_kw(text: str, keywords: tuple[str, ...]) -> bool:
    for kw in keywords:
        word = kw.strip()
        if any(ch in word for ch in "/. "):
            if word in text:
                return True
        elif _kw_pattern(word).search(text):
            return True
    return False


def select_tools_for_prompt(
    user_prompt: str | None,
    *,
    deep_agent: bool = False,
) -> set[str] | None:
    """Return allowed tool names based on prompt intent, or None to keep all tools."""
    if user_prompt is None:
        return None
    text = " ".join(str(user_prompt).lower().split())
    if not text:
        return None

    allowed = set(_BASE_TOOLS)

    has_file_ext = bool(_FILE_EXT_RE.search(text))
    storage_basic_kw = (
        "file", "berkas", "simpan", "tulis", "tuliskan", "catatan", "dokumen",
        "edit", "ubah", "perbarui", "update", "storage", "arsip", "daftar",
    )
    storage_manage_kw = (
        "folder", "direktori", "mkdir", "pindah", "pindahkan", "move",
        "salin", "copy", "duplikat", "hapus", "delete", "trash", "buang",
        "bersihkan", "rename", "ganti nama", "remove", "erase", "rm ",
        "singkirkan", "rapikan",
    )
    python_kw = (
        "python", "script", "skrip", "jalankan", "eksekusi", "kode python", "pytest",
    )
    workspace_kw = (
        "sistem", "system", "status", "cpu", "ram", "memori hp", "baterai",
        "disk", "termux", "repo", "repository", "workspace", "git",
        "source code", "kode sumber", "pyproject", "readme", "src/", "tests/", ".py",
    )
    skill_delegate_kw = (
        "skill", "delegasi", "delegate", "subagent", "sub-agent",
        "paralel", "parallel", "riset mendalam", "deep research", "multi-agent",
    )
    image_kw = (
        "gambar", "foto", "ilustrasi", "logo", "poster", "desain", "banner",
        "wallpaper", "ikon", "icon", "avatar", "lukis", "lukisan", "stiker",
        "sticker", "generate image", "image gen",
    )

    if has_file_ext or _matches_any_kw(text, storage_basic_kw):
        allowed.update(_STORAGE_BASIC_TOOLS)
    if _matches_any_kw(text, storage_manage_kw):
        allowed.update(_STORAGE_MANAGE_TOOLS)
        allowed.add("list_storage_files")
        allowed.add("search_storage")
    if _matches_any_kw(text, python_kw):
        allowed.add("run_storage_python")
        allowed.update(_STORAGE_BASIC_TOOLS)
    if _matches_any_kw(text, workspace_kw):
        allowed.update(_WORKSPACE_SYSTEM_TOOLS)
    if deep_agent or _matches_any_kw(text, skill_delegate_kw):
        allowed.update(_SKILL_DELEGATE_TOOLS)
    if _matches_any_kw(text, image_kw):
        allowed.add("generate_image")
    todo_kw = ("rencana", "todo", "langkah", "bertahap", "checklist", "lanjutkan", "proyek")
    if deep_agent or _matches_any_kw(text, todo_kw):
        allowed.update(_TODO_TOOLS)

    return allowed


def build_readonly_agent_registry(
    *,
    selected_provider: str | None = None,
    selected_model: str | None = None,
    vault: Any = None,
    smart_memory: Any = None,
    history_manager: Any = None,
    permission_manager: Any = None,
    workspace_root: Path | None = None,
    sources_out: list[tuple[str, str]] | None = None,
    search_client_factory=None,
    skill_manager: Any = None,
    delegate_send_fn: Any = None,
    allow_delegate: bool = True,
    file_storage: Any = None,
    storage_access_checker: Any = None,
    request_python_exec_fn=None,
    on_tool_call=None,
    subagent_timeout_sec: float = 45.0,
    user_prompt: str | None = None,
    deep_agent: bool = False,
    allow_python_exec: bool = True,
    generated_images_out: list[str] | None = None,
    search_engine_out: list[str] | None = None,
    require_history_permission: bool = False,
    todo_state: list[dict[str, Any]] | None = None,
    provider_id: str | None = None,
    tool_cache: dict[str, str] | None = None,
    delegate_confirm_fn: Any = None,
    taint_state: Any = None,
) -> ToolRegistry:
    """Create a ToolRegistry populated with safe read-only tools."""
    registry = ToolRegistry()
    root = (workspace_root.resolve() if workspace_root is not None else _default_workspace_root())

    def _get_current_time(_args: dict[str, Any]) -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")

    def _get_system_status(_args: dict[str, Any]) -> dict[str, Any]:
        active_project = None
        if smart_memory is not None:
            try:
                proj = smart_memory.get_active_project()
                active_project = proj.name if proj is not None else None
            except Exception:
                active_project = None
        return {
            "provider": selected_provider,
            "model": selected_model,
            "vault": "TERBUKA" if getattr(vault, "is_unlocked", False) else "TERKUNCI",
            "smart_memory": "ON" if smart_memory is not None else "OFF",
            "active_project": active_project,
        }

    async def _web_search(args: dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "Query pencarian tidak boleh kosong."
        if search_client_factory is not None:
            client = search_client_factory()
        else:
            from .web_search import DuckDuckGoWebSearchClient
            client = DuckDuckGoWebSearchClient()
        context, sources = await client.search(query)
        used_eng = getattr(client, "last_engine", None)
        if search_engine_out is not None and used_eng and used_eng not in search_engine_out:
            search_engine_out.append(used_eng)
        if sources_out is not None and sources:
            sources_out.extend(sources)
        return context or "Tidak ada hasil pencarian ditemukan."

    async def _read_url(args: dict[str, Any]) -> str:
        url = str(args.get("url", "")).strip()
        if not url:
            return "URL tidak boleh kosong."
        if search_client_factory is not None:
            client = search_client_factory()
        else:
            from .web_search import DuckDuckGoWebSearchClient
            client = DuckDuckGoWebSearchClient()
        try:
            title, content = await client.fetch_page(url, max_chars=60_000)
        except TypeError:
            title, content = await client.fetch_page(url)
        if not content:
            return "Halaman tidak dapat dibaca atau diblokir oleh proteksi SSRF."
        if sources_out is not None:
            sources_out.append((title or url, url))
        query = str(args.get("query") or "").strip()
        try: offset = max(0, int(args.get("offset", 0) or 0))
        except (TypeError, ValueError): offset = 0
        try: max_chars = max(500, min(int(args.get("max_chars", 4_000) or 4_000), 12_000))
        except (TypeError, ValueError): max_chars = 4_000
        total_len = len(content)
        header = f"Judul: {title or url}\nURL: {url}\n"
        raw_limit = args.get("_output_limit")
        body_limit = max_chars
        if raw_limit is not None:
            try:
                output_limit = max(300, min(int(raw_limit), 12_000))
            except (TypeError, ValueError):
                output_limit = None
            if output_limit is not None:
                marker_reserve = 140
                body_limit = max(120, min(body_limit, output_limit - len(header) - marker_reserve))
        if query and offset == 0 and total_len > body_limit:
            q_terms = [t for t in re.split(r"\W+", query.lower()) if len(t) >= 3]
            if q_terms:
                best_pos, best_score = 0, -1
                for pos in range(0, max(1, total_len - body_limit + 1), max(120, body_limit // 2)):
                    win = content[pos:pos + body_limit].lower()
                    sc = sum(win.count(t) for t in q_terms)
                    if sc > best_score:
                        best_score, best_pos = sc, pos
                if best_score > 0:
                    offset = best_pos
        if offset >= total_len and total_len > 0:
            offset = max(0, total_len - body_limit)
        end = min(total_len, offset + body_limit)
        chunk = content[offset:end]
        if total_len > len(chunk):
            nxt = f" Panggil read_url lagi dengan offset={end} untuk membaca lanjutan." if end < total_len else ""
            return f"{header}\n{chunk}\n\n[halaman dipotong: offset={offset}..{end} dari {total_len} karakter.{nxt}]"
        return f"{header}\n{chunk}"

    def _memory_search(args: dict[str, Any]) -> Any:
        if smart_memory is None:
            return "Smart Memory sedang tidak aktif."
        if (
            permission_manager is not None
            and selected_provider
            and not permission_manager.is_allowed(selected_provider, "memory")
        ):
            return f"Izin Recall Smart Memory untuk provider '{selected_provider}' belum diaktifkan (/provider memory on)."
        query = str(args.get("query", "")).strip()
        if not query:
            return "Kata kunci pencarian memori tidak boleh kosong."
        limit = args.get("limit", 5)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 15:
            limit = 5
        active_project = None
        try:
            proj = smart_memory.get_active_project()
            active_project = proj.project_id if proj is not None else None
        except Exception:
            active_project = None
        results = smart_memory.retrieve(query, project_id=active_project, limit=limit)
        if not results:
            return "Tidak ada memori yang cocok."
        return [
            {
                "category": item.get("category"),
                "content": item.get("content"),
                "score": item.get("score"),
            }
            for item in results
        ]

    def _history_search(args: dict[str, Any]) -> Any:
        if history_manager is None or not getattr(vault, "is_unlocked", False):
            return "History tidak tersedia atau Vault masih terkunci."
        if (
            require_history_permission
            and permission_manager is not None
            and selected_provider
            and not permission_manager.is_allowed(selected_provider, "history")
        ):
            return f"Izin akses riwayat percakapan untuk provider '{selected_provider}' belum diaktifkan."
        query = str(args.get("query", "")).strip()[:200]
        if not query:
            return "Kata kunci pencarian history tidak boleh kosong."
        limit = args.get("limit", 8)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            limit = 8
        matches = history_manager.search_messages(query, limit=limit)
        if not matches:
            return "Tidak ada pesan percakapan lama yang cocok."
        return [
            {
                "session_title": m.get("session_title"),
                "role": m.get("role"),
                "content": str(m.get("content", ""))[:300],
            }
            for m in matches
        ]

    def _list_workspace_files(args: dict[str, Any]) -> Any:
        if _is_forbidden_workspace_root(root):
            return "Akses workspace ditolak: root mengarah ke folder home/sistem."
        subdir = str(args.get("subdir", ".")).strip() or "."
        target = _resolve_safe_path(root, subdir)
        if not target.is_dir():
            return "Folder tidak ditemukan."
        items: list[str] = []
        for entry in sorted(target.rglob("*")):
            if any(part in _IGNORED_DIRS for part in entry.relative_to(root).parts):
                continue
            if entry.is_dir() or _is_sensitive_path(entry):
                continue
            items.append(str(entry.relative_to(root)))
            if len(items) >= 60:
                break
        return items or ["Tidak ada file yang ditemukan."]

    def _read_workspace_file(args: dict[str, Any]) -> str:
        if _is_forbidden_workspace_root(root):
            return "Akses workspace ditolak: root mengarah ke folder home/sistem."
        raw_path = str(args.get("path", "")).strip()
        target = _resolve_safe_path(root, raw_path)
        if not target.is_file():
            return "File tidak ditemukan."
        start_line = args.get("start_line", 1)
        end_line = args.get("end_line", 120)
        if isinstance(start_line, bool) or not isinstance(start_line, int) or start_line < 1:
            start_line = 1
        if isinstance(end_line, bool) or not isinstance(end_line, int) or end_line < start_line:
            end_line = start_line + 119
        end_line = min(end_line, start_line + 199)
        try:
            if target.stat().st_size > _MAX_WORKSPACE_READ_BYTES:
                return "File terlalu besar untuk dibaca langsung (maksimal 2 MB)."
            text = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return "File bukan teks UTF-8 dan tidak dapat dibaca."
        lines = text.splitlines()
        selected = lines[start_line - 1:end_line]
        numbered = [
            f"{idx}: {line}"
            for idx, line in enumerate(selected, start=start_line)
        ]
        return "\n".join(numbered) or "(File kosong pada rentang baris tersebut.)"

    registry.register(ToolSpec(
        name="get_current_time",
        description="Mengambil waktu dan tanggal lokal perangkat saat ini.",
        parameters={"type": "object", "properties": {}},
        handler=_get_current_time,
    ))
    registry.register(ToolSpec(
        name="get_system_status",
        description="Memeriksa status provider, model, Vault, Smart Memory, dan proyek aktif.",
        parameters={"type": "object", "properties": {}},
        handler=_get_system_status,
    ))
    registry.register(ToolSpec(
        name="web_search",
        description="Mencari informasi terbaru di web menggunakan DuckDuckGo.",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        handler=_web_search,
    ))
    registry.register(ToolSpec(
        name="read_url",
        description="Membaca isi teks dari URL publik tertentu (mendukung pembacaan bertahap dengan query/offset).",
        parameters={
            "type": "object",
            "properties": {"url": {"type": "string"}, "query": {"type": "string"}, "offset": {"type": "integer"}, "max_chars": {"type": "integer"}},
            "required": ["url"],
        },
        handler=_read_url,
    ))
    registry.register(ToolSpec(
        name="memory_search",
        description="Mencari fakta atau preferensi tersimpan di Smart Memory.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["query"],
        },
        handler=_memory_search,
    ))
    registry.register(ToolSpec(
        name="history_search",
        description="Mencari pesan di riwayat percakapan lama lintas sesi.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["query"],
        },
        handler=_history_search,
    ))
    registry.register(ToolSpec(
        name="list_workspace_files",
        description="Melihat daftar file di folder kerja aktif (read-only).",
        parameters={
            "type": "object",
            "properties": {"subdir": {"type": "string"}},
        },
        handler=_list_workspace_files,
    ))
    registry.register(ToolSpec(
        name="read_workspace_file",
        description="Membaca isi baris file teks di folder kerja aktif (read-only).",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
            },
            "required": ["path"],
        },
        handler=_read_workspace_file,
    ))
    if skill_manager is not None:
        def _skill_view(args: dict[str, Any]) -> Any:
            name = str(args.get("name", "")).strip()
            if not name:
                return "Nama skill tidak boleh kosong."
            try:
                spec = skill_manager.get(name)
            except Exception as exc:
                return f"Skill tidak ditemukan: {exc}"
            return {
                "name": spec.name,
                "description": spec.description,
                "instructions": spec.body,
            }

        def _skill_propose(args: dict[str, Any]) -> str:
            name = str(args.get("name", "")).strip()
            desc = str(args.get("description", "")).strip()
            body = str(args.get("instructions", "")).strip()
            try:
                cand = skill_manager.propose(name, desc, body)
            except Exception as exc:
                return f"Usulan skill ditolak: {exc}"
            return (
                f"Usulan skill '{cand.name}' masuk antrean persetujuan "
                "(gunakan '/skill pending' dan '/skill approve NOMOR')."
            )

        registry.register(ToolSpec(
            name="skill_view",
            description="Memuat isi instruksi lengkap dari skill yang tersimpan berdasarkan nama.",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
            handler=_skill_view,
        ))
        registry.register(ToolSpec(
            name="skill_propose",
            description="Mengajukan skill baru ke antrean persetujuan pengguna (tidak langsung aktif). Buat nama dan instruksi yang umum agar bisa dipakai untuk topik lain.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "instructions": {"type": "string"},
                },
                "required": ["name", "description", "instructions"],
            },
            handler=_skill_propose,
        ))

    if allow_delegate and delegate_send_fn is not None and selected_model:
        async def _delegate_task(args: dict[str, Any]) -> str:
            task_text = str(args.get("task", "")).strip()
            if not task_text:
                return "Tugas subagent tidak boleh kosong."
            context_note = str(args.get("context", "")).strip()
            full_task = (
                f"{task_text}\n\nKonteks tambahan:\n{context_note}"
                if context_note
                else task_text
            )
            from .agent_loop import AgentLoopRunner
            from .models import ProviderRequest

            child_registry = build_readonly_agent_registry(
                selected_provider=selected_provider,
                selected_model=selected_model,
                vault=vault,
                smart_memory=smart_memory,
                history_manager=history_manager,
                permission_manager=permission_manager,
                require_history_permission=True,
                workspace_root=root,
                sources_out=sources_out,
                search_client_factory=search_client_factory,
                skill_manager=skill_manager,
                delegate_send_fn=None,
                allow_delegate=False,
                allow_python_exec=False,
                file_storage=file_storage,
                storage_access_checker=storage_access_checker,
            )
            for _name in ("write_storage_file", "edit_storage_file", "move_storage_file",
                          "copy_storage_file", "trash_storage_file", "create_storage_dir", "skill_propose"):
                child_registry._tools.pop(_name, None)
            _child_ref: dict[str, Any] = {"obj": None, "prov": provider_id}

            async def _child_send(req, _ref=_child_ref):
                r = await delegate_send_fn(req)
                rp = getattr(r, "provider", None)
                rm = getattr(r, "model", None)
                if isinstance(rp, str) and rp and rp != _ref["prov"]:
                    _ref["prov"] = rp
                    if _ref["obj"] is not None:
                        _ref["obj"].apply_provider_profile(rp, rm)
                return r

            child_runner = AgentLoopRunner(
                send_fn=_child_send,
                registry=child_registry,
                max_steps=3,
                tool_cache=tool_cache,
                taint_state=taint_state,
            )
            _child_ref["obj"] = child_runner
            child_runner.confirm_fn = delegate_confirm_fn
            child_runner.apply_provider_profile(provider_id, selected_model)
            child_req = ProviderRequest(
                message=full_task[:ProviderRequest.MAX_MESSAGE_LENGTH],
                model=selected_model,
                system_instruction=(
                    "Anda adalah subagent terisolasi. Selesaikan tugas di bawah secara ringkas dan akurat "
                    "menggunakan tool read-only yang tersedia, lalu kembalikan ringkasan finalnya saja."
                ),
            )
            try:
                resp = await asyncio.wait_for(
                    child_runner.run(child_req),
                    timeout=max(0.01, float(subagent_timeout_sec)),
                )
            except asyncio.TimeoutError:
                return f"Subagent timeout setelah {subagent_timeout_sec:g} detik."
            return resp.content

        async def _delegate_tasks(args: dict[str, Any]) -> Any:
            raw_tasks = args.get("tasks")
            if not isinstance(raw_tasks, list) or not raw_tasks:
                return "Parameter 'tasks' wajib berupa daftar minimal 1 subtugas."
            tasks = raw_tasks[:4]

            seen_targets: set[str] = set()
            for item in tasks:
                if isinstance(item, dict):
                    tf = str(item.get("target_file") or "").strip().lower()
                    if tf:
                        if tf in seen_targets:
                            return (
                                f"Konflik target_file: '{item.get('target_file')}' ditetapkan ke lebih dari satu subagent. "
                                "Gunakan target_file berbeda untuk tiap subagent."
                            )
                        seen_targets.add(tf)

            from .agent_loop import AgentLoopRunner
            from .models import ProviderRequest

            web_used = [False]
            _WRITER_KEYWORDS = (
                "penulis", "writer", "editor", "simpan", "tulis",
                "write_storage_file", "edit_storage_file", "save",
            )

            def _is_writer_task(item: Any) -> bool:
                if not isinstance(item, dict):
                    return False
                if isinstance(item.get("needs_write"), bool):
                    return item["needs_write"]
                role_l = str(item.get("role") or "").lower()
                task_l = str(item.get("task") or "").lower()
                return any(kw in role_l or kw in task_l for kw in _WRITER_KEYWORDS)

            async def _run_one(idx: int, item: Any, extra_context: str = "") -> dict[str, Any]:
                if isinstance(item, str):
                    item_dict = {"task": item}
                elif isinstance(item, dict):
                    item_dict = item
                else:
                    return {"index": idx, "ok": False, "error": "Format subtugas tidak valid."}

                role = str(item_dict.get("role") or f"subagent-{idx}").strip()
                task_text = str(item_dict.get("task") or "").strip()
                if not task_text:
                    return {"index": idx, "role": role, "ok": False, "error": "Tugas kosong."}
                context_note = str(item_dict.get("context") or "").strip()
                target_file = str(item_dict.get("target_file") or "").strip()

                parts = [task_text]
                if context_note:
                    parts.append(f"Konteks tambahan:\n{context_note}")
                if extra_context:
                    parts.append(f"Hasil riset tahap sebelumnya (gunakan data ini):\n{extra_context}")
                if target_file:
                    parts.append(f"Target file khusus Anda di storage (jangan timpa file lain): {target_file}")
                full_task = "\n\n".join(parts)

                child_registry = build_readonly_agent_registry(
                    selected_provider=selected_provider,
                    selected_model=selected_model,
                    vault=vault,
                    smart_memory=smart_memory,
                    history_manager=history_manager,
                    permission_manager=permission_manager,
                    require_history_permission=True,
                    workspace_root=root,
                    sources_out=sources_out,
                    search_client_factory=search_client_factory,
                    skill_manager=skill_manager,
                    delegate_send_fn=None,
                    allow_delegate=False,
                    allow_python_exec=False,
                    file_storage=file_storage,
                    storage_access_checker=storage_access_checker,
                    request_python_exec_fn=None,
                )
                child_hook = (
                    (lambda tool_name, tool_args, r=role: on_tool_call(f"[{r}] {tool_name}", tool_args))
                    if on_tool_call is not None
                    else None
                )
                _child_ref: dict[str, Any] = {"obj": None, "prov": provider_id}

                async def _child_send(req, _ref=_child_ref):
                    r = await delegate_send_fn(req)
                    rp = getattr(r, "provider", None)
                    rm = getattr(r, "model", None)
                    if isinstance(rp, str) and rp and rp != _ref["prov"]:
                        _ref["prov"] = rp
                        if _ref["obj"] is not None:
                            _ref["obj"].apply_provider_profile(rp, rm)
                    return r

                child_runner = AgentLoopRunner(
                    send_fn=_child_send,
                    registry=child_registry,
                    max_steps=3,
                    on_tool_call=child_hook,
                    tool_cache=tool_cache,
                    taint_state=taint_state,
                )
                _child_ref["obj"] = child_runner
                # Konteks riset web membuat aksi tulis subagent wajib dikonfirmasi.
                child_runner.initial_tainted = bool(extra_context) and web_used[0]
                child_runner.confirm_fn = delegate_confirm_fn
                child_runner.apply_provider_profile(provider_id, selected_model)
                child_req = ProviderRequest(
                    message=full_task[:ProviderRequest.MAX_MESSAGE_LENGTH],
                    model=selected_model,
                    system_instruction=(
                        f"Anda adalah subagent spesialis ({role}). Selesaikan tugas secara ringkas dan akurat "
                        "menggunakan tool yang tersedia, lalu kembalikan ringkasan finalnya saja."
                    ),
                )
                try:
                    resp = await asyncio.wait_for(
                        child_runner.run(child_req),
                        timeout=max(0.01, float(subagent_timeout_sec)),
                    )
                    web_used[0] = web_used[0] or child_runner.used_web
                    return {"index": idx, "role": role, "ok": True, "result": resp.content}
                except asyncio.TimeoutError:
                    return {
                        "index": idx,
                        "role": role,
                        "ok": False,
                        "error": f"Subagent '{role}' timeout setelah {subagent_timeout_sec:g} detik.",
                    }
                except Exception as exc:
                    return {"index": idx, "role": role, "ok": False, "error": str(exc)}

            web_used[0] = False
            indexed = list(enumerate(tasks, 1))
            stage1 = [(i, t) for i, t in indexed if not _is_writer_task(t)]
            stage2 = [(i, t) for i, t in indexed if _is_writer_task(t)]

            from .providers.profiles import get_provider_profile as _get_provider_profile
            _sem = asyncio.Semaphore(max(1, _get_provider_profile(provider_id, selected_model).max_parallel_subagents))
            async def _run_limited(idx: int, item: Any, extra_context: str = "") -> dict[str, Any]:
                async with _sem:
                    return await _run_one(idx, item, extra_context=extra_context)
            if stage1 and stage2:
                stage1_results = await asyncio.gather(*(_run_limited(i, t) for i, t in stage1), return_exceptions=False)
                shared_chunks = [f"[{r.get('role', 'riset')}]:\n{r.get('result', '')}" for r in stage1_results if r.get("ok") and r.get("result")]
                shared_ctx = "\n\n".join(shared_chunks)[:4000]
                stage2_results = await asyncio.gather(*(_run_limited(i, t, extra_context=shared_ctx) for i, t in stage2), return_exceptions=False)
                results = sorted([*stage1_results, *stage2_results], key=lambda r: r.get("index", 0))
            else:
                results = await asyncio.gather(*(_run_limited(i, t) for i, t in indexed), return_exceptions=False)
            return {"count": len(results), "results": results}

        registry.register(ToolSpec(
            name="delegate_tasks",
            description="Menjalankan hingga 4 subagent spesialis (subtugas riset berjalan paralel terlebih dahulu, lalu subagent penulis otomatis berjalan terakhir setelah menerima hasil riset).",
            parameters={
                "type": "object",
                "properties": {
                    "tasks": {
                        "type": "array",
                        "description": "Daftar subtugas paralel (maks 4).",
                        "items": {
                            "type": "object",
                            "properties": {
                                "role": {"type": "string", "description": "Peran subagent, mis. riset/coder/reviewer."},
                                "task": {"type": "string", "description": "Instruksi subtugas."},
                                "context": {"type": "string", "description": "Konteks opsional."},
                                "target_file": {"type": "string", "description": "File target khusus agar tidak bentrok."},
                                "needs_write": {"type": "boolean", "description": "Set true jika subtugas akan menulis atau menyimpan file."},
                            },
                            "required": ["task"],
                        },
                    },
                },
                "required": ["tasks"],
            },
            handler=_delegate_tasks,
        ))

        registry.register(ToolSpec(
            name="delegate_task",
            description="Menjalankan subagent terisolasi (max 3 langkah, read-only) untuk mengerjakan satu sub-tugas riset dan mengembalikan ringkasannya.",
            parameters={
                "type": "object",
                "properties": {
                    "task": {"type": "string"},
                    "context": {"type": "string"},
                },
                "required": ["task"],
            },
            handler=_delegate_task,
        ))

    if file_storage is not None:
        def _storage_allowed() -> bool:
            if storage_access_checker is None:
                return False
            try:
                return bool(storage_access_checker())
            except Exception:
                return False

        def _list_storage_files(_args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return (
                    "Izin baca storage oleh Agent belum aktif. "
                    "Aktifkan terlebih dahulu dengan perintah `/storage access on`."
                )
            entries = file_storage.list_files()
            dirs = file_storage.list_dirs()
            return {
                "storage_dir": str(file_storage.root_dir),
                "dirs": dirs,
                "count": len(entries),
                "files": [
                    {"index": i["index"], "name": i["name"], "size": i["size_human"], "kind": i["kind"]}
                    for i in entries
                ],
            }

        def _read_storage_file(args: dict[str, Any]) -> str:
            if not _storage_allowed():
                return (
                    "Izin baca storage oleh Agent belum aktif. "
                    "Aktifkan terlebih dahulu dengan perintah `/storage access on`."
                )
            target = str(args.get("name") or args.get("target") or "").strip()
            if not target:
                return "Parameter 'name' wajib diisi (nama file atau nomor urut)."
            return file_storage.read_for_agent(target)

        registry.register(ToolSpec(
            name="list_storage_files",
            description="Melihat daftar file yang tersimpan di folder storage cyhoedduss (/sdcard/Download/cyhoedduss-storage). Memerlukan izin `/storage access on`.",
            parameters={"type": "object", "properties": {}},
            handler=_list_storage_files,
        ))
        registry.register(ToolSpec(
            name="read_storage_file",
            description="Membaca isi file teks/kode/PDF atau daftar isi arsip (.zip/.tar.gz) dari folder storage cyhoedduss. Memerlukan izin `/storage access on`.",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Nama file persis atau nomor urut dari list_storage_files."}},
                "required": ["name"],
            },
            handler=_read_storage_file,
        ))

        def _write_storage_file(args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return (
                    "Izin akses storage oleh Agent belum aktif. "
                    "Aktifkan terlebih dahulu dengan perintah `/storage access on`."
                )
            name = str(args.get("name") or args.get("filename") or "").strip()
            if not name:
                return "Parameter 'name' wajib diisi."
            content = args.get("content")
            if not isinstance(content, str):
                return "Parameter 'content' wajib berupa teks."
            mode = str(args.get("mode") or "overwrite").strip().lower()
            return file_storage.write_for_agent(name, content, mode=mode)

        def _edit_storage_file(args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return (
                    "Izin akses storage oleh Agent belum aktif. "
                    "Aktifkan terlebih dahulu dengan perintah `/storage access on`."
                )
            target = str(args.get("name") or args.get("target") or "").strip()
            if not target:
                return "Parameter 'name' wajib diisi (nama file atau nomor urut)."
            old_text = args.get("old_text")
            new_text = args.get("new_text")
            if not isinstance(old_text, str) or not old_text:
                return "Parameter 'old_text' wajib diisi dan tidak boleh kosong."
            if not isinstance(new_text, str):
                return "Parameter 'new_text' wajib berupa teks."
            replace_all = bool(args.get("replace_all", False))
            try:
                return file_storage.edit_for_agent(
                    target,
                    old_text,
                    new_text,
                    replace_all=replace_all,
                )
            except Exception as exc:
                msg = str(exc)
                if "Teks target tidak ditemukan" in msg:
                    try:
                        preview = file_storage.read_for_agent(target, max_chars=2500)
                        return (
                            f"{msg} Gunakan isi persis berikut untuk memanggil "
                            f"edit_storage_file lagi (atau write_storage_file):\n\n{preview}"
                        )
                    except Exception:
                        pass
                raise

        registry.register(ToolSpec(
            name="write_storage_file",
            description="Membuat, menimpa, atau menambah isi file teks/kode di folder storage cyhoedduss (/sdcard/Download/cyhoedduss-storage). Memerlukan izin `/storage access on`.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Nama file dengan ekstensi teks/kode (misal catatan.md, script.py)."},
                    "content": {"type": "string", "description": "Isi teks UTF-8 yang akan ditulis."},
                    "mode": {"type": "string", "enum": ["create", "overwrite", "append"], "description": "Mode penulisan: create, overwrite (default), atau append."},
                },
                "required": ["name", "content"],
            },
            handler=_write_storage_file,
            requires_confirmation=True,
        ))
        registry.register(ToolSpec(
            name="edit_storage_file",
            description="Mengedit bagian teks tertentu (old_text -> new_text) pada file teks/kode yang sudah ada di folder storage cyhoedduss. Panggil read_storage_file terlebih dahulu agar old_text persis sama dengan isi file. Memerlukan izin `/storage access on`.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Nama file persis atau nomor urut dari list_storage_files."},
                    "old_text": {"type": "string", "description": "Teks lama persis yang akan diganti."},
                    "new_text": {"type": "string", "description": "Teks baru pengganti."},
                    "replace_all": {"type": "boolean", "description": "True untuk mengganti semua kemunculan old_text."},
                },
                "required": ["name", "old_text", "new_text"],
            },
            handler=_edit_storage_file,
            requires_confirmation=True,
        ))


        def _create_storage_dir(args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return "Izin storage oleh Agent belum aktif. Aktifkan dengan `/storage access on`."
            return file_storage.create_dir(str(args.get("path") or ""))

        def _move_storage_file(args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return "Izin storage oleh Agent belum aktif. Aktifkan dengan `/storage access on`."
            return file_storage.move_item(str(args.get("source") or ""), str(args.get("destination") or ""))

        def _copy_storage_file(args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return "Izin storage oleh Agent belum aktif. Aktifkan dengan `/storage access on`."
            return file_storage.copy_file(str(args.get("source") or ""), str(args.get("destination") or ""))

        def _search_storage(args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return "Izin storage oleh Agent belum aktif. Aktifkan dengan `/storage access on`."
            hits = file_storage.search_text(
                str(args.get("query") or ""),
                rel_path=str(args.get("path") or ""),
                use_regex=bool(args.get("use_regex", False)),
            )
            return {"count": len(hits), "matches": hits}

        def _trash_storage_file(args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return "Izin storage oleh Agent belum aktif. Aktifkan dengan `/storage access on`."
            return file_storage.trash_file(str(args.get("name") or args.get("target") or ""))

        registry.register(ToolSpec(
            name="create_storage_dir",
            description="Membuat subfolder baru di dalam folder storage cyhoedduss.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Path subfolder relatif, misalnya 'proyek/src'."}},
                "required": ["path"],
            },
            handler=_create_storage_dir,
            requires_confirmation=True,
        ))
        registry.register(ToolSpec(
            name="move_storage_file",
            description="Memindahkan atau mengganti nama file/folder di dalam storage cyhoedduss.",
            parameters={
                "type": "object",
                "properties": {
                    "source": {"type": "string", "description": "Path asal relatif di storage."},
                    "destination": {"type": "string", "description": "Path tujuan relatif di storage."},
                },
                "required": ["source", "destination"],
            },
            handler=_move_storage_file,
            requires_confirmation=True,
        ))
        registry.register(ToolSpec(
            name="copy_storage_file",
            description="Menyalin file di dalam storage cyhoedduss.",
            parameters={
                "type": "object",
                "properties": {
                    "source": {"type": "string", "description": "Nama/path file sumber di storage."},
                    "destination": {"type": "string", "description": "Nama/path file salinan di storage."},
                },
                "required": ["source", "destination"],
            },
            handler=_copy_storage_file,
            requires_confirmation=True,
        ))
        registry.register(ToolSpec(
            name="search_storage",
            description="Mencari teks atau potongan kode di seluruh file teks/kode dalam storage cyhoedduss.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Kata kunci atau teks yang dicari."},
                    "path": {"type": "string", "description": "Opsional: batasi pencarian ke subfolder/file tertentu."},
                    "use_regex": {"type": "boolean", "description": "Opsional: aktifkan pencocokan pola regex."},
                },
                "required": ["query"],
            },
            handler=_search_storage,
        ))
        registry.register(ToolSpec(
            name="trash_storage_file",
            description="Memindahkan file atau folder di storage ke folder sampah (.trash) dengan aman (soft-delete, bukan hapus permanen).",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Nama/path file atau nomor urut di storage."}},
                "required": ["name"],
            },
            handler=_trash_storage_file,
            requires_confirmation=True,
        ))


        def _run_storage_python(args: dict[str, Any]) -> Any:
            if not _storage_allowed():
                return "Izin storage oleh Agent belum aktif. Aktifkan dengan `/storage access on`."
            script_path = str(args.get("script_path") or args.get("name") or "").strip()
            if not script_path:
                return "Parameter 'script_path' wajib diisi."
            pending = file_storage.prepare_python_run(
                script_path,
                args=str(args.get("args") or ""),
                timeout_sec=int(args.get("timeout_sec") or 15),
            )
            if request_python_exec_fn is not None:
                request_python_exec_fn(pending)
                return (
                    f"MENUNGGU KONFIRMASI USER. Script BELUM dijalankan: jangan menyatakan sudah berjalan atau menyebut hasil sebelum ada [Hasil Eksekusi] dari sistem. Jelaskan secara singkat tujuan script "
                    f"'{pending['script']}' (backend: {pending.get('backend', 'termux-native')}, argumen: {pending['args'] or '-'}, batas waktu: {pending['timeout_sec']}s), "
                    f"tampilkan cuplikan kode berikut kepada user, lalu minta user mengetik 'ya' untuk menjalankannya.\n"
                    f"Cuplikan kode:\n{pending.get('preview', '')[:1500]}"
                )
            return "Eksekusi Python ditolak: callback konfirmasi user tidak tersedia di jalur ini."

        if allow_python_exec:
            registry.register(ToolSpec(
                name="run_storage_python",
                description="Mengajukan eksekusi script Python (.py) yang ada di folder storage cyhoedduss. Wajib menunggu user mengetik 'ya' sebelum dijalankan. Di skrip pakai path relatif biasa seperti di storage, ditulis sebagai string literal (jangan pakai inbox/); file yang dirujuk disalin otomatis dan hasil disalin ke proot_out/. Laporkan angka/isi hanya dari output sistem, jangan menebak.",
                parameters={
                    "type": "object",
                    "properties": {
                        "script_path": {"type": "string", "description": "Path relatif file .py di storage."},
                        "args": {"type": "string", "description": "Argumen CLI opsional untuk script."},
                        "timeout_sec": {"type": "integer", "description": "Batas waktu eksekusi dalam detik (1-30, default 15)."},
                    },
                    "required": ["script_path"],
                },
                handler=_run_storage_python,
            ))


    if file_storage is not None:
        async def _generate_image_tool(args: dict[str, Any]) -> Any:
            if storage_access_checker is not None and not storage_access_checker():
                return "Akses storage oleh Agent sedang OFF."
            prompt = str(args.get("prompt") or "").strip()
            name_hint = str(args.get("name") or "").strip()
            if not prompt:
                return "Parameter 'prompt' wajib diisi."
            from .image_gen import generate_and_save_image

            result = await generate_and_save_image(
                prompt,
                vault=vault,
                file_storage=file_storage,
                filename_hint=name_hint,
            )
            saved_name = result["name"]
            if generated_images_out is not None:
                generated_images_out.append(saved_name)
            return (
                f"Gambar berhasil dibuat oleh {result['provider']} dan disimpan "
                f"ke storage: {saved_name} ({result['size']} B)."
            )

        registry.register(ToolSpec(
            name="generate_image",
            description="Buat gambar baru dari deskripsi teks (menggunakan Cloudflare Workers AI atau fallback gratis AI Horde) dan simpan ke storage/generated/.",
            parameters={
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "Deskripsi detail gambar yang ingin dibuat (sebaiknya bahasa Inggris).",
                    },
                    "name": {
                        "type": "string",
                        "description": "Nama file singkat opsional (tanpa ekstensi).",
                    },
                },
                "required": ["prompt"],
            },
            handler=_generate_image_tool,
        ))

    if todo_state is not None:
        valid_statuses = {"pending", "in_progress", "done"}
        def _fmt_todo():
            done = sum(1 for i in todo_state if i.get("status") == "done")
            pend = sum(1 for i in todo_state if i.get("status") in ("pending", "in_progress"))
            return {"done": done, "pending": pend, "total": len(todo_state), "items": list(todo_state)}
        def _manage_todo(args):
            act = str(args.get("action") or "list").strip().lower()
            if act == "set":
                raw = args.get("items")
                if not isinstance(raw, list):
                    return {"error": "Parameter 'items' harus berupa list."}
                nl = []
                for idx, e in enumerate(raw, 1):
                    t, st = (e.strip(), "pending") if isinstance(e, str) else ((str(e.get("title") or "").strip(), str(e.get("status") or "pending").strip().lower()) if isinstance(e, dict) else ("", "pending"))
                    if not t: continue
                    nl.append({"id": idx, "title": t[:160], "status": st if st in valid_statuses else "pending"})
                todo_state[:] = nl
                return _fmt_todo()
            if act == "update":
                try: tid = int(args.get("id"))
                except Exception: return {"error": "Parameter 'id' harus bilangan bulat."}
                st = str(args.get("status") or "").strip().lower()
                if st and st not in valid_statuses: return {"error": "Status harus pending, in_progress, atau done."}
                for it in todo_state:
                    if it.get("id") == tid:
                        if st: it["status"] = st
                        nt = str(args.get("title") or "").strip()
                        if nt: it["title"] = nt[:160]
                        return _fmt_todo()
                return {"error": f"Langkah id={tid} tidak ditemukan."}
            return _fmt_todo()
        registry.register(ToolSpec(
            name="manage_todo",
            description="Catat dan perbarui rencana kerja (checklist langkah) untuk tugas panjang/bertahap. action: set, update, list.",
            parameters={"type": "object", "properties": {"action": {"type": "string", "enum": ["set", "update", "list"]}, "items": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "status": {"type": "string", "enum": ["pending", "in_progress", "done"]}}, "required": ["title"]}}, "id": {"type": "integer"}, "status": {"type": "string", "enum": ["pending", "in_progress", "done"]}, "title": {"type": "string"}}, "required": ["action"]},
            handler=_manage_todo,
        ))

    allowed_tools = select_tools_for_prompt(user_prompt, deep_agent=deep_agent)
    if allowed_tools is not None:
        _all_specs = dict(registry._tools)
        _unloaded_specs = {n: sp for n, sp in _all_specs.items() if n not in allowed_tools}
        registry._tools = {n: sp for n, sp in _all_specs.items() if n in allowed_tools}
        if _unloaded_specs:
            _CATEGORY_MAP = {
                "storage": set(_STORAGE_BASIC_TOOLS) | set(_STORAGE_MANAGE_TOOLS),
                "python": {"run_storage_python"},
                "delegasi": {"delegate_task", "delegate_tasks"},
                "todo": set(_TODO_TOOLS),
                "sistem": {"get_system_status", "list_workspace_files", "read_workspace_file"},
                "skill": {"skill_view", "skill_propose"},
            }
            def _muat_tool(args: dict[str, Any]) -> Any:
                kat = str(args.get("kategori") or "").strip().lower()
                if kat not in _CATEGORY_MAP:
                    return {
                        "status": "error",
                        "error": f"Kategori tidak dikenal: '{kat}'.",
                        "kategori_tersedia": sorted(k for k, ns in _CATEGORY_MAP.items() if any(n in _unloaded_specs for n in ns)),
                    }
                loaded = []
                for tname in sorted(_CATEGORY_MAP[kat]):
                    if tname in _unloaded_specs:
                        registry._tools[tname] = _unloaded_specs.pop(tname)
                        loaded.append(tname)
                remaining = sorted(k for k, ns in _CATEGORY_MAP.items() if any(n in _unloaded_specs for n in ns))
                if loaded:
                    return {
                        "status": "ok",
                        "loaded": loaded,
                        "note": "Tool di 'loaded' sekarang sudah AKTIF di daftar function calling Anda. Langsung panggil tool yang diperlukan pada langkah berikutnya.",
                        "kategori_tersedia": remaining,
                    }
                already_active = sorted(n for n in _CATEGORY_MAP[kat] if n in registry._tools)
                return {
                    "status": "already_loaded" if already_active else "empty",
                    "loaded": [],
                    "active_in_category": already_active,
                    "note": (
                        "Semua tool di kategori ini sudah aktif dan dapat langsung dipanggil."
                        if already_active
                        else "Tidak ada tool tambahan di kategori ini pada konteks/izin saat ini."
                    ),
                    "kategori_tersedia": remaining,
                }
            registry.register(ToolSpec(
                name="muat_tool",
                description="Muat kategori tool tambahan jika belum aktif (storage, python, delegasi, todo, sistem, skill).",
                parameters={"type": "object", "properties": {"kategori": {"type": "string", "enum": ["storage", "python", "delegasi", "todo", "sistem", "skill"]}}, "required": ["kategori"]},
                handler=_muat_tool,
            ))

    return registry
