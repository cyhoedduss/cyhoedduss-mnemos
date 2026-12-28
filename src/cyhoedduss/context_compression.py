"""Deterministic, zero-token context compression for long chats and agent loops."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence


_WS_RE = re.compile(r"\s+")
_URL_RE = re.compile(r"https?://[^\s\)\]>\"']+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_DIGIT_RE = re.compile(r"\d")
_SIGNAL_RE = re.compile(r"(%|rp\s*\d|\$\d|usd|idr|202\d|versi|v\d+\.\d+)", re.I)


def _summarize_turn_text(text: str, max_len: int = 180) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    if len(cleaned) <= max_len:
        return cleaned
    sentence_end = re.search(r"[.!?](?:\s|$)", cleaned[:max_len])
    if sentence_end and sentence_end.end() >= 45:
        return cleaned[:sentence_end.end()].strip()
    return cleaned[:max_len - 3].rstrip() + "..."


@dataclass(frozen=True)
class CompressionResult:
    rendered: str
    original_chars: int
    compressed_chars: int
    total_messages: int
    summarized_count: int
    kept_recent_count: int

    @property
    def saved_percent(self) -> int:
        if self.original_chars <= 0 or self.compressed_chars >= self.original_chars:
            return 0
        return round(
            (self.original_chars - self.compressed_chars) * 100 / self.original_chars
        )


def compress_history_context(
    messages: Sequence[Mapping[str, Any]],
    *,
    max_chars: int = 12_000,
    keep_recent: int = 6,
) -> CompressionResult:
    """Compress older conversation turns while keeping the most recent turns intact."""
    valid = [
        {
            "role": item.get("role", "user"),
            "content": str(item.get("content", "")).strip(),
        }
        for item in messages
        if isinstance(item, Mapping) and str(item.get("content", "")).strip()
    ]
    if not valid:
        return CompressionResult("", 0, 0, 0, 0, 0)

    original_chars = sum(len(item["content"]) for item in valid)

    def _format_item(item: Mapping[str, str]) -> str:
        label = "Pengguna" if item["role"] == "user" else "Assistant"
        return f"{label}: {item['content']}"

    full_blocks = [_format_item(item) for item in valid]
    full_text = "\n\n".join(full_blocks)
    if len(full_text) <= max_chars:
        return CompressionResult(
            rendered=full_text,
            original_chars=original_chars,
            compressed_chars=len(full_text),
            total_messages=len(valid),
            summarized_count=0,
            kept_recent_count=len(valid),
        )

    keep_n = max(1, min(keep_recent, len(valid)))
    older = valid[:-keep_n]
    recent = valid[-keep_n:]

    summary_budget = max(800, int(max_chars * 0.30)) if older else 0
    summary_lines: list[str] = []
    used_summary = 0
    summarized_count = 0

    for item in older:
        label = "Pengguna" if item["role"] == "user" else "Assistant"
        gist = _summarize_turn_text(item["content"], max_len=180)
        if not gist:
            continue
        line = f"- {label}: {gist}"
        if used_summary + len(line) + 1 > summary_budget:
            break
        summary_lines.append(line)
        used_summary += len(line) + 1
        summarized_count += 1

    summary_block = ""
    if summary_lines:
        summary_block = "[Ringkasan Percakapan Awal]\n" + "\n".join(summary_lines)

    recent_budget = max(1_000, max_chars - (len(summary_block) + 2 if summary_block else 0))
    kept_blocks: list[str] = []
    used_recent = 0
    for item in reversed(recent):
        block = _format_item(item)
        if len(block) > recent_budget and not kept_blocks:
            block = block[-recent_budget:]
        if used_recent + len(block) + (2 if kept_blocks else 0) > recent_budget:
            continue
        kept_blocks.append(block)
        used_recent += len(block) + (2 if kept_blocks else 0)

    kept_blocks.reverse()
    parts = [p for p in (summary_block, *kept_blocks) if p]
    rendered = "\n\n".join(parts)

    return CompressionResult(
        rendered=rendered,
        original_chars=original_chars,
        compressed_chars=len(rendered),
        total_messages=len(valid),
        summarized_count=summarized_count,
        kept_recent_count=len(kept_blocks),
    )


def _summarize_research_result(text: str, max_len: int = 320) -> str:
    """Extract high-signal sentences (numbers/dates/URLs) for older web tool results."""
    raw = (text or "").strip()
    if not raw:
        return ""
    if len(raw) <= max_len:
        return _WS_RE.sub(" ", raw)
    urls = []
    for u in _URL_RE.findall(raw):
        u_clean = u.rstrip(".,;:")
        if u_clean not in urls:
            urls.append(u_clean)
        if len(urls) >= 3:
            break
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(raw) if len(p.strip()) >= 12]
    scored = []
    for idx, part in enumerate(parts):
        score = (2 if _DIGIT_RE.search(part) else 0) + (2 if _SIGNAL_RE.search(part) else 0) + (1 if idx == 0 else 0)
        scored.append((score, idx, _WS_RE.sub(" ", part)))
    picked, used = [], 0
    budget = max(120, max_len - (sum(len(u) + 1 for u in urls) + 10 if urls else 0))
    for _score, idx, txt in sorted(scored, key=lambda x: (-x[0], x[1])):
        short = txt[:140].rstrip() + ("..." if len(txt) > 140 else "")
        cost = len(short) + (3 if picked else 0)
        if used + cost > budget:
            continue
        picked.append((idx, short))
        used += cost
        if len(picked) >= 3:
            break
    picked.sort(key=lambda x: x[0])
    body = " | ".join(t for _, t in picked) if picked else _summarize_turn_text(raw, max_len=budget)
    return f"{body} | URL: {', '.join(urls)}" if urls else body


def compact_tool_working_message(
    original_message: str,
    tool_steps: Sequence[tuple[str, str, str]],
    *,
    max_chars: int = 24_000,
) -> str:
    """Keep the original user prompt and latest tool output intact while compacting older steps."""
    if not tool_steps:
        return original_message

    def _render_step(name: str, args_json: str, result: str, compact: bool) -> str:
        if compact:
            gist = _summarize_research_result(result, max_len=320) if name in ("web_search", "read_url") else _summarize_turn_text(result, max_len=240)
            return f"[Ringkasan tool sebelumnya: {name}({args_json}) -> {gist}]"
        return (
            f"[TOOL_CALL: {name}({args_json})]\n"
            f"[TOOL_RESULT for {name}]:\n{result}"
        )

    full_steps = [_render_step(n, a, r, compact=False) for n, a, r in tool_steps]
    candidate = (
        f"{original_message}\n\n"
        + "\n\n".join(full_steps)
        + "\n\nGunakan hasil tool di atas untuk menjawab pengguna atau panggil tool lain jika masih diperlukan."
    )
    if len(candidate) <= max_chars:
        return candidate

    compacted = [
        _render_step(n, a, r, compact=True) for n, a, r in tool_steps[:-1]
    ]
    compacted.append(_render_step(*tool_steps[-1], compact=False))
    candidate = (
        f"{original_message}\n\n"
        + "\n\n".join(compacted)
        + "\n\nGunakan hasil tool di atas untuk menjawab pengguna atau panggil tool lain jika masih diperlukan."
    )
    if len(candidate) <= max_chars:
        return candidate

    footer = "\n\nGunakan hasil tool di atas untuk menjawab pengguna atau panggil tool lain jika masih diperlukan."
    marker = "\n...[dipangkas]...\n"
    safe_orig = original_message
    max_orig = max(200, int(max_chars * 0.45)) if max_chars >= 600 else max(80, max_chars // 3)
    if len(safe_orig) > max_orig:
        if max_orig > len(marker) + 40:
            head_len = int((max_orig - len(marker)) * 0.40)
            tail_len = max_orig - len(marker) - head_len
            safe_orig = safe_orig[:head_len].rstrip() + marker + safe_orig[-tail_len:].lstrip()
        else:
            safe_orig = safe_orig[-max_orig:]
    header = f"{safe_orig}\n\n"
    older_items = list(compacted[:-1])
    latest_full = compacted[-1]
    older_budget = max(0, int(max_chars * 0.20))
    while older_items and len("\n\n".join(older_items)) > older_budget:
        older_items.pop(0)
    older_text = "\n\n".join(older_items)
    sep = 2 if older_text else 0
    available_for_latest = max_chars - len(header) - len(footer) - len(older_text) - sep
    if available_for_latest < 800 and older_items:
        older_items, older_text, sep = [], "", 0
        available_for_latest = max_chars - len(header) - len(footer)
    if available_for_latest < 200:
        hdr_cap = max(80, max_chars - len(footer) - min(len(latest_full), 200) - 4)
        header = f"{safe_orig[-hdr_cap:]}\n\n"
        available_for_latest = max(0, max_chars - len(header) - len(footer))
    latest_trimmed = latest_full[:available_for_latest]
    parts = [p for p in (older_text, latest_trimmed) if p]
    result = header + "\n\n".join(parts) + footer
    return result[:max_chars] if (max_chars >= 200 and len(result) > max_chars) else result
