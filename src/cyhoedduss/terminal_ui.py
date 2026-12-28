"""Curses-based three-zone UI for CYHOEDDUSS conversation mode."""

import curses
import os
import re
import sys
import shutil
import textwrap
import threading
import time


ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_INLINE_MD_RE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)")


class CursesConversationUI:
    """Fixed header and prompt with a scrollable conversation area."""

    SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
    COMMAND_DESCRIPTIONS = {
        "/help": "Tampilkan daftar lengkap perintah",
        "/new": "Mulai sesi percakapan baru",
        "/copy": "Salin jawaban terakhir ke clipboard",
        "/compact": "Ringkas konteks percakapan saat ini",
        "/status": "Cek status koneksi, vault & memori",
        "/providers": "Daftar semua provider AI tersedia",
        "/exit": "Keluar dari mode percakapan",
        "/ui plain": "Ganti ke tampilan terminal polos",
        "/ui curses": "Ganti ke tampilan curses interaktif",
        "/ui web": "Buka antarmuka Web Chat lokal",
        "/ui telegram": "Jalankan mode bot Telegram",
        "/agent": "Status mode Agent otonom",
        "/agent on": "Aktifkan mode Agent & tool loop",
        "/agent off": "Matikan mode Agent",
        "/agent status": "Lihat status & log aktivitas Agent",
        "/search": "Cari web cepat untuk prompt aktif",
        "/search status": "Cek status pencarian web",
        "/search off": "Matikan pencarian web",
        "/search engine": "Pilih engine (auto/duckduckgo/tavily/brave/serper)",
        "/image": "Lampirkan gambar (<nomor|last|path> [pertanyaan])",
        "/image list": "Daftar 10 gambar terbaru di storage MNEMOS",
        "/image last": "Pilih 1 gambar terbaru di storage MNEMOS",
        "/image open": "Buka gambar di HP (<nomor|last|path>)",
        "/image status": "Cek status gambar aktif",
        "/image clear": "Batalkan gambar aktif",
        "/provider list": "Daftar provider yang terkonfigurasi",
        "/provider select": "Pilih provider AI aktif",
        "/provider auth": "Atur API key / token provider",
        "/provider memory status": "Cek status memori per provider",
        "/provider memory on": "Aktifkan memori per provider",
        "/provider memory off": "Matikan memori per provider",
        "/model list": "Daftar model pada provider aktif",
        "/model select": "Pilih model AI aktif",
        "/model refresh": "Muat ulang katalog model terbaru",
        "/persona list": "Daftar persona asisten",
        "/persona select": "Aktifkan persona tertentu",
        "/persona delete": "Hapus persona kustom",
        "/persona address": "Atur sapaan panggilan Anda",
        "/project": "Info project aktif saat ini",
        "/project list": "Daftar semua project tersimpan",
        "/project select": "Masuk ke project tertentu",
        "/project create": "Buat project baru",
        "/project clear": "Keluar dari project aktif",
        "/project status": "Lihat progres tugas & keputusan",
        "/project decide": "Catat keputusan project",
        "/project task": "Tambah tugas ke project",
        "/project done": "Tandai tugas project selesai",
        "/project ask": "Catat pertanyaan terbuka project",
        "/project resolve": "Tandai pertanyaan terjawab",
        "/project delete": "Hapus project",
        "/history list": "Daftar riwayat sesi tersimpan",
        "/history show": "Tampilkan isi sesi tertentu",
        "/history continue": "Lanjutkan sesi sebelumnya",
        "/history rename": "Ubah judul sesi",
        "/history search": "Cari teks di riwayat sesi",
        "/history delete": "Hapus sesi dari riwayat",
        "/vault status": "Cek status Brankas API Key",
        "/vault init": "Inisialisasi Vault terenkripsi",
        "/vault unlock": "Buka kunci Vault",
        "/vault lock": "Kunci kembali Vault",
        "/vault list": "Daftar kunci tersimpan di Vault",
        "/vault add": "Simpan API key baru ke Vault",
        "/vault remove": "Hapus API key dari Vault",
        "/ingat": "Kelola Smart Memory",
        "/ingat daftar": "Lihat memori tersimpan",
        "/ingat edit": "Ubah isi memori tersimpan",
        "/ingat hapus": "Hapus memori tersimpan",
        "/ingat pulihkan": "Pulihkan versi memori sebelumnya",
        "/ingat on": "Aktifkan simpan otomatis memori",
        "/ingat off": "Matikan simpan otomatis memori",
        "/storage": "Info folder storage bersama",
        "/storage list": "Daftar file di cyhoedduss-storage",
        "/storage info": "Detail & kapasitas storage",
        "/storage read": "Baca isi file di storage",
        "/storage write": "Tulis file ke storage",
        "/storage access on": "Izinkan Agent mengakses storage",
        "/storage access off": "Tutup akses storage untuk Agent",
        "/storage access status": "Cek izin akses storage Agent",
        "/brankas": "Brankas File portabel (.cyenc)",
        "/brankas list": "Daftar file di brankas terenkripsi",
        "/brankas encrypt": "Enkripsi file menjadi .cyenc",
        "/brankas decrypt": "Dekripsi file .cyenc",
        "/proot": "Daftar inbox & job workspace proot",
        "/proot list": "Daftar inbox & job workspace proot",
        "/proot import": "Salin file storage ke inbox proot (<file>)",
        "/proot export": "Ekspor file job ke storage (<job_id> <file> [nama])",
        "/proot clean": "Hapus job atau inbox (<job_id|--all|--inbox>)",
        "/proot rebaseline": "Perbarui sidik ctime rootfs Debian",
        "/python": "Cek status eksekusi Python (proot)",
        "/python on": "Aktifkan eksekusi Python di proot",
        "/python off": "Matikan eksekusi Python",
        "/python status": "Lihat status eksekusi Python",
        "/skill": "Kelola skill prosedural Agent",
        "/skill list": "Daftar skill bawaan & kustom",
        "/skill show": "Lihat detail isi skill",
        "/skill use": "Aktifkan skill di sesi ini",
        "/skill create": "Buat skill baru",
        "/skill delete": "Hapus skill kustom",
        "/skill clear": "Nonaktifkan skill aktif sesi",
        "/skill pending": "Daftar usulan skill tertunda",
        "/skill approve": "Setujui usulan skill",
        "/skill reject": "Tolak usulan skill",
        "/skill nudge": "Saklar pengingat usulan skill (on/off/status)",
        "/schedule": "Kelola jadwal otomatis ke Telegram",
        "/schedule list": "Daftar jadwal aktif",
        "/schedule add": "Buat jadwal baru",
        "/schedule run": "Jalankan jadwal secara manual",
        "/schedule pause": "Jeda jadwal sementara",
        "/schedule resume": "Aktifkan kembali jadwal",
        "/schedule delete": "Hapus jadwal",
        "/schedule tick": "Jalankan semua jadwal jatuh tempo",
        "/ds-search on": "Aktifkan web search DeepSeek",
        "/ds-search off": "Matikan web search DeepSeek",
        "/ds-thinking on": "Aktifkan mode berpikir DeepSeek",
        "/ds-thinking off": "Matikan mode berpikir DeepSeek",
        "/ds-status": "Lihat status DeepSeek Web",
    }

    def __init__(
        self,
        status="OFFLINE",
        title="CYHOEDDUSS-MNEMOS",
        suggestions=None,
        vault_status="TERKUNCI",
        memory_status="OFF",
        agent_status="OFF",
        model_label="",
    ):
        self.status = status
        self.vault_status = str(vault_status)
        self.memory_status = str(memory_status)
        self.agent_status = str(agent_status)
        self.title = title
        self.model_label = str(model_label or "")
        self.lines = []
        self.line_colors = []
        self.color_pairs = {}
        self.input_buffer = ""
        self.cursor_pos = 0
        self.input_history = []
        self.history_index = None
        self._history_draft = ""
        self.scroll_offset = 0
        self._pinned_anchor_line = None
        self._pin_anim_start = None
        self._pin_anim_gen = 0
        self._last_draw_start = 0
        self.screen = None
        self.running = False
        self.suggestions = tuple(suggestions or ())
        self.suggestions_open = False
        self.suggestion_index = 0
        self._lock = threading.RLock()
        self._activity_label = ""
        self._activity_started_at = 0.0
        self._activity_frame = 0
        self._activity_stop = None
        self._activity_thread = None
        self._stream_active = False
        self._stream_target = ""
        self._stream_shown = 0
        self._stream_ending = False
        self._stream_event = threading.Event()
        self._stream_thread = None

    def set_status(self, status):
        with self._lock:
            self.status = str(status)
            if self.status in ("ONLINE", "OFFLINE"):
                self._activity_label = ""
                self._stream_active = False
            if self.screen is not None and hasattr(self.screen, "touchline"):
                try:
                    self.screen.touchline(0, 1)
                except curses.error:
                    pass
            self._draw()

    def set_vault_status(self, status):
        with self._lock:
            self.vault_status = str(status)
            self._draw()

    def set_memory_status(self, status):
        with self._lock:
            self.memory_status = str(status)
            self._draw()

    def set_agent_status(self, status):
        with self._lock:
            self.agent_status = str(status)
            self._draw()

    def set_model(self, provider=None, model=None):
        with self._lock:
            parts = [str(p).strip() for p in (provider, model) if p and str(p).strip()]
            self.model_label = " · ".join(parts)
            self._draw()

    def begin_activity(self, label="Memikirkan..."):
        with self._lock:
            self._activity_label = str(label or "Memproses...")
            self._activity_started_at = time.monotonic()
            self._activity_frame = 0
            if self._activity_thread is None or not self._activity_thread.is_alive():
                stop_ev = threading.Event()
                self._activity_stop = stop_ev
                def _tick():
                    while not stop_ev.wait(0.09):
                        with self._lock:
                            if not self._activity_label:
                                break
                            self._activity_frame = (self._activity_frame + 1) % len(self.SPINNER_FRAMES)
                            self._draw()
                t = threading.Thread(target=_tick, daemon=True, name="cyhoedduss-spinner")
                self._activity_thread = t
                t.start()
            self._draw()

    def update_activity(self, label):
        with self._lock:
            if not self._activity_label:
                self.begin_activity(label)
                return
            self._activity_label = str(label or self._activity_label)
            self._draw()

    def stop_activity(self):
        thread = None
        with self._lock:
            self._activity_label = ""
            if self._activity_stop is not None:
                self._activity_stop.set()
            thread = self._activity_thread
            self._activity_thread = None
            self._activity_stop = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.2)
        with self._lock:
            self._draw()

    def _named_attr(self, name):
        pair = self.color_pairs.get(name)
        return curses.color_pair(pair) if pair else 0

    def _color_attr(self, rgb=None):
        if not self.color_pairs or rgb is None:
            return 0

        red, green, blue = rgb
        if abs(red - green) <= 25 and abs(green - blue) <= 25:
            name = "muted" if red < 220 else "white"
        elif green >= red and green >= blue:
            name = "mint"
        elif blue >= red and blue >= green:
            name = "gold_warm"
        elif red >= blue and green >= blue:
            name = "gold_bright"
        else:
            name = "red"

        return self._named_attr(name)

    def _neutral_attr(self):
        return self._named_attr("ivory") or self._named_attr("white")

    def _extract_color(self, value):
        match = re.search(
            r"\x1b\[38;2;(\d+);(\d+);(\d+)m",
            value,
        )
        return tuple(map(int, match.groups())) if match else None

    def _init_colors(self):
        self.color_pairs = {}
        try:
            if not curses.has_colors():
                return

            curses.start_color()
            try:
                curses.use_default_colors()
            except curses.error:
                pass

            if getattr(curses, "COLORS", 8) >= 256:
                definitions = (
                    ("gold_bright", 220),
                    ("gold_warm", 172),
                    ("ivory", 252),
                    ("muted", 244),
                    ("mint", 108),
                    ("cyan", 214),
                    ("cyan_code", 222),
                    ("white", 255),
                    ("yellow", 214),
                    ("red", 167),
                )
            else:
                definitions = (
                    ("gold_bright", curses.COLOR_YELLOW),
                    ("gold_warm", curses.COLOR_YELLOW),
                    ("ivory", curses.COLOR_WHITE),
                    ("muted", curses.COLOR_WHITE),
                    ("mint", curses.COLOR_GREEN),
                    ("cyan", curses.COLOR_YELLOW),
                    ("cyan_code", curses.COLOR_CYAN),
                    ("white", curses.COLOR_WHITE),
                    ("yellow", curses.COLOR_YELLOW),
                    ("red", curses.COLOR_RED),
                )
            for pair_id, (name, color) in enumerate(definitions, 1):
                try:
                    curses.init_pair(pair_id, color, -1)
                    self.color_pairs[name] = pair_id
                except curses.error:
                    pass
        except curses.error:
            self.color_pairs = {}

    def write(self, value="", compact=False):
        """Append output, optionally without a blank separator."""
        raw = str(value)
        if not raw:
            return

        value = ANSI_ESCAPE.sub("", raw)
        if not value:
            return

        if value.startswith("❯ "):
            attr = curses.A_BOLD | (self._named_attr("gold_bright") or self._neutral_attr())
        elif value.startswith(("Waktu respons:", "Token:", "⚙")):
            attr = self._named_attr("muted") or self._neutral_attr()
        else:
            attr = self._color_attr(self._extract_color(raw)) or self._neutral_attr()

        if value.startswith("❯ ") and self.lines:
            if self.lines[-1] != "───":
                self.lines.append("───")
                self.line_colors.append(self._named_attr("gold_warm"))
        elif self.lines and self.lines[-1] and self.lines[-1] != "───" and not compact and not value.startswith("▎ "):
            self.lines.append("")
            self.line_colors.append(0)

        anchor_line = len(self.lines) if value.startswith("❯ ") else None
        parts = value.split("\n")
        for part in parts:
            self.lines.append(part)
            self.line_colors.append(attr)

        if value.startswith("❯ "):
            self.lines.append("───")
            self.line_colors.append(self._named_attr("gold_warm"))

        self._stream_active = False
        if value.startswith("❯ "):
            old_start = getattr(self, "_last_draw_start", 0)
            old_meta = getattr(self, "_last_draw_meta", None)
            self._pinned_anchor_line = anchor_line
            self.scroll_offset = 0
            self._pin_anim_gen = getattr(self, "_pin_anim_gen", 0) + 1
            gen = self._pin_anim_gen
            target_start = old_start
            if old_meta and anchor_line is not None and 0 <= anchor_line < len(self.lines):
                wrap_w = max(1, old_meta[1] - 1)
                target_start = 0
                for prev_line in self.lines[:anchor_line]:
                    target_start += len(self._wrap_line_with_kv_indent(prev_line, wrap_w))
            if old_meta and target_start > old_start:
                self._pin_anim_start = old_start
                self._draw()
                threading.Thread(
                    target=self._run_pin_slide_animation,
                    args=(gen, old_start, target_start),
                    name="curses-pin-slide",
                    daemon=True,
                ).start()
                return
            self._pin_anim_start = None
        elif value.startswith(("Waktu respons:", "Token:")) and self.scroll_offset > 0:
            self._keep_stream_top_visible_locked()
            return
        elif self.scroll_offset == 0:
            self.scroll_offset = 0
        self._draw()

    def begin_stream(self, prefix=""):
        """Start a stream with a separate provider label and neutral body."""
        with self._lock:
            self.write(prefix, compact=True)
            if prefix and self.lines:
                self.lines.append("")
                self.line_colors.append(0)
                self.scroll_offset = 0
            # Anchor at the most recent user prompt ("❯ ") so question + tool chips + "▎ gemini" stay visible
            anchor_idx = max(0, len(self.lines) - 1)
            for back_idx in range(len(self.lines) - 1, max(-1, len(self.lines) - 20), -1):
                if self.lines[back_idx].startswith("❯ "):
                    anchor_idx = back_idx
                    break
            self._stream_start_line = anchor_idx
            self._stream_active = True
            self.begin_activity("Menunggu respons...")

    def write_stream(self, chunk):
        """Append streamed response chunks to the current response line."""
        chunk = ANSI_ESCAPE.sub("", str(chunk))
        if not chunk:
            return
        with self._lock:
            if self._activity_label:
                self._activity_label = ""
                if self._activity_stop is not None:
                    self._activity_stop.set()

        if not getattr(self, "_stream_active", False):
            if self.lines and self.lines[-1]:
                self.lines.append("")
                self.line_colors.append(0)
            if not self.lines:
                self.lines.append("")
                self.line_colors.append(0)
            self._stream_active = True

        if self.screen is None:
            self._append_stream_raw(chunk)
            return

        with self._lock:
            if not hasattr(self, "_stream_event"):
                self._stream_target = ""
                self._stream_shown = 0
                self._stream_ending = False
                self._stream_event = threading.Event()
                self._stream_thread = None
            self._stream_target += chunk
            self._stream_ending = False
            self._stream_event.set()
            if self._stream_thread is None or not self._stream_thread.is_alive():
                self._stream_thread = threading.Thread(
                    target=self._run_stream_consumer,
                    name="curses-stream-consumer",
                    daemon=True,
                )
                self._stream_thread.start()

    def _run_pin_slide_animation(self, gen, start_row, target_row, duration=0.22, interval=0.016):
        """Smoothly ease viewport start upward to the newly sent user prompt."""
        t0 = time.monotonic()
        delta = target_row - start_row
        if delta <= 0:
            with self._lock:
                if gen == self._pin_anim_gen:
                    self._pin_anim_start = None
                    self._draw()
            return
        last_pos = start_row
        while True:
            elapsed = time.monotonic() - t0
            progress = min(1.0, elapsed / duration)
            eased = 1.0 - (1.0 - progress) ** 3
            pos = start_row + int(round(delta * eased))
            with self._lock:
                if (
                    not self.running
                    or gen != self._pin_anim_gen
                    or self.scroll_offset != 0
                ):
                    if gen == self._pin_anim_gen:
                        self._pin_anim_start = None
                    return
                if progress >= 1.0:
                    self._pin_anim_start = None
                    self._draw()
                    return
                if pos != last_pos:
                    self._pin_anim_start = pos
                    last_pos = pos
                    self._draw()
            time.sleep(interval)

    def _keep_stream_top_visible_locked(self):
        """Always anchor the viewport so the latest user prompt ('❯ ') stays at row 0."""
        meta = getattr(self, "_last_draw_meta", None)
        if not meta:
            return
        _h, width, _chat_top, chat_height, _total = meta
        if width < 20 or chat_height <= 0:
            return
        # Always locate the latest user prompt directly inside self.lines
        anchor_idx = getattr(self, "_stream_start_line", 0)
        for back_idx in range(len(self.lines) - 1, -1, -1):
            if self.lines[back_idx].startswith("❯ "):
                anchor_idx = back_idx
                break
        if anchor_idx < 0 or anchor_idx >= len(self.lines):
            return
        wrap_w = max(1, width - 1)
        wrapped, _ = self._wrapped_lines_and_colors(wrap_w)
        reply_wrapped = 0
        for line in self.lines[anchor_idx:]:
            reply_wrapped += len(self._wrap_line_with_kv_indent(line, wrap_w))
        if reply_wrapped > chat_height:
            self.scroll_offset = min(max(0, len(wrapped) - chat_height), reply_wrapped - chat_height)
        else:
            self.scroll_offset = 0

    def _run_stream_consumer(self):
        """Reveal _stream_target line-by-line every 105ms, keeping the reply top visible."""
        while True:
            with self._lock:
                target = self._stream_target
                shown = self._stream_shown
                ending = self._stream_ending
                nl_idx = target.find("\n", shown)
                if nl_idx != -1:
                    sub = target[shown:nl_idx + 1]
                    self._stream_shown = nl_idx + 1
                elif ending and shown < len(target):
                    sub = target[shown:]
                    self._stream_shown = len(target)
                else:
                    sub = ""
                    if ending:
                        self._stream_thread = None
                        return
                    self._stream_event.clear()

            if sub:
                self._append_stream_raw(sub, draw_after=False)
                with self._lock:
                    was_anchored = self.scroll_offset > 0
                    self._keep_stream_top_visible_locked()
                    if not (was_anchored and self.scroll_offset > 0):
                        self._draw()
                time.sleep(0.045)
            else:
                self._stream_event.wait(timeout=0.05)

    def _fast_redraw_stream_line(self, line_text, attr):
        meta = getattr(self, "_last_draw_meta", None)
        if not meta or self.screen is None:
            return False
        height, width, chat_top, chat_height, total_wrapped = meta
        if height < 5 or width < 20 or chat_height <= 0 or total_wrapped <= 0:
            return False
        if (
            self.scroll_offset != 0
            or self.suggestions_open
            or self._activity_label
            or not getattr(self, "_stream_active", False)
        ):
            return False
        try:
            cur_h, cur_w = self.screen.getmaxyx()
            if (cur_h, cur_w) != (height, width):
                return False
            y = chat_top + min(chat_height, total_wrapped) - 1
            if hasattr(self.screen, "move") and hasattr(self.screen, "clrtoeol"):
                self.screen.move(y, 0)
                self.screen.clrtoeol()
            else:
                self._safe_add(y, 0, " " * max(1, width - 1), max(1, width - 1))
            use_attr = attr or self._neutral_attr()
            self._render_markdown_line(y, line_text, width - 1, use_attr)
            gold_bright_attr = self._named_attr("gold_bright")
            cx = min(max(0, width - 2), len(line_text))
            self._safe_add(y, cx, "▌", 1, curses.A_BOLD | gold_bright_attr)
            if hasattr(self.screen, "noutrefresh"):
                self.screen.noutrefresh()
                curses.doupdate()
            else:
                self.screen.refresh()
            return True
        except curses.error:
            return False

    def _append_stream_raw(self, chunk, draw_after=True):
        with self._lock:
            if not self.lines:
                self.lines.append("")
                self.line_colors.append(0)
            parts = chunk.split("\n")
            stream_attr = self.line_colors[-1] if self.line_colors else 0
            meta = getattr(self, "_last_draw_meta", None)
            can_fast = (
                len(parts) == 1
                and meta is not None
                and self.screen is not None
                and self.scroll_offset == 0
                and not self.suggestions_open
                and not self._activity_label
                and getattr(self, "_stream_active", False)
            )
            old_wrap_count = 0
            wrap_w = 0
            if can_fast:
                wrap_w = max(1, meta[1] - 1)
                old_wrap_count = len(self._wrap_line_with_kv_indent(self.lines[-1], wrap_w))
            self.lines[-1] += parts[0]
            if can_fast:
                new_wrapped = self._wrap_line_with_kv_indent(self.lines[-1], wrap_w)
                if len(new_wrapped) == old_wrap_count and new_wrapped:
                    if self._fast_redraw_stream_line(new_wrapped[-1], stream_attr):
                        return
            for part in parts[1:]:
                self.lines.append(part)
                self.line_colors.append(stream_attr)
            if draw_after:
                self._draw()

    def finish_stream(self):
        """Drain any buffered stream text smoothly, then finalize the block."""
        with self._lock:
            self._stream_ending = True
            ev = getattr(self, "_stream_event", None)
            if ev is not None:
                ev.set()
            thread = getattr(self, "_stream_thread", None)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=8.0)
        with self._lock:
            target = getattr(self, "_stream_target", "")
            shown = getattr(self, "_stream_shown", 0)
            if shown < len(target):
                leftover = target[shown:]
                self._stream_shown = len(target)
            else:
                leftover = ""
        if leftover:
            self._append_stream_raw(leftover)
        with self._lock:
            self._stream_target = ""
            self._stream_shown = 0
            self._stream_ending = False
            self._stream_thread = None
            self._stream_active = False
        self.stop_activity()

    @staticmethod
    def _stream_ease_out_step(remaining: int) -> int:
        if remaining > 80:
            return max(1, (remaining + 7) // 8)
        if remaining >= 31:
            return 4
        if remaining >= 13:
            return 2
        return 1

    def stream_text_smooth(self, text, prefix="", chunk_size=3, delay_sec=0.018):
        """Stream complete text smoothly via the Producer-Consumer ease-out buffer."""
        del chunk_size, delay_sec
        raw = str(text or "")
        self.begin_stream(prefix)
        try:
            if raw:
                self.write_stream(raw)
        finally:
            self.finish_stream()
            self._draw()

    @staticmethod
    def _wrap_line_with_kv_indent(line: str, width: int) -> list[str]:
        if not line:
            return [""]
        safe_width = max(1, width)
        m = re.match(r"^(\s*[A-Za-z][A-Za-z0-9 /_().-]{1,42}:\s+)(?!//)(.+)$", line)
        subsequent = ""
        if m and len(m.group(1)) < safe_width - 8:
            subsequent = " " * len(m.group(1))
        raw_lines = textwrap.wrap(
            line,
            width=safe_width,
            subsequent_indent=subsequent,
            replace_whitespace=True,
            drop_whitespace=True,
            break_long_words=False,
            break_on_hyphens=False,
        ) or [""]
        out: list[str] = []
        for row in raw_lines:
            if len(row) <= safe_width:
                out.append(row)
            else:
                out.extend(row[i : i + safe_width] for i in range(0, len(row), safe_width))
        return out or [""]

    def _wrapped_lines_and_colors(self, width):
        lines_out = []
        attrs_out = []
        for index, line in enumerate(self.lines):
            attr = self.line_colors[index] if index < len(self.line_colors) else 0
            wrapped = self._wrap_line_with_kv_indent(line, width)
            lines_out.extend(wrapped)
            attrs_out.extend([attr] * len(wrapped))
        return lines_out, attrs_out

    def _wrapped_lines(self, width):
        lines_out, _ = self._wrapped_lines_and_colors(width)
        return lines_out

    def _wrapped_colors(self, width):
        _, attrs_out = self._wrapped_lines_and_colors(width)
        return attrs_out

    def _max_scroll_offset(self, width, chat_height):
        total = len(self._wrapped_lines(width))
        return max(0, total - chat_height)

    @staticmethod
    def _parse_markdown_spans(line: str, in_code_block: bool = False) -> list[tuple[str, str]]:
        """Parse inline **bold**, `code`, and leading list/heading tokens."""
        stripped = line.lstrip()
        if in_code_block or stripped.startswith("```"):
            return [(line, "code")]
        indent = line[:len(line) - len(stripped)]
        if stripped.startswith(("# ", "## ", "### ")):
            heading_text = stripped.lstrip("#").strip()
            return [(indent + heading_text, "heading")] if heading_text else [(line, "text")]

        spans: list[tuple[str, str]] = []
        if indent:
            spans.append((indent, "text"))

        num_match = re.match(r"^(\[\d+\]\s+|\d+\.\s+|-\s+|\*\s+)(.*)$", stripped)
        rest = stripped
        if num_match:
            spans.append((num_match.group(1), "bullet"))
            rest = num_match.group(2)
        else:
            kv_match = re.match(r"^([A-Za-z][A-Za-z0-9 /_().-]{1,42}:)(?!//)(?=\s|$)(.*)$", rest)
            if kv_match:
                spans.append((kv_match.group(1), "bullet"))
                rest = kv_match.group(2)

        pos = 0
        for m in _INLINE_MD_RE.finditer(rest):
            if m.start() > pos:
                spans.append((rest[pos:m.start()], "text"))
            tok = m.group(0)
            if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
                spans.append((tok[2:-2], "bold"))
            elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
                spans.append((tok[1:-1], "italic"))
            elif tok.startswith("`") and tok.endswith("`") and len(tok) > 2:
                spans.append((tok[1:-1], "code"))
            else:
                spans.append((tok, "text"))
            pos = m.end()
        if pos < len(rest):
            spans.append((rest[pos:], "text"))
        return spans or [(line, "text")]

    def _render_markdown_line(self, y: int, line: str, max_width: int, base_attr: int, in_code_block: bool = False) -> None:
        gold_bright_attr = self._named_attr("gold_bright")
        code_attr = self._named_attr("cyan_code") or gold_bright_attr
        bold_attr = curses.A_BOLD | (self._named_attr("white") or base_attr)
        x = 0
        for text_part, kind in self._parse_markdown_spans(line, in_code_block=in_code_block):
            if x >= max_width:
                break
            avail = max_width - x
            seg = text_part[:avail]
            if kind == "heading":
                attr = curses.A_BOLD | gold_bright_attr
            elif kind == "bullet":
                attr = curses.A_BOLD | gold_bright_attr
            elif kind == "bold":
                attr = bold_attr
            elif kind == "italic":
                attr = getattr(curses, "A_ITALIC", 0) | (self._named_attr("ivory") or base_attr)
            elif kind == "code":
                attr = code_attr
            else:
                attr = base_attr
            self._safe_add(y, x, seg, avail, attr)
            x += len(seg)

    @staticmethod
    def _wrap_input_lines(text: str, width: int, prompt_label: str = "❯ ") -> list[str]:
        indent = " " * len(prompt_label)
        result: list[str] = []
        for idx, para in enumerate(text.split("\n")):
            first_indent = prompt_label if idx == 0 else indent
            if not para:
                result.append(first_indent)
                continue
            wrapped = textwrap.wrap(
                para,
                width=width,
                initial_indent=first_indent,
                subsequent_indent=indent,
                replace_whitespace=False,
                drop_whitespace=False,
                break_long_words=True,
                break_on_hyphens=False,
            )
            result.extend(wrapped or [first_indent])
        return result or [prompt_label]

    def _safe_add(self, y, x, value, width, attr=0):
        if width <= 0:
            return

        try:
            self.screen.addnstr(y, x, str(value), width, attr)
        except curses.error:
            pass

    def _filtered_suggestions(self):
        """Filter registered command paths using the current input."""
        if not self.input_buffer.startswith("/"):
            return []
        prefix = self.input_buffer.casefold()
        return [
            item for item in self.suggestions
            if item.casefold().startswith(prefix)
        ]

    def _sync_real_terminal_size(self):
        if self.screen is None:
            return
        try:
            real = None
            for stream in (sys.stdout, sys.stdin, sys.stderr):
                try:
                    real = os.get_terminal_size(stream.fileno())
                    break
                except (OSError, ValueError, AttributeError):
                    continue
            if real is None:
                real = shutil.get_terminal_size(fallback=(0, 0))
            if real.lines < 5 or real.columns < 20:
                return
            cur_h, cur_w = self.screen.getmaxyx()
            if (cur_h, cur_w) == (real.lines, real.columns):
                return
            if hasattr(curses, "resizeterm"):
                curses.resizeterm(real.lines, real.columns)
            elif hasattr(curses, "update_lines_cols"):
                curses.update_lines_cols()
            self._last_draw_meta = None
            self._pin_anim_start = None
            self._pin_anim_gen = getattr(self, "_pin_anim_gen", 0) + 1
            try:
                self.screen.clear()
            except curses.error:
                pass
        except (curses.error, OSError, ValueError):
            pass

    def _handle_resize(self):
        """Sync terminal dimensions and force a full curses redraw."""
        self._sync_real_terminal_size()
        if hasattr(curses, "update_lines_cols"):
            try:
                curses.update_lines_cols()
            except curses.error:
                pass
        self._last_draw_meta = None
        if self.screen is not None:
            try:
                if hasattr(self.screen, "clearok"):
                    self.screen.clearok(True)
                if hasattr(self.screen, "redrawwin"):
                    self.screen.redrawwin()
                self.screen.clear()
            except curses.error:
                pass
        self._draw()

    def _draw(self):
        if self.screen is None:
            return

        try:
            if getattr(sys.stdout, "isatty", lambda: False)():
                self._sync_real_terminal_size()
            height, width = self.screen.getmaxyx()

            if height < 5 or width < 20:
                self.screen.erase()
                self._safe_add(
                    0, 0, "Perbesar terminal agar UI dapat ditampilkan.",
                    max(1, width - 1),
                )
                self.screen.refresh()
                return

            self.screen.erase()

            title = self.title
            if self._activity_label:
                spinner_char = self.SPINNER_FRAMES[self._activity_frame % len(self.SPINNER_FRAMES)]
                header_status = f"{spinner_char} THINKING"
                status_color = "cyan_code"
            elif getattr(self, "_stream_active", False):
                header_status = "◉ STREAMING"
                status_color = "mint"
            else:
                header_status = "● " + self.status
                status_color = (
                    "mint" if self.status == "ONLINE"
                    else "cyan" if self.status == "CHECKING"
                    else "red"
                )
            status = header_status
            gap = max(1, width - len(title) - len(status) - 1)
            gold_bright_attr = self._named_attr("gold_bright")
            gold_warm_attr = self._named_attr("gold_warm") or gold_bright_attr
            self._safe_add(
                0, 0, title, len(title),
                curses.A_BOLD | gold_bright_attr,
            )
            self._safe_add(0, len(title), " " * gap, gap)

            status_pair = self.color_pairs.get(status_color)
            status_attr = (
                curses.A_BOLD | curses.color_pair(status_pair)
                if status_pair else curses.A_BOLD
            )
            self._safe_add(
                0, len(title) + gap, status,
                max(1, width - len(title) - gap - 1), status_attr,
            )
            model_line = (
                f"Model: {self.model_label}"
                if getattr(self, "model_label", "")
                else "Intelligent & Secure AI Provider Gateway"
            )
            self._safe_add(
                1, 0, model_line,
                width - 1, gold_warm_attr,
            )

            red_pair = self.color_pairs.get("red")
            red_attr = curses.color_pair(red_pair) if red_pair else 0
            mint_attr = self._named_attr("mint")
            label_attr = gold_warm_attr
            if width >= 46:
                status_segments = (
                    ("Vault: ", label_attr),
                    (
                        self.vault_status,
                        mint_attr if self.vault_status == "TERBUKA" else red_attr,
                    ),
                    (" | Mem: ", label_attr),
                    (
                        self.memory_status,
                        mint_attr if self.memory_status == "ON" else red_attr,
                    ),
                    (" | Agent: ", label_attr),
                    (
                        self.agent_status,
                        mint_attr if self.agent_status == "ON" else red_attr,
                    ),
                )
            else:
                status_segments = (
                    ("V:", label_attr),
                    (self.vault_status[:4], mint_attr if self.vault_status == "TERBUKA" else red_attr),
                    (" M:", label_attr),
                    (self.memory_status, mint_attr if self.memory_status == "ON" else red_attr),
                    (" A:", label_attr),
                    (self.agent_status, mint_attr if self.agent_status == "ON" else red_attr),
                )
            status_x = 0
            for segment, attr in status_segments:
                available = max(0, width - 1 - status_x)
                if not available:
                    break
                visible = segment[:available]
                self._safe_add(2, status_x, visible, len(visible), attr)
                status_x += len(visible)

            self._safe_add(
                3, 0, "─" * (width - 1), width - 1,
                gold_warm_attr,
            )
            emblem = " ✦ ◈ ✦ "
            if width - 1 > len(emblem) + 4:
                ex = (width - 1 - len(emblem)) // 2
                self._safe_add(3, ex, emblem, len(emblem), curses.A_BOLD | gold_bright_attr)

            input_width = width - 1
            prompt_label = "❯ "
            prompt_indent = " " * len(prompt_label)

            input_lines = (
                self._wrap_input_lines(self.input_buffer, input_width, prompt_label)
                if self.input_buffer else [prompt_label]
            )

            max_prompt_lines = max(1, height - 4)
            visible_input = input_lines[-max_prompt_lines:]
            prompt_top = height - len(visible_input)
            separator_y = prompt_top - 1

            chat_top = 4
            filtered_suggestions = (
                self._filtered_suggestions()
                if self.suggestions_open else []
            )
            panel_count = min(
                8, len(filtered_suggestions), max(0, separator_y - 3)
            )
            panel_top = separator_y - panel_count
            chat_bottom = panel_top - 1 if panel_count else separator_y - 1
            chat_height = max(0, chat_bottom - chat_top + 1)

            if chat_height:
                wrapped, all_attrs = self._wrapped_lines_and_colors(width - 1)
                max_offset = max(0, len(wrapped) - chat_height)
                self.scroll_offset = min(
                    max(0, self.scroll_offset), max_offset
                )
                anim_start = getattr(self, "_pin_anim_start", None)
                pinned_idx = getattr(self, "_pinned_anchor_line", None)
                if anim_start is not None and self.scroll_offset == 0:
                    start = min(max(0, int(anim_start)), len(wrapped))
                    end = min(len(wrapped), start + chat_height)
                elif (
                    pinned_idx is not None
                    and 0 <= pinned_idx < len(self.lines)
                    and self.scroll_offset == 0
                ):
                    wrap_w = max(1, width - 1)
                    anchor_wrapped_start = 0
                    for prev_line in self.lines[:pinned_idx]:
                        anchor_wrapped_start += len(self._wrap_line_with_kv_indent(prev_line, wrap_w))
                    start = min(anchor_wrapped_start, len(wrapped))
                    end = min(len(wrapped), start + chat_height)
                else:
                    end = len(wrapped) - self.scroll_offset
                    start = max(0, end - chat_height)
                self._last_draw_start = start
                visible = wrapped[start:end]
                self._last_draw_meta = (height, width, chat_top, chat_height, len(wrapped))

                _in_code = False
                _code_flags = []
                for _wline in wrapped[:end]:
                    if _wline.lstrip().startswith("```"):
                        _code_flags.append(True)
                        _in_code = not _in_code
                    else:
                        _code_flags.append(_in_code)
                visible_code_flags = _code_flags[start:end]
                visible_attrs = all_attrs[start:end]
                for index, line in enumerate(visible):
                    attr = (
                        visible_attrs[index]
                        if index < len(visible_attrs) else 0
                    )
                    if not attr:
                        attr = self._neutral_attr()

                    y = chat_top + index
                    if line.strip() == "───":
                        div_attr = getattr(curses, "A_DIM", 0) | gold_warm_attr
                        self._safe_add(y, 0, "─" * (width - 1), width - 1, div_attr)
                    elif line.startswith("❯ ") or attr == (curses.A_BOLD | gold_bright_attr):
                        user_attr = curses.A_BOLD | gold_bright_attr
                        self._safe_add(y, 0, line, width - 1, user_attr)
                    elif line.startswith("▎ "):
                        model_attr = curses.A_BOLD | (self._named_attr("mint") or gold_bright_attr)
                        self._safe_add(y, 0, line, width - 1, model_attr)
                    else:
                        self._render_markdown_line(
                            y,
                            line,
                            width - 1,
                            attr,
                            in_code_block=(
                                visible_code_flags[index]
                                if index < len(visible_code_flags)
                                else False
                            ),
                        )

                if (
                    getattr(self, "_stream_active", False)
                    and self.scroll_offset == 0
                    and not self._activity_label
                    and visible
                ):
                    last_line = visible[-1]
                    cy = chat_top + len(visible) - 1
                    cx = min(max(0, width - 2), len(last_line))
                    self._safe_add(cy, cx, "▌", 1, curses.A_BOLD | gold_bright_attr)

            if panel_count:
                selected = self.suggestion_index % len(filtered_suggestions)
                first = max(
                    0,
                    min(
                        selected - panel_count + 1,
                        len(filtered_suggestions) - panel_count,
                    ),
                )
                max_cmd = max(len(filtered_suggestions[first + r]) for r in range(panel_count))
                cmd_col = min(24, max(14, max_cmd + 4))
                desc_attr_normal = self._named_attr("ivory") or self._named_attr("white")
                for row in range(panel_count):
                    item_index = first + row
                    item = filtered_suggestions[item_index]
                    marker = "❯ " if item_index == selected else "  "
                    is_sel = item_index == selected
                    attr = (
                        curses.A_REVERSE | curses.A_BOLD
                        if is_sel else curses.A_BOLD | gold_bright_attr
                    )
                    desc = self.COMMAND_DESCRIPTIONS.get(item, "")
                    left_text = (marker + item).ljust(cmd_col)[:cmd_col]
                    row_y = panel_top + row
                    self._safe_add(row_y, 0, left_text, cmd_col, attr)
                    if width - 1 > cmd_col:
                        avail_desc = width - 1 - cmd_col
                        desc_full = f"│ {desc}" if desc else ""
                        desc_vis = desc_full[:avail_desc].ljust(avail_desc) if is_sel else desc_full[:avail_desc]
                        desc_attr = (curses.A_REVERSE | curses.A_BOLD if is_sel else desc_attr_normal)
                        self._safe_add(row_y, cmd_col, desc_vis, avail_desc, desc_attr)

            self._safe_add(
                separator_y, 0, "─" * (width - 1), width - 1,
                gold_warm_attr,
            )
            if self._activity_label:
                sp = self.SPINNER_FRAMES[self._activity_frame % len(self.SPINNER_FRAMES)]
                elapsed = max(0.0, time.monotonic() - self._activity_started_at)
                act_text = f" {sp} {self._activity_label} ({elapsed:.1f}s) "
                act_attr = curses.A_BOLD | (self._named_attr("cyan_code") or gold_bright_attr)
                self._safe_add(separator_y, 0, act_text, width - 1, act_attr)
            elif not self.input_buffer and width >= 40:
                hint = (
                    " / menu · Alt+Enter baris baru · Ctrl+U hapus "
                    if width >= 50
                    else " / perintah · Alt+Enter baris baru "
                )
                self._safe_add(separator_y, 0, hint, width - 1, self._named_attr("muted"))
            if self.scroll_offset > 0:
                badge = f" [↑ {self.scroll_offset} baris | END] "
                bx = max(0, width - 1 - len(badge))
                self._safe_add(separator_y, bx, badge, width - 1 - bx, curses.A_BOLD | gold_bright_attr)

            header_gold_attr = curses.A_BOLD | (
                gold_bright_attr or gold_warm_attr or self._neutral_attr()
            )
            for index, line in enumerate(visible_input):
                y = prompt_top + index
                self._safe_add(
                    y, 0, line.ljust(max(0, width - 1)), width - 1, header_gold_attr
                )
                if index == 0:
                    self._safe_add(y, 0, "❯ ", 2, header_gold_attr)

            self.cursor_pos = max(0, min(self.cursor_pos, len(self.input_buffer)))
            if self.cursor_pos == len(self.input_buffer):
                cursor_y = height - 1
                cursor_x = min(width - 1, len(visible_input[-1]))
            else:
                prefix_text = self.input_buffer[:self.cursor_pos]
                prefix_lines = (
                    self._wrap_input_lines(prefix_text, input_width, prompt_label)
                    if prefix_text else [prompt_label]
                )
                hidden_top = max(0, len(input_lines) - max_prompt_lines)
                rel_y = max(0, len(prefix_lines) - 1 - hidden_top)
                cursor_y = min(height - 1, prompt_top + rel_y)
                cursor_x = min(width - 1, len(prefix_lines[-1]))
            try:
                self.screen.move(cursor_y, cursor_x)
            except curses.error:
                pass

            if hasattr(self.screen, "noutrefresh"):
                self.screen.noutrefresh()
                curses.doupdate()
            else:
                self.screen.refresh()

        except curses.error:
            pass

    def _read_escape_sequence(self):
        """Read an ANSI escape sequence after its initial ESC character."""
        sequence = ""
        set_timeout = getattr(self.screen, "timeout", None)
        if not callable(set_timeout):
            return sequence
        set_timeout(500)
        try:
            while len(sequence) < 16:
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    break
                if not isinstance(key, str):
                    break
                sequence += key
                if len(sequence) == 1 and sequence in ("\n", "\r"):
                    break
                if len(sequence) > 1 and 0x40 <= ord(sequence[-1]) <= 0x7E:
                    break
        finally:
            if callable(set_timeout):
                set_timeout(-1)
        return sequence

    def _read_bracketed_paste(self):
        """Read a bracketed paste without treating pasted newlines as Enter."""
        end_marker = "\x1b[201~"
        output = []
        pending = ""

        self.screen.timeout(2000)
        try:
            while self.running:
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    # Stop safely if the paste terminator never arrives.
                    break

                if key == curses.KEY_RESIZE:
                    self._handle_resize()
                    continue
                if not isinstance(key, str):
                    continue

                pending += key
                if pending.endswith(end_marker):
                    pending = pending[:-len(end_marker)]
                    output.append(pending)
                    pending = ""
                    break

                # Keep only a possible terminator prefix in pending.
                while pending and not end_marker.startswith(pending):
                    output.append(pending[0])
                    pending = pending[1:]
        finally:
            self.screen.timeout(-1)

        if pending:
            output.append(pending)

        value = "".join(output)
        value = value.replace("\r\n", "\n").replace("\r", "\n")
        value = "".join(
            char for char in value
            if char in ("\n", "\t") or char.isprintable()
        )
        pos = max(0, min(self.cursor_pos, len(self.input_buffer)))
        self.input_buffer = self.input_buffer[:pos] + value + self.input_buffer[pos:]
        self.cursor_pos = pos + len(value)
        self.suggestions_open = self.input_buffer.startswith("/")
        self.suggestion_index = 0

    def _read_input(self):
        self.input_buffer = ""
        self.suggestions_open = False
        self.suggestion_index = 0
        self._draw()

        while self.running:
            try:
                key = self.screen.get_wch()
            except curses.error:
                continue

            if key == curses.KEY_RESIZE:
                self._handle_resize()
                continue

            if key == "\x1b":
                sequence = self._read_escape_sequence()

                if sequence in ("\n", "\r"):
                    pos = max(0, min(self.cursor_pos, len(self.input_buffer)))
                    self.input_buffer = (
                        self.input_buffer[:pos] + "\n" + self.input_buffer[pos:]
                    )
                    self.cursor_pos = pos + 1
                    self.history_index = None
                    self.suggestions_open = False
                    self._draw()
                    continue

                if sequence == "[200~":
                    self._read_bracketed_paste()
                    self._draw()
                    continue

                key_map = {
                    "[A": curses.KEY_UP,
                    "OA": curses.KEY_UP,
                    "[B": curses.KEY_DOWN,
                    "OB": curses.KEY_DOWN,
                    "[C": curses.KEY_RIGHT,
                    "OC": curses.KEY_RIGHT,
                    "[D": curses.KEY_LEFT,
                    "OD": curses.KEY_LEFT,
                    "[5~": curses.KEY_PPAGE,
                    "[6~": curses.KEY_NPAGE,
                    "[H": curses.KEY_HOME,
                    "[1~": curses.KEY_HOME,
                    "OH": curses.KEY_HOME,
                    "[F": curses.KEY_END,
                    "[4~": curses.KEY_END,
                    "OF": curses.KEY_END,
                }

                if sequence:
                    key = key_map.get(sequence)
                    if key is None:
                        continue
                else:
                    if self.suggestions_open:
                        self.suggestions_open = False
                        self._draw()
                        continue
                    return None

            if key in ("\n", "\r", curses.KEY_ENTER):
                filtered = (
                    self._filtered_suggestions()
                    if self.suggestions_open else []
                )
                if filtered:
                    selected = self.suggestion_index % len(filtered)
                    self.input_buffer = filtered[selected]
                    self.cursor_pos = len(self.input_buffer)
                    self.suggestions_open = False
                    self._draw()
                    continue

                value = self.input_buffer
                if value.strip() and (not self.input_history or self.input_history[-1] != value):
                    self.input_history.append(value)
                self.history_index = None
                self._history_draft = ""
                self.input_buffer = ""
                self.cursor_pos = 0
                self.suggestions_open = False
                self.write(
                    "\x1b[38;2;240;198;106m❯ \x1b[0m"
                    + value
                )
                return value

            if key in ("\x10", "\x0e"):  # Ctrl+P / Ctrl+N riwayat prompt
                if self.input_history:
                    if key == "\x10":
                        if self.history_index is None:
                            self._history_draft = self.input_buffer
                            self.history_index = len(self.input_history) - 1
                        elif self.history_index > 0:
                            self.history_index -= 1
                        self.input_buffer = self.input_history[self.history_index]
                    else:
                        if self.history_index is not None:
                            if self.history_index < len(self.input_history) - 1:
                                self.history_index += 1
                                self.input_buffer = self.input_history[self.history_index]
                            else:
                                self.history_index = None
                                self.input_buffer = self._history_draft
                    self.cursor_pos = len(self.input_buffer)
                    self.suggestions_open = False
                    self._draw()
                continue

            if key == "\x15":  # Ctrl+U
                self.input_buffer = ""
                self.cursor_pos = 0
                self.history_index = None
                self.suggestions_open = False
                self._draw()
                continue

            if key == curses.KEY_LEFT:
                if self.cursor_pos > 0:
                    self.cursor_pos -= 1
                    self._draw()
                continue

            if key == curses.KEY_RIGHT:
                if self.cursor_pos < len(self.input_buffer):
                    self.cursor_pos += 1
                    self._draw()
                continue

            if key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
                if self.cursor_pos > 0:
                    self.input_buffer = (
                        self.input_buffer[:self.cursor_pos - 1]
                        + self.input_buffer[self.cursor_pos:]
                    )
                    self.cursor_pos -= 1
                self.suggestions_open = self.input_buffer.startswith("/")
                self.suggestion_index = 0
                self._draw()
                continue

            if key in (curses.KEY_UP, curses.KEY_DOWN):
                filtered = (
                    self._filtered_suggestions()
                    if self.suggestions_open else []
                )
                if filtered:
                    if key == curses.KEY_UP:
                        self.suggestion_index = (
                            self.suggestion_index - 1
                        ) % len(filtered)
                    else:
                        self.suggestion_index = (
                            self.suggestion_index + 1
                        ) % len(filtered)
                    self._draw()
                    continue

                if key == curses.KEY_UP:
                    height, width = self.screen.getmaxyx()
                    maximum = self._max_scroll_offset(
                        max(1, width - 1), max(1, height - 4)
                    )
                    self.scroll_offset = min(maximum, self.scroll_offset + 5)
                else:
                    self.scroll_offset = max(0, self.scroll_offset - 5)
                self._draw()
                continue

            if key == curses.KEY_PPAGE:
                height, width = self.screen.getmaxyx()
                maximum = self._max_scroll_offset(
                    max(1, width - 1), max(1, height - 4)
                )
                self.scroll_offset = min(maximum, self.scroll_offset + 5)
                self._draw()
                continue

            if key == curses.KEY_NPAGE:
                self.scroll_offset = max(0, self.scroll_offset - 5)
                self._draw()
                continue

            if key == curses.KEY_HOME:
                height, width = self.screen.getmaxyx()
                self.scroll_offset = self._max_scroll_offset(
                    max(1, width - 1), max(1, height - 4)
                )
                self._draw()
                continue

            if key == curses.KEY_END:
                self.scroll_offset = 0
                self._draw()
                continue


            if isinstance(key, str) and key.isprintable():
                pos = max(0, min(self.cursor_pos, len(self.input_buffer)))
                self.input_buffer = (
                    self.input_buffer[:pos] + key + self.input_buffer[pos:]
                )
                self.cursor_pos = pos + 1
                self.history_index = None
                self.suggestions_open = self.input_buffer.startswith("/")
                self.suggestion_index = 0
                self._draw()

        return None

    def wait_for_enter(self, prompt="Tekan Enter untuk kembali ke percakapan..."):
        """Keep command output visible until Enter or Escape is pressed."""
        if self.screen is None:
            return

        self.lines.append(prompt)
        self.line_colors.append(0)
        self.scroll_offset = 0
        self._draw()

        try:
            while True:
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    continue

                if key == curses.KEY_RESIZE:
                    self._handle_resize()
                    continue

                if key in ("\n", "\r", curses.KEY_ENTER, "\x1b"):
                    break
        finally:
            if self.lines and self.lines[-1] == prompt:
                self.lines.pop()
                if self.line_colors:
                    self.line_colors.pop()
            self.scroll_offset = 0
            self._draw()

    def _main(self, screen, on_line, should_continue):
        self.screen = screen
        self.running = True

        try:
            curses.curs_set(1)
        except curses.error:
            pass

        paste_disable = None
        self._resize_pending = False
        _prev_sigwinch = None
        try:
            import signal as _signal
            if hasattr(_signal, "SIGWINCH"):
                _prev_sigwinch = _signal.getsignal(_signal.SIGWINCH)
                def _on_sigwinch(_signum, _frame):
                    self._resize_pending = True
                _signal.signal(_signal.SIGWINCH, _on_sigwinch)
        except Exception:
            _prev_sigwinch = None
        try:
            screen.keypad(False)
            screen.timeout(-1)

            paste_enable = curses.tigetstr("BE")
            paste_disable = curses.tigetstr("BD")
            if paste_enable:
                os.write(1, paste_enable)

            self._init_colors()
            self._draw()

            while self.running and should_continue():
                if getattr(self, "_resize_pending", False):
                    self._resize_pending = False
                    self._handle_resize()
                line = self._read_input()

                if line is None:
                    break

                if line.strip().lower() in ("/back", "/menu"):
                    break

                if line.strip():
                    try:
                        on_line(line)
                    except KeyboardInterrupt:
                        self.stop_activity()
                        if getattr(self, "_stream_active", False):
                            self.finish_stream()
                        self.write("[Dihentikan] Proses menjawab dibatalkan.", compact=True)

                self._draw()

        finally:
            self.stop_activity()
            try:
                if paste_disable:
                    os.write(1, paste_disable)
            finally:
                self.running = False
                self.screen = None

    def suspend_call(self, callback, *args, **kwargs):
        """Temporarily restore the terminal for a non-curses input function."""
        if self.screen is None:
            return callback(*args, **kwargs)

        screen = self.screen
        try:
            curses.def_prog_mode()
            curses.endwin()
            return callback(*args, **kwargs)
        finally:
            try:
                curses.reset_prog_mode()
                screen.refresh()
            except curses.error:
                pass
            self._draw()

    def confirm(self, tool_name, preview="", arguments=None, choices=None, reason=""):
        """Ask for tool confirmation safely while suspending curses UI."""
        del arguments
        from .permission_policy import (
            PermissionChoice,
            format_permission_prompt,
            parse_permission_choice,
        )

        def _ask():
            import os as _cf_os, shutil as _cf_sh, textwrap as _cf_tw
            _w = max(28, _cf_sh.get_terminal_size((60, 20)).columns - 2)
            _red = "" if _cf_os.environ.get("NO_COLOR") else "\033[1;38;2;255;85;85m"
            _rst = "" if _cf_os.environ.get("NO_COLOR") else "\033[0m"
            print(f"\n{_red}⚠ Konfirmasi tool '{tool_name}':{_rst}", flush=True)
            if reason:
                for _ln in _cf_tw.wrap(f"Alasan: {reason}", width=_w, break_long_words=False, break_on_hyphens=False) or [f"Alasan: {reason}"]:
                    print(f"{_red}{_ln}{_rst}", flush=True)
            if preview:
                for _ln in _cf_tw.wrap(preview, width=max(24, _w - 2), break_long_words=False, break_on_hyphens=False) or [preview]:
                    print(f"  {_ln}", flush=True)
            try:
                answer = input(format_permission_prompt(choices))
            except (EOFError, KeyboardInterrupt):
                return PermissionChoice.DENY if choices is not None else False
            parsed = parse_permission_choice(answer, choices)
            if choices is not None:
                return parsed
            return parsed != PermissionChoice.DENY

        try:
            result = self.suspend_call(_ask)
            return result if choices is not None else bool(result)
        except Exception:
            return PermissionChoice.DENY if choices is not None else False

    def run(self, on_line, should_continue=lambda: True):
        """Run the curses interface; return after /back, /menu, or Esc."""
        return curses.wrapper(
            self._main, on_line, should_continue
        )
