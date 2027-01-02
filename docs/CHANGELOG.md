# Changelog

## [4.3.0] - 2027-01-02

### Diperbaiki
- Notifikasi undo kini tersambung: terminal menampilkan petunjuk `/undo`, Telegram menempelkan tombol undo pada balasan, dan Web UI menampilkan banner.
- Backup Smart Memory tidak lagi gagal dengan `NameError` saat lokasi vault tersedia.

### Dihapus
- UI percakapan curses lama (`terminal_ui.py`) dan skrip demonya; daftar perintah dipindah ke `ui_commands.py`, cadangan antarmuka kini Plain UI.
- Alur kandidat/persetujuan Smart Memory (`propose_memory`, `approve_memory`, dan terkait) serta API thread yang tidak dipakai aplikasi.
- API default provider, `AuditLogger`, dan fungsi lain yang tidak terpakai atau hanya dipakai tes.

## [4.2.1] - 2027-01-02

### Dihapus
- HTTP bridge IMPERIUM (`imperium_bridge.py`, opsi `--imperium-bridge`, dan tesnya).

## [4.1.1] - 2026-12-30

### Diubah
- **`installer.sh`:** mengalihkan unduhan **MNEMOS View** ke `releases/latest/download/` (`mnemos-view.apk` + `mnemos-view.apk.sha256`) dengan validasi SHA-256 64-hex dinamis (*fail-closed*) sehingga pembaruan `mnemos-view` berikutnya tidak perlu mengubah installer MNEMOS.

## [4.1.0] - 2026-12-30

### Ditambahkan
- **Integrasi MNEMOS View v0.3 (`installer.sh`, `src/cyhoedduss/app.py`, `tests/test_web_browser_open.py`):**
  - Aplikasi default peluncur Web UI diganti dari `uk.nktnet.webviewkiosk` ke `com.cyhoedduss.view` (dengan *override* `CYHOEDDUSS_WEB_BROWSER_PKG` serta *fallback* otomatis ke browser default dan `termux-open-url`).
  - `installer.sh` menyediakan opsi unduh APK **MNEMOS View v0.3** (`CYHOEDDUSS_INSTALL_VIEW=1` atau prompt `[y/N]`) dengan verifikasi SHA-256 *fail-closed* dan pemicu `termux-open`.

## [4.0.4] - 2026-12-30

### Diperbaiki
- **Web UI keyboard & `turnSpacer` (`src/cyhoedduss/web_chat/static/app.js`, `style.css`):** kunci `turnSpacer` saat input fokus dan `450ms` setelah `blur`, tambah `ResizeObserver` 1-`rAF` di `#messages`, hapus `scrollToBottom(true)` buta di `scheduleViewportSync()`, dan tambah `contain: layout style;` pada `.messages`.

## [4.0.3] - 2026-12-29

### Diperbaiki
- Detail error Groq yang lebih dari 2 KB kini terbaca.
- `/brankas` di Plain Terminal UI kembali memakai jalur keluaran biasa.

### Diubah
- Perapian `parse_tool_call` (perilaku tidak berubah) dan logging selektif di `app.py`.
- User-Agent diseragamkan; CI memakai actions v6 dan menguji Python 3.14.

## [4.0.2] - 2026-12-29

### Diperbaiki
- **Brankas interaktif di Hermes/Curses (`src/cyhoedduss/app.py`):** seluruh wizard `/brankas encrypt|decrypt` dibungkus satu `ui.suspend_call(_run_interactive)` dan opsi/menu ditulis langsung ke `sys.__stdout__` saat terminal *suspend* (Plain Terminal tetap lewat `self.output`), lalu hasil akhir kembali ke scrollback.
- **Guard `/vault` jarak jauh (`src/cyhoedduss/app.py`):** penolakan `is_remote` dipusatkan di `_vault_command` untuk `init|unlock|add|remove` agar aman di Web Chat maupun Telegram (`/vault status|list|lock` tetap berjalan).
- **Reset `_pending_python_exec` (`src/cyhoedduss/app.py`):** dibersihkan bersama `_pending_images` saat `/new`, `/history continue`, dan hapus sesi aktif.
- **Hardening `/api/undo` (`src/cyhoedduss/web_chat/handlers.py`):** validasi `Content-Length` memakai `get_all`, error dicatat lewat `error_log` (`web.undo_failed`), dan respons mengembalikan pesan aman (`undo_failed`).

### Ditambahkan
- **Logging selektif (`agent_loop.py`, `storage/file_storage.py`):** pencatatan error non-UI yang sebelumnya tertelan diam-diam (`agent.native_tool_fallback`, `agent.on_tool_call_failed`, `agent.muat_tool_parse_failed`, `agent.todo_status_failed`, `storage.syntax_check_failed`, `storage.pdf_extract_failed`, `storage.search_read_failed`, `storage.proot_cleanup_failed`).
- **GitHub Actions CI (`.github/workflows/ci.yml`):** pengujian otomatis Python `3.11` & `3.12` serta `bash -n installer.sh` pada setiap push ke `master` dan PR.
- **Tes regresi:** `tests/test_batch_audit_fixes.py` (6 tes).

## [4.0.1] - 2026-12-29

### Diperbaiki
- Caption foto Telegram kini melewati filter perintah yang sama dengan teks; perintah dari pesan terusan diabaikan.
- Pesan terusan tidak lagi bisa menyetujui skrip Python yang menunggu.
- `/brankas encrypt|decrypt` ditolak dari Telegram/Web Chat.
- Gambar terlampir dibuang saat `/new`, melanjutkan sesi, atau menghapus sesi aktif.
- Error tak terduga pada perintah Telegram kini dibalas dan dicatat.
- Pesan konfirmasi `/ingat hapus semua` dinetralkan.

## [4.0.0] - 2026-12-29

### Fixed
- **Web Chat streaming Stop (`src/cyhoedduss/app.py`):** jalur `live_stream` dan fallback pada mode percakapan Web kini berjalan lewat `_run_cancellable_async(..., ui=ui)` sehingga tombol Stop membatalkan task streaming secara nyata.
- **Konfirmasi hapus semua memori (`src/cyhoedduss/app.py`):** `/ingat hapus semua` (tanpa `ya`) saat `_conversation_ui` aktif tidak lagi memanggil `input_fn` terminal yang membuat sesi macet; kini langsung menampilkan petunjuk `/ingat hapus semua ya`.
- **Konfirmasi tool Telegram (`src/cyhoedduss/app.py`):** `_telegram_confirm_tool` tidak langsung menggugurkan dialog saat satu panggilan `get_updates` gagal; kini mencoba ulang singkat hingga `deadline` (tetap fail-closed saat waktu habis).
- **HTTP 429 Telegram (`src/cyhoedduss/telegram_bot/client.py`):** `_call()` kini membaca `parameters.retry_after` (maks 30 detik) dan mencoba ulang hingga 2 kali.
- **Upload Web (`src/cyhoedduss/web_chat/handlers.py`):** `_post_upload()` kini menangani `BrokenPipeError`, `ConnectionResetError`, `ConnectionAbortedError`, dan `TimeoutError` dengan respons `client_disconnected`.
- **Lampiran gambar lintas sesi (`src/cyhoedduss/app.py`, `src/cyhoedduss/web_chat/static/app.js`):** `_pending_images` dikosongkan bersamaan dengan `_pending_python_exec` saat `new_session`, `select_session`, atau `delete_session`, dan pratinjau lampiran di Web UI ikut dibersihkan.
- **Fallback versi paket (`src/cyhoedduss/app.py`):** `importlib.metadata.version('cyhoedduss-storage')` diperbaiki ke `version('cyhoedduss')` dan fallback basi `"v2.4.0"` dihapus.

### Hardened
- **Smart Memory SQLite (`src/cyhoedduss_smart_memory/store.py`):** menambahkan `PRAGMA busy_timeout=5000` dan `PRAGMA trusted_schema=OFF` agar setara standar hardening `storage/database.py`.
- **Installer (`installer.sh`):** menambahkan guard *dirty tree* sebelum `git checkout` dan memperluas smoke-test import untuk `plain_terminal_ui`, `onboarding`, `web_chat.handlers`, dan `cyhoedduss_smart_memory`.

### Optimized
- **Cache TLS context (`src/cyhoedduss/providers/transport.py`):** `create_secure_ssl_context()` men-cache konteks default secara aman (tetap mengikuti monkeypatch saat pengujian).
- **Polling Web UI (`src/cyhoedduss/web_chat/static/app.js`):** memperlambat polling menjadi `1000ms` saat tab tersembunyi (`document.hidden`).
- **Prekompilasi regex:** `_INLINE_MD_RE` di `terminal_ui.py` dan cache `_tg_mention_re_cache` di `app.py`.

## [3.7.9] - 2026-12-29

### Fixed
- **Plain UI (`src/cyhoedduss/plain_terminal_ui.py`):** menghapus key duplikat `"[terverifikasi]"` di `_colorize_badges()`, memperbaiki perhitungan lebar *word-wrap* streaming agar marker `**` dan `` ` `` yang ikut tercetak tidak memicu pemotongan kata di tepi kanan layar Termux, serta menyeragamkan lebar bungkus ke `columns - 2`.
- **Onboarding wizard (`src/cyhoedduss/onboarding.py`, `src/cyhoedduss/app.py`):** mencegah lanjut diam-diam ke langkah 2 bila penyimpanan API key ke Vault gagal/mengembalikan `False` atau melempar exception, dan menyatukan jalur `first_setup` serta `--wizard` ke helper `_run_onboarding_wizard()`.
- **Web UI (`src/cyhoedduss/web_chat/static/app.js`, `src/cyhoedduss/web_chat/handlers.py`):** memperbaiki penggabungan dua blok kode berurutan saat *streaming*, menangani `ConnectionAbortedError`/`TimeoutError` pada `_reply()` dan `_read_body()`.

### Changed
- **Web UI pemilihan model (`src/cyhoedduss/app.py`, `src/cyhoedduss/web_chat/static/app.js`):** menampilkan daftar model lengkap via `_selectable_models_for()` (model *verified* + kandidat *discovery* + model aktif kustom) beserta penanda status sejajar di kiri nama model (`🟢 [terverifikasi]`/`[utama]`, `🟠 [baru]`, `🟡 [chat saja]`, `🔴 [gagal]`).

### Optimized
- **Smart Memory (`src/cyhoedduss_smart_memory/store.py`):** menghilangkan N+1 query di `list()` lewat `_decode_record_row()` (1 query SQL per pemanggilan) dan mem-prekompilasi `_SECRET_KEY_RE`.
- **Prekompilasi regex:** di `agent_tools.py` (`@lru_cache` `_kw_pattern`), `cyhoedduss_smart_memory/engine.py`, `context_compression.py`, dan `agent_loop.py`.

## [3.7.8] - 2026-12-29

### Peningkatan UI & Pengalaman Pengguna
- **Wizard setup awal (`src/cyhoedduss/onboarding.py`, `src/cyhoedduss/app.py`):** desain ulang 3 langkah (Provider → Mode Keamanan → Tampilan Percakapan: `Curses UI`, `Plain UI`, `Web UI`) dengan satu header utama, layar bersih tiap perpindahan langkah beserta ringkasan pilihan, penanda hijau untuk opsi rekomendasi & oranye untuk `Seimbang`, panduan ringkas (`/back`, `/exit`, `cyhoedduss`, `cyhoedduss setup`, plus info keluar pojok kanan atas untuk Web UI), navigasi `[0]` kembali, sinkronisasi otomatis model default via `_select_provider()` + `_verified_models_for()`, dan perbaikan `cyhoedduss --wizard` agar menyimpan konfigurasi lalu langsung masuk percakapan.
- **Plain UI (`src/cyhoedduss/plain_terminal_ui.py`):** menambahkan *word-wrap* berbasis batas kata saat streaming (`_wrap_stream_chunk_locked`) agar jawaban tidak terpotong di tepi kanan layar Termux.
- **Web UI (`src/cyhoedduss/web_chat/`):** memindahkan tombol `#undo-button` dari kotak input chat ke bilah samping Setelan, menghilangkan kilatan `#thinking-indicator` & *re-render* penuh pada `finalizeStream()` agar akhir jawaban mulus, melonggarkan ambang penyusutan `turnSpacer`, serta menangani `BrokenPipeError`/`ConnectionResetError` diam-diam di `handlers.py`.
- **Menu utama (`src/cyhoedduss/app.py`):** mengubah label `10. Vault` menjadi `10. Vault & API Key`, menghapus `(Default)` dari `3. Web Chat` di submenu Antarmuka Percakapan, dan merapikan tampilan serta warna submenu `14. Mode Keamanan & Izin`.
- **Pengujian:** memperbarui `tests/test_onboarding_wizard.py`, `tests/test_app_setup_flow.py`, dan `tests/test_app.py`.

## [3.7.7] - 2026-12-28

### Security
- `file_storage.py`: inspeksi metadata arsip ZIP/TAR dipusatkan ke `_inspect_archive_safely()` dengan pre-check EOCD untuk ZIP, iterasi streaming TAR (tanpa `getmembers()`), batas `10_000` entri dan `512 MB` unpacked, penandaan symlink/hardlink & path tidak aman, serta penanganan error terkontrol (menutup MNEMOS-001 & MNEMOS-003).
- Pembersihan metadata stale `src/cyhoedduss.egg-info/` (v3.4.0) pada paket sumber (MNEMOS-002).

### Fixed
- `cyhoedduss_smart_memory/engine.py`: tambah `_find_contradiction_target()` agar `auto_save_memories()` memperbarui memori lama secara in-place saat ada kontradiksi polaritas pada topik inti yang sama (riwayat tetap bisa dipulihkan via `restore_memory()`), tanpa menimpa aturan berbeda yang berpolaritas sama.
- `cyhoedduss_smart_memory/engine.py`: tambah filter teks salin-tempel/kutipan pihak ketiga (`_is_pasted_message`, blokir kutipan `>` / `"..."` / atribusi ucapan orang lain) agar teks orang lain tidak otomatis tersimpan sebagai memori pengguna.
- `cyhoedduss_smart_memory/engine.py` & `app.py`: `retrieve()` menyertakan `updated_at`, dan bagian `Memori yang relevan` menampilkan tanggal `[kategori | YYYY-MM-DD]` beserta aturan presedensi untuk mengutamakan memori terbaru bila bertentangan.

### Tests
- Tambah 4 tes regresi arsip di `tests/test_file_storage.py` dan 5 tes konflik/filter salin-tempel Smart Memory di `tests/test_v377_memory_conflict.py`.
- Total: `1127 passed, 3 skipped`.

## [3.7.6] - 2026-12-28

### Security
- `agent_loop.py`: `is_web_mut` kini membaca ulang `taint_state.web_tainted` bersama untuk subagent paralel.
- `proot_sandbox.py`: batas aman `RLIMIT_NOFILE` (maks. 128), temp acak `O_EXCL|O_NOFOLLOW` dan `S_ISREG` untuk sidik rootfs, serta penulisan `stage_bytes` dengan penolakan symlink & mode `0o600`.
- `file_storage.py`: cek `os.PathLike` pada blokir `os.open` direktori, `O_NOFOLLOW`/kuota/`0o600` sejak buka di `import_to_proot_inbox` & `export_from_proot_job`, `O_NOFOLLOW` + `fstat` di `upload_from_path`, dan `_verify_no_symlink_chain` di `restore_trash`.
- `store.py`: sinkronisasi pola rahasia berkeyakinan tinggi dari `engine.py` (`pwd`, `sandi`, `pin`, `gsk_`, `hf_`, token bot Telegram, JWT).

### Fixed
- `engine.py`: perbaiki literal `\\n` menjadi `\n` pada `update_summary_from_history`.
- `file_storage.py`: bersihkan folder job `proot` yang gagal sebelum/saat eksekusi, serta gunakan SHA-256 bertahap (chunk 64 KB) di `_export_proot_outputs`.
- `proot_sandbox.py`: optimasi `run_streaming_capped` agar mengecek panjang byte sebelum decode UTF-8 penuh.
- `credential_vault.py`: cache kunci Fernet turunan `Scrypt` selama `salt` & `passphrase` belum berubah.
- `agent_tools.py`: tambah field boolean eksplisit `needs_write` di `delegate_tasks` (tetap fallback ke `_WRITER_KEYWORDS`).

## [3.7.5] - 2026-12-28

### Added
- **Telegram grup:** bot menjawab hanya bila pemilik memanggil `@namabot`, dengan `web_search` dan `read_url` saja, tanpa memori, riwayat, file, persona, atau perintah.

### Security
- Filter rahasia diperketat untuk simpan otomatis dan penyimpanan memori.
- `read_url` meminta konfirmasi bila memori ada di prompt dan konten web sudah dibaca; hasil `/cari` dihitung sebagai konten web.
- Pesan Telegram terusan tidak disimpan ke memori dan perintah di dalamnya diabaikan.

### Fixed
- Pesan yang menumpuk saat bot Telegram mati tidak lagi dijawab saat bot dinyalakan.
- Simpan otomatis tidak lagi menimpa memori lama.
- Menu edit memori: meminta konfirmasi dan tidak error saat isian dikosongkan.

## [3.7.4] - 2026-12-28

### Changed
- **Smart Memory Otomatis:** preferensi, keputusan, aturan tahan lama, dan fakta proyek dari pesan pengguna kini langsung disimpan terenkripsi tanpa antrean persetujuan (`save_memory` & `auto_save_memories`).
- **Filter ketat:** melewati rahasia/kredensial (`api_key`, `password`, `token`, `sk-`, `AIza`, `ghp_`, deret 12+ digit), pertanyaan, blok kode/URL, frasa sementara, serta giliran yang membaca web atau file. Kalimat rahasia di pesan campuran dilewati tanpa menggagalkan kalimat fakta lain.
- **Perintah `/ingat` dirampingkan:** aktif `/ingat TEKS`, `/ingat daftar`, `/ingat edit NOMOR TEKS`, `/ingat hapus NOMOR`, `/ingat hapus semua` (dengan konfirmasi / `semua ya` di Telegram), `/ingat pulihkan NOMOR`, dan `/ingat on|off`. Perintah lama `setujui`, `tolak`, `patch`, dan `ekstrak` dihapus.
- **Web Chat & Telegram UI:** panel Smart Memory di Web menampilkan tombol **`Simpan Otomatis: ON/OFF`**, **`Hapus Semua`**, serta tombol **`Pulihkan`** per kartu memori yang memiliki riwayat. Telegram menggunakan `build_memory_list_keyboard` (`↩ Pulihkan` / `🗑 Hapus`).

### Fixed
- **Hapus sesi Web Chat (`delete_session`):** kini ikut membersihkan ringkasan sesi (`delete_history_thread`) sambil tetap menjaga seluruh memori jangka panjang utuh.
- **Ringkasan sesi vs auto-save:** memisahkan `update_summary_from_history()` dari `auto_save_memories()` dan menangkap `cyhoedduss_smart_memory.errors.ValidationError` agar pesan uji/lama yang mengandung pola kredensial tidak memblokir penyimpanan otomatis pesan berikutnya.
- **`ConfigManager.get()`:** memperbaiki pemanggilan `smart_memory_auto_save` menjadi 1 argumen.

### Tests
- `1112 passed, 3 skipped` (termasuk `tests/test_v374_smart_memory.py`).

## [3.7.3] - 2026-12-28

### Security & Perbaikan
- Subagent mewarisi taint data pribadi.
- `web_search` dan `generate_image` minta konfirmasi setelah data pribadi terbaca.
- Konfirmasi Telegram menampilkan alasan, dan Tolak tidak terbaca sebagai izin.
- Pratinjau konfirmasi membuang karakter kontrol dan menandai potongan.
- Keep-alive Telegram memakai satu event loop I/O tetap.
- Tugas terjadwal menolak aksi yang butuh konfirmasi.

## [3.7.2] - 2026-12-28

### Diperbaiki & Dipoles
- **Wizard & Help CLI**: tambah flag `--wizard`, perbaiki rujukan menu `7 -> 5` ke `3 -> 5`, perbaiki method Vault (`get`/`set`), rapikan `cyhoedduss --help` mobile-first, dan selaraskan palet emas terang (`#FFD700`) serta orange header.
- **Konfirmasi Tool (Plain/Terminal/Hermes UI)**: teks `⚠ Konfirmasi tool ...` dan seluruh baris `Alasan: ...` (termasuk lanjutan word-wrap) tampil merah terang bold, opsi `[1]`–`[4]` emas terang, dan word-wrap menjaga kata utuh.
- **Telegram Bot & Quick Actions**: keep-alive `httpx.AsyncClient` untuk mengurangi delay, strip otomatis suffix `/cmd@botname` di grup, perluasan aksi cepat bahasa biasa 0-token, serta penambahan `/undo` di bantuan & autocomplete.
- **Web Chat UI**: pemilih mode eksplisit `1. Aman` / `2. Seimbang`, perbaikan `renderState()` dan `openManageModalShell()` pada modal **Mode Keamanan & Izin**, serta tombol shortcut **`↩` Undo** dengan banner status hasil.
- **Branding**: perbarui pesan keluar dari `CYHOEDDUSS NEXUS ditutup.` menjadi `CYHOEDDUSS-MNEMOS ditutup.`

## [3.7.1] - 2026-12-28

### Security & Hardening
- **Taint & izin (`permission_policy.py`, `agent_loop.py`, `app.py`):** teruskan `force_confirm` dan `confirm_reason` ke kebijakan izin agar eskalasi taint web aktif di mode Seimbang; satukan taint sesi di `policy.taint` (aktif untuk tool `SAFE` termasuk baca storage lokal tanpa popup baca, di-reset saat `/new`); eskalasikan `read_url` ke konfirmasi dengan tampilan URL lengkap saat konteks sudah menyentuh data pribadi; impor eksplisit `PermissionChoice` di `_confirm_agent_tool_call`.
- **Sandbox `proot` (`proot_sandbox.py`, `file_storage.py`, `app.py`):** blokir `rt_sigqueueinfo` (138), `rt_tgsigqueueinfo` (240), `io_uring_setup/enter/register` (425–427), dan `prlimit64` (261, bersyarat `pid != 0`); tambah `--kill-on-exit`; cek symlink & kuota di `copy_inbox_to_job()`; buat file `.tmp` fingerprint langsung `0o600`; pantau entri non-node `dev`/`proc`/`sys` + ringkasan diff saat `/proot rebaseline`.
- **Penyimpanan, `/undo`, & `.cyenc` (`file_storage.py`, `portable_crypto.py`):** tutup celah *dangling symlink* pada `undo_last()` (`restore_trash`), cek rantai symlink di `.trash/`, paksa `chmod 0o600` pada cadangan `_backup_to_trash()`; buka file `.cyenc` dengan `O_NOFOLLOW`, validasi `stat.S_ISREG(fstat.st_mode)`, dan cek `MAX_PORTABLE_BYTES` sebelum baca.
- **Verifikasi:** `1099 passed, 3 skipped` + uji langsung di HP (seccomp `138`/`240`/`425`/`261` + proses umpan + `--kill-on-exit`).

## [3.7.0] - 2026-12-28

### Security & Sandbox Hardening
- New raw-`proot` sandbox module (`src/cyhoedduss/storage/proot_sandbox.py`) invoking `proot` directly without `-0`, `/proc`, or `/sys`, with minimal `/dev` (`null`, `zero`, `urandom`, `random`), strict env whitelist, and `python3 -I -B`.
- Moved proot `jobs/` and `inbox/` to host Termux (`~/.local/share/cyhoedduss/proot_workspace`) so `list`, `clean`, `import`, and `export` run purely on the host without executing Python inside Debian; `/tmp` and `/var/tmp` bind to the active job's private `.sandbox_tmp`.
- Added whole-rootfs `ctime`/lstat SHA-256 fingerprint verification (skipping only `dev`, `proc`, `sys`, `tmp`; monitoring `workspace`), direct rootfs path check before `--get-proot-cmd` fallback (preventing `termux-profile.sh` false alarms), and `/proot rebaseline` (plus `/proot_rebaseline` Telegram alias and help entries).
- Installed `RLIMIT_AS=512 MB`, `RLIMIT_CPU`, `RLIMIT_FSIZE=20 MB`, `PR_SET_NO_NEW_PRIVS`, and fail-closed `aarch64` `seccomp` BPF blocking network, cross-process signals/inspection (`kill`, `tkill`, `tgkill`, `ptrace`, `process_vm_*`, `pidfd_*`), and namespace/mount syscalls.
- Added streaming stdout/stderr cap (16,000 chars, stops reading & appends `[output dipotong]`), bounded `SIGKILL` wait, per-job disk quota watchdog (`64 MB` / `256` files), `_posixsubprocess` AST guard, anti-TOCTOU `stage_bytes`, and cross-thread/cross-process `execution_lock()` (`threading.Lock` + `fcntl.flock`).

### Known Limitations
- Rootfs `ctime` fingerprint detects modifications after they happen rather than preventing writes during execution.
- `RLIMIT_NPROC` is intentionally left untouched on Android/Termux because it counts processes per UID.
- `SYS_mount` (40) is intercepted/emulated in userspace by `proot` (not a real kernel mount).
- `seccomp` BPF filter is currently verified for `aarch64` only (fail-closed on other architectures).
- Heavy C-extension libraries (e.g., `numpy`/`matplotlib`/`Pillow`) have not yet been tested without `/proc` and `/sys`.

### Tests
- Full test suite: `1091 passed, 3 skipped`.

## [3.6.0] - 2026-12-27

### Added
- Atomic `/undo` journal (`.trash/undo_log.jsonl`, max 50 entries with automatic pruning of evicted undo backup buckets) covering `write_storage_file` (`create`, `overwrite`, `append`), `edit_storage_file`, `create_storage_dir`, and `copy_storage_file`, with strict safe-fail conflict detection on manual modification.
- One-tap undo controls across channels: Telegram inline button (`undo:<id>`), Web Chat `POST /api/undo` & `undo_available` event, and Terminal `/undo [status]`.
- Balanced safety mode activation (`undo_ready=True` when `safety_mode == "balanced"`, while `web`/`private_data` taint escalation and `RISKY`/Python confirmation rules remain enforced).
- `/safety [aman|seimbang|status]` and `/izin [list|cabut|audit]` commands, menu item `14. Mode Keamanan & Izin` in `cyhoedduss setup`, Web UI `Izin ▸` panel with revoke buttons, and active mode indicators in `/status`, opening header, terminal header, and Web UI topbar.
- Deterministic 0-token quick actions (`src/cyhoedduss/quick_actions.py`) translating natural-language setting/permission/schedule requests into confirmation cards while blocking credential/passphrase/vault phrases.
- Vault-locked scheduled job queueing (`deferred_vault_locked` persisted atomically under file lock) with interactive re-offer on Vault unlock.

### Tests
- Full test suite: `1081 passed, 3 skipped`.

## [3.5.0]

### Ditambahkan
- **Modul kebijakan izin terpusat (`src/cyhoedduss/permission_policy.py`)**: menyatukan klasifikasi tier (`SAFE`, `PRIVATE_DATA`, `REVERSIBLE`, `RISKY`, `LOCKED`), pelacakan taint konteks (`web` & `private_data`), audit log JSONL tanpa rahasia (`permission_audit.jsonl`, `chmod 600`), serta API `list_grants()` dan `revoke()` per provider.
- **UI izin satu ketuk lintas kanal**: prompt ringkas HP (≤ 40 karakter) untuk Terminal (`Plain UI`, `HermesTerminalUI`, `CursesConversationUI`), dukungan `choice` + `reason` di Web Chat (`POST /api/confirm`), dan keyboard inline 2×2 / 1×2 di Telegram (`callback_data` ≤ 23 byte). Timeout & input kosong selalu default **Tidak**.
- **Wizard awal 3 langkah (`src/cyhoedduss/onboarding.py`)**: pilih provider + API key tersembunyi + tes koneksi cepat, pilih akses storage (default **Mati**), dan pilih mode keamanan **Aman** / **Seimbang** (`safety_mode` di `ConfigManager.DEFAULTS`). Eksekusi Python tetap **OFF** secara bawaan.

### Diubah
- Tool tulis/edit/mkdir/salin storage (`write_storage_file`, `edit_storage_file`, `create_storage_dir`, `copy_storage_file`) ditandai `requires_confirmation=True` (konfirmasi sekali) sampai mekanisme `/undo` siap.
- `run_cli()` menjalankan wizard 3 langkah pada run pertama (`first_setup`), sementara flag `setup` eksplisit tetap membuka menu lengkap 12 item.

### Pengujian
- Full test suite: `1064 passed, 3 skipped`.

## [3.4.4]

### Diperbaiki
- Plain UI: cegah spinner auto-wrap di layar sempit dan pindahkan status `online`/`offline` ke atas prompt input.
- Web Chat: tambah `timeout = 5` pada `WebChatHandler` agar penutupan tidak macet oleh koneksi diam.
- Storage: `edit_for_agent()` memakai `_io_lock`, cek symlink, mempertahankan akhir baris CRLF, dan menulis secara atomik (`0o600`).
- Web Search: hapus double-decode `unquote` DuckDuckGo, ikuti redirect aman (maks. 4 hop, anti-SSRF), dan pin IP HTTPS dengan `Host` + `sni_hostname`.
- Scheduler: lewati job yang butuh kredensial/Telegram saat Vault terkunci (job `local` bebas kredensial tetap jalan), retry `once@` hingga 3x sambil menyimpan `last_output` (kecuali gagal pada `/schedule run` manual masa depan), hitung ulang `next_run_at` saat resume, dan tambah `fcntl.flock` + `run_lock`.
- Agent & Keamanan: wajibkan izin `history` di mode agent & subagent, tambah batas kata + imbuhan pada pemilihan tool, tambah timeout `delegate_task`, serta tutup/buka ulang pagar kode Telegram sambil menjaga indentasi.
- Config: daftarkan `active_skill` dan `history_allowed_providers` di `ConfigManager.DEFAULTS`.

### Ditambahkan
- Perintah `/history allow [on|off|status]` (default **OFF**, persisten) dan `/schedule output NOMOR`.
- Persistensi skill aktif lintas restart (`active_skill`).
- Aturan inti keselamatan & verifikasi di prompt sistem agent.

### Diubah
- Optimasi 12 skill bawaan: `verifikasi-sebelum-selesai` diganti `baca-hemat-token`, `klarifikasi-sebelum-eksekusi` diganti `cadangkan-sebelum-ubah`, 5 skill diperbarui, dan 5 deskripsi dipendekkan.
- Dokumentasi `/history allow` dan `/schedule output` di `PANDUAN_PENGGUNA.md`.
- Full test suite: `1049 passed, 3 skipped`.

## [3.4.3]

### Diperbaiki
- Installer memberi batas waktu pada proot; jika macet, proot dilewati dan instalasi tetap selesai.

## [3.4.2]

### Diubah
- `/python on|off` menyimpan pengaturan eksekusi (selalu di proot).
- File yang dirujuk skrip disalin otomatis ke job; hasil disalin ke `proot_out/`.
- MNEMOS menampilkan penanda `BELUM dijalankan` selama skrip menunggu konfirmasi.
- Full test suite: `1029 passed, 3 skipped`.

## [3.4.1]

### Diperbaiki
- Sandbox Python: tulis ke luar storage lewat `dir_fd` dan `sqlite3.connect` kini ditolak.
- Web UI: ganti sesi/model tidak bisa lagi menyelip di antara cek `busy` dan job baru.
- `/proot import` kini masuk ke inbox yang disalin ke tiap job, sehingga bisa dibaca skrip.
- `/proot export` tidak lagi menimpa file bernama sama.
- Job tanpa file hasil dihapus otomatis.
- Installer memakai `--no-install-recommends`.
- Full test suite: `1027 passed, 3 skipped`.

## [3.4.0] - 2026-12-26

### Ditambahkan
- Backend eksekusi Python terisolasi opsional berbasis `proot-distro` Debian (`CYHOEDDUSS_PY_BACKEND=auto|native|proot`, `CYHOEDDUSS_PROOT_DISTRO=debian`), tetap mempertahankan `CYHOEDDUSS_ALLOW_PY=1`, konfirmasi kode penuh, cek `sha256`, `audit_wrapper`, dan blokir jaringan.
- Arsitektur 2 zona terpisah (zero-bind saat eksekusi): workspace kerja `/workspace/jobs/<job_id>` di dalam Debian terpisah dari `/sdcard/Download/cyhoedduss-storage`; transfer hanya sesaat lewat staging 1-file (`/stage_in` / `/stage_out`) yang langsung tertutup setelah selesai.
- Perintah manual baru di CLI: `/proot list`, `/proot import <path_di_storage> [job_id]`, `/proot export <job_id> <file_di_job> [nama_tujuan]`, dan `/proot clean <job_id|--all>`.
- Penghentian timeout seluruh process group (`start_new_session=True` + `os.killpg(..., SIGKILL)`) dan penyesuaian `HOME`/`TMPDIR` di `audit_wrapper` agar tidak tertimpa ke `/root` oleh `proot-distro login`.
- Unit test mock `tests/test_proot_python_backend.py` dan default `CYHOEDDUSS_PY_BACKEND=native` di `tests/conftest.py` agar suite lama tetap deterministik.

### Diubah
- Label backend aktif (`[backend: proot-debian]` vs `[backend: termux-native — tanpa isolasi filesystem]`) ditampilkan pada dialog konfirmasi dan laporan eksekusi.
- `installer.sh` diperbarui dengan langkah opsional `[5/5]` (`[y/N]` default `N`, mendukung `CYHOEDDUSS_INSTALL_PROOT=1|0`, idempotent).
- Full test suite: `1021 passed, 3 skipped`.

## [3.3.2] - 2026-12-26

### Diperbaiki
- **Web UI Streaming (`app.js`, `style.css`):** menghilangkan getaran scroll naik-turun saat *streaming*, menonaktifkan *auto-scroll* agar fokus baca tidak terganggu (hanya memperbarui tombol panah bawah), menyembunyikan kursor blok saat elemen paragraf/list muncul, dan menghaluskan irama *fade-in* opacity (`60ms`, `0.24s cubic-bezier`).
- **Keamanan & stabilitas (`00a644e`, 11 file):** menonaktifkan eksekusi Python secara default (`CYHOEDDUSS_ALLOW_PY=1`, tampilkan kode penuh hingga 12.000 karakter + peringatan), pewarisan taint web (`_WEB_TAINT`) ke subagent & penghapusan tool tulis dari `delegate_task`, reload-on-finish di `scheduler.py` + tolak `once@` masa lalu + backup `.bak` file jadwal rusak, kunci ganti sesi/provider/model saat Web UI sibuk (`session.busy`), batal otomatis `_pending_python_exec` sebelum cek `/`, proteksi SSRF `not addr.is_global` + fail-closed DNS + pin IP `http://` + `follow_redirects=False`, blok file/folder dot di workspace tool, perketat regex rahasia `cyhoedduss_smart_memory/store.py`, `read_url` `max_chars=60_000`, `try/except` per job di `run_due_schedules`, persist + final ack offset Telegram, timeout konfirmasi web mengembalikan `None`, dan batas regex `search_text`.
- **Workspace root eksplisit (`agent_tools.py`):** mengganti fallback `Path.cwd()` ke `CYHOEDDUSS_WORKSPACE_ROOT` / root proyek eksplisit (`parents[2]`) serta memblokir root `$HOME`, `/`, `/sdcard`, dan `/storage/emulated/0`.
- Full test suite: `1012 passed, 3 skipped`.

## [3.3.1] - 2026-12-26

### Diperbaiki
- **Web UI Setelan (`index.html`, `style.css`):** memisahkan baris `Nudge Skill` dari `Akses Storage`, mengganti *spacer* inline dengan class CSS yang patuh `Content-Security-Policy: style-src 'self'`, dan menyeragamkan lebar tombol kanan (`60px`) agar kelima *toggle* sejajar lurus vertikal.

### Ditambahkan
- **WebView Kiosk auto-detect (`app.py`, `tests/test_web_browser_open.py`):** `_open_web_ui_url()` memprioritaskan `uk.nktnet.webviewkiosk` (dapat di-*override* atau dinonaktifkan lewat `CYHOEDDUSS_WEB_BROWSER_PKG`) dengan validasi *stdout/stderr* `am start`, lalu otomatis *fallback* ke browser default Android (Chrome) dan `termux-open-url`.
- **Panduan instalasi (`installer.sh`):** menambahkan rekomendasi pemasangan WebView Kiosk beserta panduan 4 setelan *fullscreen* (`Settings → Appearance`).

## [3.3.0] - 2026-12-26
- Merombak `BUILTIN_SKILLS` menjadi **12 skill default** berbasis riset standar `agentskills.io`/Anthropic & 25 tool asli MNEMOS (`riset-web-terverifikasi`, `cari-konteks-lama`, `otomasi-skrip-python`, `debug-dan-audit-kode`, `edit-bedah-file`, `olah-dokumen-storage`, `rapikan-struktur-storage`, `verifikasi-sebelum-selesai`, `klarifikasi-sebelum-eksekusi`, `rencana-eksekusi-bertahap`, `bandingkan-opsi-paralel`, `diagnosa-sistem-lokal`).
- Menambah saklar **`/skill nudge [on|off|status]`** (`skill_nudge_enabled` di `config.json`), terdaftar di `/help`, autocomplete Plain/Hermes UI, saklar **Nudge Skill** di Settings Web UI, dan alias cepat Telegram (`/skill_nudge`, `/skill_nudge_on`, `/skill_nudge_off`, termasuk dukungan argumen spasi `/skill_nudge on|off`).
- Menambah filter **anti-duplikat 0 token** di `SkillManager.propose()` terhadap skill bawaan, skill custom tersimpan, dan antrean `/skill pending` (dengan pengecualian *exact slug* custom untuk `[TIMPA]`).
- Mengunci batas **`MAX_TOTAL_SKILLS = 25`** (12 bawaan + hingga 13 custom) dengan penghitung `Daftar Skill (X/25):`, sambil tetap mengizinkan `[TIMPA]` dan menjaga `nudge`/usulan skill baru tetap masuk `/skill pending`.
- Memperbaiki `_cross_provider_candidates` agar memprioritaskan model **`[utama]` (`preferred`)** milik provider cadangan sebelum `active`/`promoted` (tetap menjaga urutan `gemini → groq → openrouter → cloudflare → zai`, `deepseek_web` dikecualikan).
- Meningkatkan `HistoryManager.search_messages()` ke pencarian **multi-kata + skor relevansi di memori** (dengan filter *stopword*, tanpa FTS5 plaintext di disk — enkripsi Vault tetap 100% utuh).
- Full test suite: `1007 passed, 3 skipped`.

## [3.2.0] - 2026-12-25
- Menambah `nudge 0 token` lokal untuk usulan skill setelah giliran Agent ON dengan `>= 5` panggilan tool efektif (mengecualikan `muat_tool`) dan `>= 3` jenis tool berbeda, cooldown `10` giliran, serta batas `2` kali per sesi (aktif di Plain, Hermes, Web UI, dan Telegram).
- `/new` mereset `_skill_nudge_cooldown` dan `_skill_nudge_count` ke `0`; pemanggilan `skill_propose` langsung mengisi jeda penuh.
- Memperjelas deskripsi tool `skill_propose` agar mengusulkan nama dan instruksi yang umum/reusable.
- Menampilkan label `[BARU]` atau `[TIMPA]` pada `/skill pending` agar mudah membedakan skill baru vs menimpa skill custom.
- `installer.sh` kini memasang `nodejs` di Termux (serta memberi catatan ringan di non-Termux bila `node` belum tersedia) untuk mendukung provider `deepseek_web`.
- Full test suite: `1001 passed, 3 skipped`.

## [3.1.6] - 2026-12-25
- Log error `_send_logged` menyertakan `[HTTP <status>]` tanpa membuka pesan sensitif di exception.
- Diagnostik probe memisahkan `auth_http_401`/`auth_http_403` dari `credentials` dan `http_<kode>` dari `provider_error`.
- Pagination Cloudflare memakai metadata `result_info` bila tersedia (dengan fallback `len(items) >= 100`).
- `installer.sh` melewati penimpaan launcher aktif saat `CYHOEDDUSS_DIR` terisolasi dan `PREFIX` tidak di-override.
- Label menu `D` diperjelas menjadi `(uji chat opsional)` dan alasan pengecualian model Gemini didokumentasikan dari cache.

## [3.1.5] - 2026-12-25
- Status HTTP provider disimpan, sehingga 404 saat pemakaian ikut dihitung.
- Cache discovery dan probe dikunci antarproses.
- Format tool uji autoprobe diperbaiki.
- Discovery: nama model Cloudflare dibaca benar; katalog Gemini/Cloudflare dipaginasi.
- Model pensiun dideteksi dari katalog lengkap dan disaring dari fallback.
- Refresh katalog yang gagal tidak lagi dilaporkan berhasil.
- `[gagal]` kedaluwarsa setelah 7 hari; model Cloudflare hasil discovery bisa dipakai.

## [3.1.4] - 2026-12-25
- Status: `/status` selalu menyegarkan kuota harian OpenRouter (`force_refresh=True`).
- Discovery & Probe (Opsi A): fallback default `limit=5`, ambang `[gagal]` 3x error permanen berturut-turut, notifikasi transisi `[utama]`, dan alih otomatis `default_model` hanya jika model aktif `[gagal]` atau pensiun.
- Menu Bantuan: subfolder tampil langsung di bawah kategori utama tanpa clear screen; layar dibersihkan saat kembali (`0`).
- Installer: verifikasi impor `hermes_terminal_ui`, `model_discovery`, dan `model_probe` serta tampilkan commit SHA terpasang.
- Tes: perbarui 6 tes lama di `tests/test_app.py` (termasuk infinite loop menu Bantuan) dan isolasi cache di `tests/test_provider_resilience.py`.

## [3.1.3] - 2026-12-25
- Discovery: saring kandidat OpenRouter berbayar atau tanpa tool.
- Aturan gagal: 5 kegagalan nyata di 2 hari; error sementara diabaikan.
- Menu model: lencana baru, konfirmasi jatah probe, tampilkan model gagal.
- Installer: berhenti jika versi tidak bisa diambil, dan cek dependensi.

## [3.1.2] - 2026-12-24

### Fixed & Changed
- **Dependencies (`pyproject.toml`):** menambahkan `"prompt_toolkit>=3.0"` agar *fresh install* lewat `installer.sh` langsung memasang `HermesTerminalUI` tanpa diam-diam turun ke `CursesConversationUI` lama.
- **Hermes/Curses UI Resize (`hermes_terminal_ui.py`):** menahan `_invalidate()` selama debounce `SIGWINCH` (`0.12s`), membatasi patch `previous_screen.height` hanya saat lebar terminal tidak berubah, serta menghapus `app.renderer.reset()` prematur di `_apply_resize()` agar status bar tidak terduplikasi saat keluar/masuk Termux (`full_screen=False` tetap dipertahankan).

## [3.1.1] - 2026-12-24

### Fixed
- Pesan Telegram tidak lagi diproses dua kali setelah konfirmasi tool.
- Permintaan asli pengguna dipertahankan saat request dipadatkan untuk provider cadangan.
- Konfirmasi Telegram yang kedaluwarsa dibedakan dari penolakan, juga pada hasil tool untuk model.
- Teks `(Ctrl+C: stop)` tidak lagi tampil di Telegram.
- Petunjuk pembaruan di README berlaku untuk pemasangan dari tag.

## [3.1.0] - 2026-12-24

### Added
- **Kuota Harian OpenRouter di `/status` (`providers/openrouter.py`, `app.py`):** parsing `free_model_daily_requests` (`used`, `limit`, `remaining`) dan `limit_reset` dari `GET /api/v1/key`, tampilan `Kuota Free Harian` rapi di semua UI.
- **Navigasi `/storage list` Interaktif (`commands.py`, `app.py`, `telegram_bot/client.py`, `web_chat/static/`):** ringkasan subfolder level-1 tanpa batas baris, dukungan `/storage list <folder>` dan `/storage list all`, tombol folder & `⬆ Kembali` di Telegram serta bubble Web UI.
- **Bubble Konfirmasi Inline Web UI (`web_chat/static/app.js`, `style.css`):** bubble konfirmasi kanan di dalam percakapan (di atas `thinkingIndicator`/`turnSpacer`) dengan tombol `Ya` (hijau), `Tidak` (merah), dan countdown live.

### Fixed & Changed
- **Persona Inti Ringkas (`persona/manager.py`):** mengunci `SYSTEM_INSTRUCTIONS` ringkas (`809` karakter, hemat ~44%) dengan aturan efisiensi tool, verifikasi hasil, anti prompt-injection, dan keamanan Vault/API key.
- **OpenRouter Kosmetik (`providers/openrouter.py`, `app.py`):** menyembunyikan `rate_limit` non-positif (`-1 req / 10s`), mengganti `sisa 0 / 0` pada Free tier menjadi `Tier OpenRouter : Free tier`, dan menghapus tanda `:` pada label `Kuota Free Harian` agar pewarnaan & indentasi Curses serasi.
- **Stabilitas Agent Loop & Telegram (`agent_loop.py`, `agent_tools.py`, `app.py`, `telegram_bot/client.py`):** deteksi JSON `tool_call` rusak sadar pagar ```` ``` ````, antrean `_pending_updates` saat konfirmasi Telegram, callback `on_provider_change` terisolasi per subagent & scheduler, `before_fallback` + `AgentLoopRunner.compact_request_for_profile()` (menghapus `_preflight_trim_needed`), dan perbaikan `translate_telegram_command` untuk `/storage` berargumen.

### Tests
- Menambahkan 2 tes di `tests/test_openrouter.py` dan 8 tes di `tests/test_v303_fixes.py`, serta menyelaraskan 2 assertion lama di `tests/test_v302_fixes.py` (`988 passed, 3 skipped`).

## [3.0.2] - 2026-12-24

### Fixed & Improved
- **Lazy-Loading `muat_tool` (`agent_tools.py`, `agent_loop.py`):** respons menyertakan `status` (`ok` / `already_loaded` / `empty` / `error`), `note` eksplisit, dan `active_in_category`; injeksi satu kali `[TOOL BARU AKTIF]` pada langkah berikutnya tanpa menyentuh `thoughtSignature`; perluasan kata kunci `storage_manage_kw` (`remove`, `erase`, `rm `, `singkirkan`, `rapikan`).
- **Konfirmasi Multi-Kanal (`app.py`, `telegram_bot/client.py`, `telegram_bot/conversation_ui.py`, `web_chat/conversation_ui.py`):** `_telegram_confirm_tool()` berjalan di thread terpisah saat event loop aktif dengan format Markdown biasa, mencatat error ke `error_log`; tambah `delete_message()` untuk membersihkan tombol sementara dan mencatat status `Diizinkan`/`Ditolak` di gelembung `| gemini`; `request_cancel()` di Web Chat langsung menolak semua `_pending_confirms` saat tombol **Stop** ditekan.
- **Preview & Kosmetik Konfirmasi (`app.py`, `terminal_ui.py`, `hermes_terminal_ui.py`):** `_format_tool_confirm_preview()` memprioritaskan `name`, menyembunyikan isi `content` panjang, dan menghapus duplikat JSON; tambah `flush=True` sebelum prompt `[y/N]`.
- **Stabilitas Agent Loop & `read_url` (R1–R3):** perhitungan `body_limit` sebelum jendela `query`, penyempitan `has_broken_tc`, `_preflight_trim_needed` untuk budget ≤ 20.000 token, penerusan `task_token_budget` di scheduler, serta `max_calls_per_step + 1` di fallback teks.
- **Redraw Curses & Blok Kode Markdown (`terminal_ui.py`, `hermes_terminal_ui.py`):** handler `SIGWINCH` ringan untuk redraw bersih saat pindah aplikasi di Android/Termux, serta pelacakan `in_code_block` pada pagar ```` ``` ```` agar komentar `#` tidak dianggap heading dan pagar penutup tidak menyisakan backtick.

### Tests
- Menambahkan `tests/test_v302_fixes.py` (12 tes regresi; suite lengkap: `978 passed, 3 skipped`).

## [2.9.0] - 2026-12-23

### Added
- **Log error terpusat (`error_log.py`):** JSON Lines privat di `~/.local/state/cyhoedduss/logs/errors.jsonl` dengan rotasi 1 MB, sensor rahasia berbasis pola, dan penggabungan error berulang.
- **Sumber yang ditangkap:** crash, thread, asyncio, provider, tool agent, server Web UI, dan error JavaScript yang tidak tertangani (`POST /api/client-error`, dibatasi 20 per menit).
- **Perintah:** `/logs`, `/logs ID`, dan `/logs clear`.

### Fixed
- **Installer (`installer.sh`):** memasang tag rilis terbaru (sebelumnya masih `v2.8.2`).

### Tests
- Menambahkan 11 tes di `tests/test_error_log*.py`.

## [2.8.4] - 2026-12-22

### Fixed
- **Resilience Lintas Provider (`core.py`):** Meneruskan status HTTP sementara (`429`, `502`, `503`, `504`) beserta `retry_after` untuk semua provider HTTP (`groq`, `openrouter`, `cloudflare`, `zai`) sambil tetap meredaksi detail sensitif pada error non-sementara (mis. `403`).
- **Groq Safety-Net (`app.py`):** Membungkus percobaan ulang *safety-net* Groq setelah menunggu cooldown dengan `try...except` agar kegagalan sementara langsung lanjut ke fallback lintas provider.
- **Fallback Mode Streaming (`app.py`):** Jalur `live_stream` kini otomatis beralih ke `_send_with_resilience()` apabila terjadi error sementara sebelum chunk pertama tampil.
- **Sticky Agent Fallback (`app.py`):** Menambahkan `_make_sticky_agent_send()` agar perpindahan ke provider cadangan dalam satu giliran `AgentLoopRunner` tetap bertahan pada langkah-langkah berikutnya tanpa mengubah `selected_provider`/`selected_model` permanen user.
- **Web UI Scroll & Banner Retry (`web_chat/static/style.css`, `app.js`):** Menambahkan `overflow-anchor: none` pada `.messages`, membatalkan `activePinTimer` saat user melakukan scroll manual atau teks mulai mengalir, serta menjaga banner `↻` (termasuk `HTTP 429`) tetap satu elemen *in-place*.

### Tests
- Menambahkan 5 tes regresi di `tests/test_provider_resilience.py` untuk propagasi HTTP sementara lintas provider, redaksi `403`, Groq safety-net fallback, OpenRouter `429` fallback, dan sticky Agent fallback (`936 passed, 3 skipped`).

## [2.8.3] - 2026-12-22

### Added
- **Stop Paksa Lintas Antarmuka (`app.py`, `plain_terminal_ui.py`, `terminal_ui.py`, `web_chat/`):** Menangkap `KeyboardInterrupt` (`Ctrl+C`) di Plain UI dan Curses UI tanpa menutup percakapan, menambahkan petunjuk `(Ctrl+C: stop)` pada label aktivitas, serta menambahkan tombol `#stop-button` (`AbortController` + `POST /api/stop`) pada Web UI.
- **Info Kuota & Rate Limit OpenRouter (`providers/openrouter.py`, `app.py`):** Menambahkan `fetch_openrouter_rate_info()` (`GET /api/v1/key`, cache 60 detik per hash SHA-256 pendek tanpa menyimpan raw key) dan menampilkannya pada `/status`.
- **Activity Hooks Web Chat (`web_chat/conversation_ui.py`):** Menambahkan `begin_activity()`, `update_activity()`, dan `stop_activity()`.

### Changed & Polished
- **Badge Model Berwarna (`app.py`, `plain_terminal_ui.py`, `web_chat/static/app.js`, `style.css`):** Menampilkan badge berwarna di `/status`, `/model list`, Plain UI (`_colorize_badges`), dan Web UI (`highlightModelBadges`); model bawaan terverifikasi (`VERIFIED_*_MODELS`) tanpa entri probe ditampilkan sebagai `[terverifikasi]` alih-alih `[baru]`.
- **Plain UI (`plain_terminal_ui.py`):** Word-wrap per kata utuh pada teks biasa dan `stream_text_smooth()`, input pengguna berwarna gold terang, frame spinner pertama langsung tampil dan dihentikan bersih saat respons muncul, serta pembaruan header saat status berubah `ONLINE`/`OFFLINE`.
- **Curses UI (`terminal_ui.py`):** Warna kolom input disamakan dengan gold header, `redrawwin()` + `clearok(True)` saat resize/kembali dari aplikasi lain, dan `touchline(0, 1)` saat status berubah `ONLINE`/`OFFLINE`.
- **Web UI (`web_chat/static/index.html`, `style.css`, `app.js`):** Semua elemen turn aktif disisipkan sebelum `#turn-spacer` (menghilangkan celah kosong atas dan getaran saat streaming), bubble user naik mulus ke atas, chip tool teks kecil dengan ikon gear berputar, satu banner retry/fallback (`↻`) *in-place* di luar bubble, banner error merah (`429`/`503`/dll), dan `Sedang mengetik` tetap tepat di bawah tool saat bekerja.

### Fixed
- **Navigasi Sub-Menu (`app.py`):** Tombol `0. Kembali` di `_menu_model()`/`_menu_aihorde()` kini mengembalikan `"back"` agar kembali 1 level ke daftar Provider tanpa mengganggu alur keluar otomatis setelah memilih model; jeda Enter ekstra dihilangkan saat kembali dari `_menu_memory_management()`.

### Planned (v2.9+)
- Pencatatan folder log error privat otomatis (`data/logs/`, `0o700`/`0o600`, `.gitignore`, `_SENSITIVE_NAMES`, sanitasi `secure_logging.py`, rotasi file, serta perintah `/logs` dan `/logs clear`).

## [2.8.2] - 2026-12-22

### Security
- **Cross-Provider Credential Routing Fix (`model_discovery.py`):** Menambahkan cabang eksplisit untuk `groq`, `zai`, dan `cloudflare` (dengan validasi ketat regex `account_id`) serta fail-closed `return []` untuk provider tak dikenal agar API key Z.AI / token Cloudflare tidak pernah terkirim ke endpoint Groq.
- **Private Atomic Cache Persistence (`model_discovery.py`, `model_probe.py`):** Menegakkan izin direktori `0o700` dan file `0o600` melalui `tempfile.mkstemp` + `os.fchmod` + `os.fsync` + `os.replace`, serta membersihkan alasan error (`_classify_probe_error`, `_sanitize_reason`) agar pesan exception mentah tidak tersimpan di cache.
- **Fail-Closed Cache Parsing & Unified 429 Detection (`model_probe.py`, `app.py`):** Menambahkan helper `_safe_int` / `_safe_float` untuk mencegah crash pada nilai cache korup/non-finite (`NaN`/`Inf`), serta menyatukan deteksi HTTP `429` (`_is_rate_limit_error`) antara pencatatan pasif dan probe manual Stage B.
- **Optional History Permission & Workspace Hardening (`permissions.py`, `agent_tools.py`):** Menambahkan scope `"history"` (default-deny) di `ProviderPermissionManager.ALLOWED_PERMISSIONS` dengan parameter opt-in `require_history_permission=False` pada `build_readonly_agent_registry()` agar kompatibilitas penuh terjaga; menambahkan `model_probe_cache.json` & `model_discovery_cache.json` ke `_SENSITIVE_NAMES`, membatasi query `history_search` ke 200 karakter, serta membatasi pembacaan `read_workspace_file` maksimal 2 MB.
- **Python Sandbox Defense-in-Depth (`storage/file_storage.py`):** Meresolve `os.path.realpath()` sebelum mengecek `/dev/null` (mengganti prefix `/dev/`), memblokir `socket.getaddrinfo` dan `socket.sendmsg`, serta menjalankan interpreter sandbox dengan flag isolasi `-I`.

### Fixed
- **CLI Usage Hint (`app.py`):** Memperbarui pesan penggunaan pada stderr untuk argumen tidak dikenal menjadi `Penggunaan: cyhoedduss [setup | --new | --help]`.

### Tests
- Menambahkan `tests/test_security_hardening_v282.py` (7 tes regresi keamanan baru) dan memperbarui assertion `ALLOWED_PERMISSIONS` pada `tests/test_provider_permissions.py`.

## [2.8.1] - 2026-12-22

### Fixed
- **Strict CLI Validation & Compact Status Dots (`77211ac`):** Menolak argumen CLI tak dikenal/typo (mis. `cyhoedduss setip`) dengan exit code `2` tanpa membuka aplikasi, serta meringkas label status model di menu menjadi simbol `●` berwarna (`MINT` tersedia, merah tidak tersedia/limit, `AMBER_GOLD` belum diuji).
- **OpenRouter Alias Filtering:** Menyaring ID alias internal berawalan `~` (mis. `~z-ai/glm-latest:free`, `~recursive/flint-latest:free`) di `model_discovery.py` agar tidak muncul sebagai kandidat yang pasti gagal validasi.
- **Real-Time Web Search Guidance & `search_storage` Cap:** Menambahkan arahan di `native_hint` `agent_loop.py` agar pertanyaan dinamis/terkini memprioritaskan `web_search` / `read_url`, serta membatasi `search_storage` maksimal 2x per giliran (`[STORAGE_SEARCH_LIMIT]`).

## [2.8.0] - 2026-12-22

### Added
- **Candidate Model Badges & Manual Probe (`0216191`):** Menampilkan `new_candidates` dari `model_discovery_cache.json` dengan badge berwarna (`[baru]` `AMBER_GOLD`, `[promoted]`/`[utama]` `MINT`, `[chat-only]` `BRONZE_GOLD`, `[gagal]`) di `_menu_model()` (termasuk `cloudflare`) dan `/model list`, serta tombol manual **`P`** untuk uji 2 tahap (chat smoke test + dummy tool call `ping`).
- **Isolated Probe & Passive Reputation Cache (`src/cyhoedduss/providers/model_probe.py`):** Cache terpisah `~/.config/cyhoedduss/model_probe_cache.json` dengan TTL per status (`promoted`/`preferred` 7 hari, `chat_only` 3 hari, `failed` 24 jam). Kandidat otomatis naik ke `[promoted]` setelah lolos chat + tool calling dari pemakaian nyata, lalu ke `[utama]` di depan `_fallback_models_for()` setelah `>=10` sukses, `>=2` tool OK, dan rasio sukses non-429 `>=95%` — **tanpa pernah mengganti `default_model`**.

### Fixed
- **Premature Passive Promotion & HTTP 429 Immunity:** Memisahkan pencatatan `tool_ok` pada hop perantara dari `chat_ok` (hanya diset saat jawaban teks akhir non-kosong berhasil kembali), menahan error tunggal non-429 pada status `untested` (`[baru]`) hingga 3 gagal beruntun, serta memastikan HTTP `429` tidak pernah menurunkan reputasi model.
- **Test Cache Isolation:** Mengisolasi `app._discovery_cache_path` pada `tests/test_openrouter_app_integration.py` agar suite pengujian tidak terpengaruh cache live Termux.

## [2.7.0] - 2026-12-22

### Added
- **Hybrid Model Discovery & 24h Cache (`8f9e69c`, `b7bcc25`):** Tambah `src/cyhoedduss/providers/model_discovery.py` untuk menyaring model chat/agent kompatibel di **semua 5 provider HTTP** (`gemini`, `openrouter`, `groq`, `zai`, `cloudflare`) menggunakan endpoint metadata `GET /models` (0 token) dengan cache persisten 24 jam (`~/.config/cyhoedduss/model_discovery_cache.json`). Model yang sudah pensiun (mis. `meta/muse-ember-1.1:free`) otomatis dilewati dari `_fallback_models_for()` dan `_cross_provider_candidates()`, sementara kandidat baru diisolasi di `new_candidates` (tidak disisipkan otomatis). Fitur `generate_image` tetap terpisah di `image_gen.py` (Cloudflare Workers AI + AI Horde).
- **Automatic Cross-Provider Fallback (`9c33d6b`):** Aktif secara default tanpa perintah `/` baru; saat semua model pada satu provider mengalami kegagalan sementara/429, MNEMOS otomatis mencoba satu hop ke provider HTTP lain yang memiliki kredensial di Vault terbuka (`gemini` → `groq` → `openrouter` → `cloudflare` → `zai`), tanpa mengubah `selected_provider`/`selected_model`.
- **Cooldown Status & Rate-Limit Header Parsing (`a5cc7ac`):** Ekstraksi `Retry-After` / `X-RateLimit-Reset` di semua 5 provider HTTP (`transport.py`, `cloudflare_transport.py`), baris `Cooldown model : ...` di `/status`, serta pembaruan label `Status MNEMOS:`.

### Changed / Performance
- **Intent-Scoped Lazy Tool Schemas (`4770e71`):** Memangkas schema tool awal menjadi 5 tool dasar (`get_current_time`, `web_search`, `read_url`, `memory_search`, `history_search`) dengan pemisahan tool storage dasar vs manajemen, sehingga penggunaan token prompt turun signifikan pada provider free-tier.
- **Pre-Flight Token Estimate (`49e14bf`):** Estimasi token sebelum kirim permintaan untuk `groq` (`4_500`) dan `cloudflare` (`6_000`) dengan kompresi darurat otomatis pada giliran riwayat lama agar terhindar dari HTTP 413/TPM error.
- **Adaptive `read_url` Excerpt Limits & TTL LRU Cache (`46acc50`):** Batas kutipan per-provider (`gemini`/`openrouter`: 3.500, `zai`: 3.000, `cloudflare`: 2.000, `groq`: 1.500 karakter) serta cache LRU in-memory (`web_search` 5 menit, `read_url` 15 menit, maks. 50 entri).
- **Adaptive Tool Budgets, History Compaction & 429 Fast-Fallback (`9a5e847`, `89f0d3d`):** Batas panggilan tool adaptif per langkah, kompresi riwayat terstruktur yang mempertahankan `call_id` & `thought_signature`, nudge `[LANGKAH TERAKHIR]`, fast-fallback langsung pada HTTP 429 tanpa `retry_after` (dengan cooldown 60 detik).

### Fixed
- **Gemini `retry_after` & Transient Diagnostics (`28844f9`):** Meneruskan `retry_after` pada mode non-stream dan stream Gemini serta menampilkan alasan singkat error transient saat fallback.

## [2.6.0] - 2026-12-21
### Added
- **DeepSeek Web remote sessions:** Tambah `/ds-sessions`, `/ds-use`, `/ds-new`, dan `/ds-delete` untuk membaca/melanjutkan/menghapus sesi langsung dari `chat.deepseek.com` tanpa menyimpan riwayat lokal Cyhoedduss (`84f4f73`).

### Fixed
- **DeepSeek Web defaults & SSE cleanup:** Aktifkan default `search_enabled` dan `thinking_enabled`, terapkan instruksi jawaban Bahasa Indonesia, deduplikasi snapshot SSE, dan tekan delta `THINK`/`SEARCH` tanpa path eksplisit (`5467667`, `a11bedc`).
- **Gemini transport & decoding:** Pertahankan `groundingMetadata` pada mode streaming, lempar `ProviderHTTPError` dengan kode status + diagnostic di streaming, saring part `thought: true`, tambahkan diagnostik `finishReason`, naikkan timeout default ke `90s`, dan tambahkan `line.rstrip("\r\n")` di `_iter_sse_data()`.
- **OpenRouter test hygiene:** Perbaiki `RuntimeWarning` coroutine `perform_probe` yang tidak di-await di `tests/test_openrouter_refresh_cooldown.py`.

## [2.5.1] - 2026-12-21

### Added
- **Gemini Multi-Turn `thoughtSignature` Replay (`0c95dd4`)**: `NativeToolCall.thought_signature` dan `ProviderRequest.tool_history` di `models.py`, ekstraksi `fc.id` + `part.thoughtSignature` serta encoding `model` → `user` (`functionCall`/`functionResponse`) berurutan di `gemini.py`, dan aktivasi terukur di `agent_loop.py` hanya saat `thought_signature` dikembalikan (provider lain tetap `tool_history=()`).
- **Katalog Model Gemini (`cb85b90`)**: menambahkan `gemini-flash-lite-latest` dan `gemini-helium` ke `WEB_SEARCH_MODELS` dan `VERIFIED_GEMINI_MODELS`.

### Changed
- **PowerBrain Native `httpx` (`1fc69ab`)**: migrasi ke klien `httpx` langsung tanpa `tgpt` dan tanpa kredensial pengguna.
- **Auto-Detect Reasoning Effort (`5ec5afc`)**: pengaturan reasoning otomatis pada `zai`, `cloudflare`, dan `openrouter` (`compatibility.py`, `transport.py`).

## [2.5.0] - 2026-12-20

### Added
- **Hermes Classic CLI UI** dan perbaikan navigasi `/back` (`46e8266`).

## [2.4.0] - 2026-12-20

### Added
- **Web Chat UI Cascade Wave & Gemini Top-Pin**: animasi masuk 105ms dengan live Markdown rendering (`appendLiveMarkdownLine`), `interactive-widget=resizes-content`, header terkunci di atas saat keyboard Android buka/tutup, spacer dinamis yang menyusut otomatis, dan reuse 1 tab Chrome Android.
- **Curses & Plain UI Line-by-Line Reveal (45ms)**: tampilan streaming baris demi baris bebas jitter di Curses dan Plain UI.
- **Curses UI Top-Pin + Slide-Up & Gold Input**: prompt `❯ ` meluncur mulus ke baris atas (~220ms, 60 FPS cubic ease-out) dengan teks input berwarna emas MNEMOS.
- **Slash Command Styling**: warna emas MNEMOS `#ffd700` dan penghapusan tombol `Salin` pada output slash/info di Web UI.

### Fixed
- **Agent Loop (`agent_loop.py`)**: parser XML `<tool_call>` (`<function=...><parameter=...>` dan `<arg_key>/<arg_value>` serta JSON di dalam `<tool_call>`), filter sanitasi blok `[TOOL_CALL:]` / `[TOOL_RESULT ...]` yang bocor, dan cegah dobel indikator `⚙ Menjalankan tool:` saat loop breaker aktif.
- **Non-Gemini Streaming Providers (`transport.py`, `cloudflare_transport.py`)**: akumulasi `delta.tool_calls` di streaming SSE untuk Groq, Z.AI, dan Cloudflare; header `User-Agent`, `stream_options` aman saat `tools` aktif, dan kode status HTTP jelas di Groq.
- **Curses UI Resize (`terminal_ui.py`)**: baca ukuran PTY live via `os.get_terminal_size()`, batalkan animasi slide saat resize, dan paksa `clearok(True)` + `clear()` agar layar tidak terpotong saat keyboard ditutup.
- **Web Chat Exit & Test Stability**: penanganan `KeyboardInterrupt` bersih di `_run_web_chat()` dan perbaikan anti-flake `socket.sendall()` pada `test_web_chat_media.py`.

## [2.3.4] - 2026-12-19

### Ditambahkan
- **Animasi transisi *60 FPS Pure-Star RGB Wave* (`app.py`)**: upgrade `_play_diamond_loader()` menjadi 11 bintang `✦` tetap (tanpa ganti simbol atau toggle `bold`), gradasi 3-stop Truecolor RGB ke gold cerah MNEMOS `(255, 215, 0)` dengan kilau putih-emas `(255, 242, 185)`, gelombang Gaussian lebar (`sigma² = 4.2`), dan kurva *cubic ease-in-out* pada `interval=0.016s`.
- **Streaming *ease-out* & polish lintas antarmuka (`web_chat`, `terminal_ui.py`, `plain_terminal_ui.py`)**:
  - **Web Chat**: kurva `requestAnimationFrame` *ease-out* tanpa cap kaku, `stream_text_smooth()` untuk mode Agent/web-search, guard `wasNearBottom` sebelum pembaruan DOM, polling adaptif, dan kursor emas tipis berdenyut (`▌`).
  - **Curses Terminal UI**: kurva `_stream_ease_out_step()` + kursor emas live, fungsi `_wrapped_lines_and_colors()` satu lintasan, dan redraw parsial satu baris `_fast_redraw_stream_line()` tanpa `screen.erase()` selama masih di baris wrap yang sama.
  - **Plain Terminal UI**: *pure forward-append* Markdown/token colorizer dengan *coalescing* ANSI, aksen gold cerah khas MNEMOS (`\033[38;5;220m`) pada `/status`, header, daftar perintah, dan `[N]`, serta *hanging indent* rapi (`_wrap_hanging_plain()`) untuk `/status`, `/skill list`, dan `/storage list`.

### Diperbaiki
- **Truncation Curses saat keyboard Termux muncul (`terminal_ui.py`)**: menambahkan `_sync_real_terminal_size()` dengan `curses.resizeterm()` agar ukuran layar selalu tersinkronisasi saat soft-keyboard berubah tinggi.
- **Duplikasi baris wrap di Plain UI (`plain_terminal_ui.py`)**: menghapus pola `\r\033[K` pada teks yang membungkus baris layar ponsel dan menjaga warna token yang terpotong antar-chunk (`_in_num_prefix`, `_pending_star`).
- **Stabilitas Telegram Bot (`telegram_bot/conversation_ui.py`, `app.py`)**: menonaktifkan *text streaming* berbasis `editMessageText` agar tidak terkena batas rate-limit Telegram Bot API sambil mempertahankan indikator aktivitas `⚙` secara live dan status *typing*.

## [2.3.3] - 2026-12-18

### Ditambahkan
- **Animasi transisi *Pulse Diamonds* (`app.py`)**: loader 2 baris rata tengah tepat di bawah header dengan warna gold terang (`\033[38;5;220m`) selaras garis header, membersihkan layar sebelum animasi, serta berjalan mulus (kursor disembunyikan saat animasi) saat menyiapkan Vault, setelah Vault terbuka, sebelum memasuki percakapan, dan saat keluar (`0` atau `Ctrl+C`).

### Diperbaiki
- **Auto-kirim gambar hasil `generate_image` di Telegram (`app.py`)**: mengekstrak helper `_flush_telegram_generated_images()` dan memanggilnya di jalur *streaming* (sebelum early `return`) maupun non-*streaming*, lengkap dengan fallback `generated/<nama_file>` dan pemberitahuan error bila gagal.
- **UX mulai & tutup Telegram Bot (`app.py`)**: menampilkan `"Menghubungkan ke Telegram Bot..."` sebelum `get_me()` dan menurunkan timeout polling `get_updates` dari `25` ke `15` detik.

## [2.3.2] - 2026-12-18

### Keamanan
- **Hardening sandbox Python (`run_storage_python`)**: memblokir impor langsung `from os import execv/fork/...` di AST guard, menutup event runtime `os.exec`, `os.fork`, `os.forkpty`, dan `os.popen` di `sys.addaudithook`, serta memperbaiki bug prioritas operator pada `_SITE_ALLOW`.
- **Proteksi SSRF & batas ukuran unduhan AI Horde (`image_gen.py`)**: memvalidasi URL gambar dengan `_is_safe_public_url()` dan membatasi unduhan *streaming* maupun hasil *decode* base64 maksimal 10 MB.
- **Validasi header ketat di `/api/upload` Web Chat (`handlers.py`)**: menolak `Transfer-Encoding`, duplikat `Content-Length`, `Content-Type` selain `application/json`, serta memeriksa kelengkapan body sambil mempertahankan status `413 file_too_large`.
- **Verifikasi rantai symlink di `save_stream()` (`file_storage.py`)**: mencegah penulisan keluar `cyhoedduss-storage` lewat symlink pada folder `uploads/` atau subfolder.
- **Pembatasan path `/image` CLI di storage MNEMOS (`app.py`)**: `/image <path>` dan `/image open <path>` menolak file maupun symlink yang mengarah ke luar `cyhoedduss-storage` (Web Chat 📎 dan Telegram tetap bebas).

## [2.3.1] - 2026-12-18

### Ditambahkan
- **Aksen emas & *hanging indent* di chat CLI**: nomor urut (`[1]`, `[2]`, ...) dan label di sebelah kiri `:` kini berwarna emas tebal dengan perataan baris lanjutan otomatis lurus di bawah awal nilai.
- **UX `/image` khusus storage MNEMOS**: perintah `/image list`, `/image last`, `/image open <nomor|last>`, dan pemilihan pakai nomor (`/image <nomor> [pertanyaan]`) khusus memindai `/sdcard/Download/cyhoedduss-storage` (termasuk `generated/`), lengkap dengan deduplikasi case-insensitive Android FUSE.
- **Upload media & preview gambar di Web Chat**: tombol lampiran **📎** untuk gambar (langsung ke Vision) dan file dokumen (tersimpan ke `cyhoedduss-storage/uploads/` dengan badge konfirmasi emas dan hint path otomatis untuk Agent), serta preview **`<img>`** inline untuk gambar hasil `generate_image` melalui route aman `GET /api/file/<path>?token=...`.

### Diperbaiki
- **Perataan `/status`**: penambahan 1 spasi pada `Izin Smart Memory  :` agar seluruh tanda `:` sejajar sempurna.
- **Path `generated/` & `uploads/`**: fallback otomatis ke `generated/<nama_file>` pada `get_web_file()` dan penyertaan awalan `uploads/` pada respons `on_web_upload()`.

## [2.3.0] - 2026-12-18

### Ditambahkan
- **Multi-engine Web Search**: dukungan `auto`, `duckduckgo`, `tavily`, `brave`, dan `serper` dengan pilihan engine dari CLI (`/search engine`), menu setup, serta atribusi sumber (`Sumber (via <engine>):`).
- **Vault UI terkelompok**: tampilan kredensial Vault dikelompokkan rapi (`Provider AI`, `Browser / Search`, `Lainnya`) dengan garis pemisah emas CYHOEDDUSS dan perataan kolom rapi.
- **Dukungan Vision (multimodal)**: encoding gambar untuk `gemini`, `openrouter`, `groq`, `zai`, dan `cloudflare`; penerimaan foto di bot Telegram; serta perintah CLI `/image <path> [pertanyaan]`, `/image status`, dan `/image clear` lengkap dengan menu autocomplete `/`.
- **Generasi gambar (`generate_image`)**: integrasi Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`) dengan fallback otomatis ke AI Horde gratis dan pengiriman `sendPhoto` di Telegram.
- **Alias menu Telegram**: penambahan `/search_engine` ke `DEFAULT_TELEGRAM_COMMANDS` dan `_EXACT_COMMAND_MAP`.

### Diperbaiki
- **Resilience error transient (`503`)**: seluruh jalur `_chat()` (agent dan non-agent/`/search`) kini melalui `_send_with_resilience` (retry + fallback model otomatis).
- **Stabilitas terminal & error DDG**: penanganan `KEY_RESIZE` di UI `curses` dan pesan error jaringan DuckDuckGo (DNS/SSL/timeout) yang lebih jelas.
- **Perintah `/image` CLI**: perbaikan penggunaan `self.output(...)` serta import lokal `Path` dan `base64`.

## [2.2.0] - 2026-12-17

### Ditambahkan & Diperbarui
- **Telegram Bot Overhaul**: formatting Markdown ke HTML aman (dengan dukungan bold lintas baris, blok kode, dan fallback plain text), inline keyboard & `callback_query`, navigasi menu 1 pesan (`editMessageText`), pop-up `/` diringkas menjadi 7 perintah inti (`start`, `new`, `status`, `history_list`, `storage`, `ingat_daftar`, `help`), progressive streaming (`editMessageText`) + auto-refresh indikator `typing`, tombol hapus sesi (`🗑`), serta kirim/terima file storage (`/storage_send` file picker, batas unduhan 5 MB, dan konteks file aktif).
- **Curses UI & Plain Terminal UI**: tema seragam Amber Gold & Soft Sage, spinner Braille, deskripsi perintah `/` & Tab 2 kolom, riwayat input `Ctrl+P`/`Ctrl+N`, dukungan multi-baris `Alt+Enter`, pembersihan label provider dobel di Telegram, serta redesign header/panel status 2 kolom/pembatas menu/layar Vault di CLI.
- **Agent & Sinkronisasi Versi**: pengurutan 2 tahap *researcher-before-writer* pada `delegate_tasks`, pembaruan header `/help` menjadi `Daftar Perintah CYHOEDDUSS-MNEMOS:`, pembersihan `
` literal di ringkasan sesi Telegram, serta `_app_version_label()` yang membaca langsung dari `pyproject.toml`.

### Keamanan
- Termasuk pengerasan dari `v2.1.2`: perluasan sandbox `_audit` hook (`os.truncate`, `os.utime`, `os.chown`, `os.mkfifo`, `os.mknod`), perbaikan path subfolder pada `save_stream`, serta penulisan atomik `O_NOFOLLOW` (`0o600`) pada scheduler dan skills.

## 2026-12-16 — v2.1.1: Pengerasan Keamanan Sandbox, SSRF & Scheduler

- Memperbaiki pengecekan `os.open(..., flags)` pada `sys.addaudithook` di `src/cyhoedduss/storage/file_storage.py` agar akses tulis via integer flags ke luar `cyhoedduss-storage` (termasuk `lib/` dan `site-packages`) diblokir dengan `PermissionError`.
- Memperketat `audit_wrapper` sandbox Python untuk mencegat `os.listdir`, `os.scandir`, `os.symlink`, `os.link`, `socket.sendto`, dan `socket.bind`.
- Menambahkan validasi resolusi DNS (`socket.getaddrinfo`) serta penolakan kredensial URL pada `_is_safe_public_url` di `src/cyhoedduss/web_search.py` untuk mencegah DNS-based SSRF.
- Menonaktifkan izin `run_storage_python` pada tugas terjadwal (`_run_scheduled_prompt` memanggil `_build_agent_registry(allow_python_exec=False)` di `src/cyhoedduss/app.py`).
- Menambahkan pemindaian `.cyenc`/symlink direktori pada `move_item`, validasi rantai symlink pada `_write_for_agent_locked`, serta penulisan atomik (`O_EXCL` + `os.replace`) pada `src/cyhoedduss/storage/portable_crypto.py`.
- Menambahkan `tests/test_security_hardening_v21.py` (**841 passed, 3 skipped**).

## 2026-12-16 — v2.1.0: Hybrid Native Function Calling, Brankas .cyenc, & Autonomous Multi-Agent (Fase 1–3)

- **Hybrid Native Function Calling:** Dukungan tool calling native pada 5 provider (`gemini`, `groq`, `openrouter`, `zai`, `cloudflare`) dengan fallback otomatis di `AgentLoopRunner`.
- **Brankas File Portabel (`.cyenc`):** Enkripsi/dekripsi terisolasi dengan **AES-256-GCM + Scrypt** (`/brankas` & Menu `13`), terpisah dari Vault utama dan Agent AI.
- **Web UI Management Panels:** Panel kelola **Skill Agent** (editable & resettable `[bawaan]`), **Smart Memory** (cari/edit/hapus/approve), **Storage** (subfolder, preview, pulihkan/kosongkan `.trash/`), serta **Log Aktivitas Agent** (`Log ▸`).
- **Autonomous Agent & Multi-Agent Fase 1–3:** Subfolder bersarang (maks. 6 level), `create_storage_dir`, `move_storage_file`, `copy_storage_file`, `search_storage` (regex & nama file), `trash_storage_file` (soft-delete `.trash/`), `run_storage_python` (AST guard, `sys.addaudithook`, SHA-256, konfirmasi wajib `ya`), `delegate_tasks` paralel (hingga 4 sub-agen dengan `allow_python_exec=False` dan lock I/O), serta mode **Tugas Panjang** (`max_steps=12` + *Loop Breaker*).
- Menambahkan `PANDUAN_PENGGUNA.md`, menyelaraskan `README.md`, `pyproject.toml`, dan `installer.sh`, serta menghapus fallback eksekusi Python tanpa konfirmasi (`836 passed, 3 skipped`).

## 2026-12-14 — Folder Kerja Storage & Pemeriksaan File oleh Agent

- Menambahkan `src/cyhoedduss/storage/file_storage.py` (`FileStorageManager`) dengan folder kerja otomatis di `/sdcard/Download/cyhoedduss-storage` (tanpa enkripsi; mendukung teks/kode/PDF, gambar, dan arsip `.zip`/`.tar.gz`/`.tgz`) serta proteksi *path traversal* dan symlink.
- Menambahkan pengaturan global `storage_agent_access` (default `False`) di `src/cyhoedduss/config/manager.py` serta perintah `/storage list`, `/storage info`, dan `/storage access on|off|status` di `commands.py` & `app.py` (bagian `[File & Storage]` pada `/help`).
- Menambahkan tool `list_storage_files` dan `read_storage_file` di `src/cyhoedduss/agent_tools.py` agar Agent dapat memeriksa daftar dan isi file/dokumen saat `/storage access on`.
- Menambahkan panel **Storage** (`📁`, tombol **+** Upload *streaming* maks `50 MB`, dan tombol Download) di `src/cyhoedduss/web_chat/`.
- Menambahkan `tests/test_file_storage.py` (800 passed, 3 skipped; terverifikasi langsung di Termux dengan `powerbrain`).

## 2026-12-14 — Tugas Terjadwal ke Telegram & Subagent Terisolasi (Opsi 5)

- Menambahkan `src/cyhoedduss/scheduler.py` (`ScheduleManager` dan `parse_schedule_spec`) untuk menjadwalkan tugas otomatis (`daily@HH:MM`, `every:<N>m/h`, `once@YYYY-MM-DD HH:MM`) dengan eksekusi terisolasi via `AgentLoopRunner` dan pengiriman hasil ke Telegram (`TelegramBotClient.send_message`).
- Menambahkan perintah `/schedule` (`list`, `add`, `run`, `tick`, `pause`, `resume`, `delete`) di `commands.py` & `app.py`, serta opsi CLI `--run-due-jobs` untuk eksekusi terjadwal di Termux.
- Menambahkan tool `delegate_task` di `src/cyhoedduss/agent_tools.py` untuk menjalankan subagent terisolasi (*max 3 langkah, read-only, anti-rekursi*) dan mengembalikan ringkasan finalnya ke agen utama.
- Menambahkan `tests/test_scheduler_and_subagent.py` (793 passed, 3 skipped; terverifikasi langsung di Termux dengan pengiriman Telegram).

## 2026-12-14 — Context Compression & Micro-Compaction (Opsi 4)

- Menambahkan `src/cyhoedduss/context_compression.py` (`compress_history_context` dan `compact_tool_working_message`) untuk kompresi konteks deterministik tanpa biaya token tambahan.
- Memperbarui `app.py::_chat` agar menjaga 6 giliran terbaru tetap utuh dan meringkas giliran awal ke `[Ringkasan Percakapan Awal]` saat ukuran riwayat melewati `12.000` karakter, serta menambahkan perintah `/compact` untuk memantau statistik penghematan.
- Memperbarui `AgentLoopRunner` (`src/cyhoedduss/agent_loop.py`) agar pertanyaan asli pengguna dan hasil tool terbaru tidak terpotong saat terjadi multi-langkah tool calling.
- Menambahkan `tests/test_context_compression.py` (790 passed, 3 skipped; terverifikasi langsung di Termux).

## 2026-12-13 — Reusable Skills / SKILL.md (Opsi 3)

- Menambahkan `src/cyhoedduss/skills.py` (`SkillManager`) untuk mengelola panduan prosedur *reusable* (`SKILL.md` dengan frontmatter YAML) di `<config_dir>/skills/<nama>/SKILL.md`, lengkap dengan validasi slug, batas ukuran, dan antrean persetujuan kandidat (`propose`/`approve`/`reject`).
- Menambahkan perintah `/skill` (`list`, `create`, `show`, `use`, `clear`, `pending`, `approve`, `reject`, `delete`) di `commands.py` & `app.py`, serta menyisipkan katalog ringkas skill saat `/agent on` dan instruksi skill aktif saat `/skill use`.
- Menambahkan tool `skill_view` dan `skill_propose` di `src/cyhoedduss/agent_tools.py` serta pengujian di `tests/test_skills.py` (786 passed, 3 skipped; terverifikasi langsung dengan `powerbrain`).

## 2026-12-13 — Toolset Bawaan Aman untuk Termux (Opsi 2A)

- Menambahkan `src/cyhoedduss/agent_tools.py` dengan 6 tool *read-only* aman (`web_search`, `read_url`, `memory_search`, `history_search`, `list_workspace_files`, dan `read_workspace_file`) beserta proteksi SSRF, *anti-path-traversal*, blokir file sensitif (`vault.json`, `*.db`, `.env*`, `*.key`), serta penghormatan izin `/provider memory on`.
- Menghubungkan daftar `Sumber:` otomatis dari `web_search` / `read_url` ke tampilan chat di `app.py` dan menambahkan `tests/test_agent_tools.py` (784 passed, 3 skipped).

## 2026-12-13 — Agent Tool Loop (Opsi 1)

- Menambahkan `src/cyhoedduss/agent_loop.py` (`ToolSpec`, `ToolRegistry`, `parse_tool_call`, dan `AgentLoopRunner`) untuk mendukung eksekusi *multi-turn tool calling* lintas provider dengan `max_steps=4` dan gerbang `requires_confirmation`.
- Menambahkan perintah `/agent on`, `/agent off`, dan `/agent status` di `commands.py` & `app.py` (default `OFF`, dikecualikan untuk `deepseek_web`), beserta 2 tool *read-only* awal (`get_current_time` dan `get_system_status`).
- Menambahkan `tests/test_agent_loop.py` dan terverifikasi penuh (781 passed, 3 skipped) serta diuji langsung dengan `powerbrain`.

## 2026-12-13 — Smart Memory v2 (Patch, Pencarian Cerdas, Ekstrak AI, & Backup UI)

- Menambahkan aksi `[PATCH]` otomatis & `/ingat patch NOMOR TEKS` untuk memperbarui memori lama tanpa duplikat, dilengkapi normalisasi sinonim/stopword pada `_find_patch_target`.
- Meningkatkan *offline retrieval* Smart Memory dengan *stemming* ringan Indonesia/Inggris, ekspansi sinonim, dan *fallback* trigram, serta menambahkan `/history search TEKS` untuk pencarian pesan lintas sesi.
- Menambahkan ekstraksi kandidat berbantuan AI (`/ingat ekstrak` dan toggle opt-in `smart_memory_ai_extract` di menu Smart Memory & `ConfigManager`).
- Menambahkan menu UI untuk Backup & Restore Smart Memory terenkripsi (`export_encrypted` / `import_encrypted`, termasuk validasi record `history_link`).
- Validasi lengkap: 777 passed, 3 skipped; terverifikasi langsung di CYHOEDDUSS.

## 2026-12-13 — Kontinuitas Proyek, Resume Lintas Provider, & /help Mobile-Friendly

- Menambahkan pemilih sesi sebelum masuk chat, `allow_cross_provider=True` pada `HistoryManager.add_exchange`, perintah `/new`, `/history rename`, `/project` (`create`, `select`, `decide`, `task`, `done`, `ask`, `resolve`), serta daftar bernomor `[1], [2]` untuk `/history` dan Memory Manager.
- Mengelompokkan tampilan `/help` agar rapi di layar terminal sempit.

## 2026-12-13 — Status Antarmuka Percakapan Aktif di Menu Utama & /status

- Menambahkan helper `_conversation_ui_label()` di `src/cyhoedduss/app.py` untuk menampilkan antarmuka percakapan aktif (`Plain Terminal UI`, `Curses UI`, `Web Chat`, atau `Telegram Bot`) pada menu utama (`_show_main_menu`) dan laporan status (`_status` / `/status`).
- Menambahkan pengujian regresi di `tests/test_app.py` (69 passed; 774 passed, 3 skipped pada seluruh suite) dan terverifikasi langsung di CYHOEDDUSS.

## 2026-12-13 — Antarmuka Percakapan Telegram Bot

- Menambahkan paket `src/cyhoedduss/telegram_bot/` (`TelegramBotClient`, `TelegramConversationUI`, `split_telegram_message`, `DEFAULT_TELEGRAM_COMMANDS`, dan `translate_telegram_command`) berbasis `httpx` *long-polling* dengan TLS aman, *whitelist* `telegram_allowed_user_id`, dan pemecahan pesan otomatis hingga 4000 karakter.
- Menambahkan **Telegram Bot** sebagai opsi antarmuka percakapan ke-4 di `app.py` (Menu `7 -> 4` & `7 -> 5` untuk konfigurasi token terenkripsi di Vault `telegram_bot` dan User ID Telegram, serta perintah `/ui telegram`), lengkap dengan registrasi 33 perintah menu `/` (`setMyCommands`) dan penerjemah alias perintah tanpa mengubah perintah di antarmuka lain.
- Memperbarui `src/cyhoedduss/commands.py` dan `src/cyhoedduss/config/manager.py` untuk mendukung `conversation_ui="telegram"` dan `telegram_allowed_user_id`.
- Menambahkan pengujian unit dan integrasi di `tests/test_telegram_bot.py` serta validasi di CYHOEDDUSS Termux + Telegram.

## 2026-12-13 — Web Search Client-Side Lintas Provider & Pembaca Isi Link

- Menambahkan `src/cyhoedduss/web_search.py` (`DuckDuckGoWebSearchClient`) untuk pencarian web *client-side* melalui DuckDuckGo HTML serta pembaca isi halaman web (`fetch_page`) dengan proteksi SSRF (`_is_safe_public_url`), batas ukuran konten 500 KB, dan ekstraksi teks bersih otomatis untuk 2 hasil teratas maupun URL eksplisit dalam prompt.
- Memperbarui `src/cyhoedduss/app.py` agar seluruh provider (termasuk Gemini dan Groq, menggantikan jalur *native search*) memakai pencarian web *client-side* dan menampilkan sumber URL, sambil tetap mengecualikan `deepseek_web`.
- Menambahkan pengujian di `tests/test_web_search_client.py` dan memperbarui `tests/test_app.py` (73 passed).
- Validasi lengkap: 764 passed, 3 skipped; pengujian langsung di CYHOEDDUSS dikonfirmasi berhasil.

## 2026-12-13 — Integrasi Smart Memory Lintas Provider (Kecuali DeepSeek Web)

- Mengamankan `CoreEngine` agar meneruskan `memory_context` ke seluruh provider yang mendukung `system_instruction` (`powerbrain`, `gemini`, `groq`, `openrouter`, `zai`, `cloudflare`, `aihorde`) saat izin `memory` diaktifkan, dan memblokir `deepseek_web` secara eksplisit.
- Menolak pengaktifan Smart Memory untuk `deepseek_web` di `app.py` serta menampilkan status Smart Memory seluruh provider (termasuk tanda provider aktif dan status `TIDAK DIDUKUNG` untuk `deepseek_web`) pada menu dan perintah status.
- Menambahkan pengujian terintegrasi pada `tests/test_smart_memory_providers_integration.py` (10 passed).
- Validasi lengkap: 759 passed, 3 skipped; tampilan menu dan status di CYHOEDDUSS dikonfirmasi berhasil.

## 2026-12-13 — Integrasi Model Gratis OpenRouter

- Mengaktifkan kebijakan routing *model-aware* pada `OpenRouterHTTPTransport`: model `:free` / `openrouter/free` memakai `data_collection: "allow"`, sedangkan model berbayar tetap terkunci dengan `data_collection: "deny"` dan `zdr: True`.
- Menambahkan 9 model `:free` terverifikasi ke `VERIFIED_OPENROUTER_MODELS` di `app.py` (`openrouter/free`, `meta/muse-ember-1.1:free`, `google/gemma-4-26b-a4b-it:free`, `nvidia/nemotron-3-ultra-550b-a55b:free`, `nvidia/nemotron-3.5-super-vl:free`, `nvidia/nemotron-3.5-lightning:free`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`, `liquid/lfm-3-1.7b:free`, dan `recursive/flint-v1.1:free`).
- Mengaktifkan menu pemilihan model OpenRouter beserta opsi refresh ketersediaan (`R`), catatan non-ZDR untuk model gratis, serta izin `persona` untuk OpenRouter.
- Menyesuaikan batas `max_tokens` probe (`256`) dan timeout (`45` detik) untuk OpenRouter agar model *reasoning* dapat diuji dengan andal.
- Validasi lengkap: 749 passed, 3 skipped; pengujian langsung di CYHOEDDUSS dikonfirmasi berhasil.

## 2026-12-10 — Smart Memory UI dan Perbaikan Validasi Kandidat

- Menambahkan Smart Memory sebagai pilihan nomor 4 pada menu utama.
- Memindahkan Status Sistem ke nomor 5 dan Bantuan ke nomor 6.
- Menambahkan submenu untuk status, aktivasi, penonaktifan,
  dan pengelolaan kandidat Smart Memory.
- Menangani ID kandidat yang tidak ditemukan saat persetujuan
  agar menghasilkan pesan kesalahan yang jelas tanpa menghentikan
  percakapan.
- Menambahkan pengujian regresi untuk memastikan percakapan tetap aktif
  setelah ID kandidat yang tidak valid diberikan.
- Validasi lengkap: 667 passed, 3 skipped.
- Pengujian langsung di CYHOEDDUSS dikonfirmasi berhasil.


## 2026-11-30 — Integrasi Provider Z.ai

- Menambahkan adapter dan transport resmi Z.ai.
- Menambahkan `glm-4.5-flash` dan `glm-4.7-flash` ke katalog pilihan.
- Menggunakan Credential Vault untuk API key.
- Mengizinkan Persona untuk provider Z.ai.
- Smart Memory tetap tidak diaktifkan.
- `glm-4.7-flash` tetap berstatus menunggu retest karena HTTP 429.
- Menambahkan tes offline dan catatan audit integrasi.

## 2026-11-30 — Cloudflare Workers AI dan Refresh Ketersediaan Provider

- Menambahkan integrasi Cloudflare Workers AI melalui Credential Vault
  dengan kredensial khusus Account ID dan API Token.
- Menyetujui dua model Cloudflare untuk rilis ini:
  `@cf/zai-org/glm-4.7-flash` dan `@cf/google/gemma-4-26b-a4b-it`.
- Mengizinkan Persona untuk provider Cloudflare; Smart Memory tetap
  tidak diaktifkan dan tidak dikirim ke provider.
- Menambahkan refresh ketersediaan berbasis probe chat terautentikasi
  untuk Gemini, Groq, Z.ai, dan Cloudflare.
- Status tersedia hanya diberikan setelah probe menghasilkan respons
  chat yang valid; model yang belum diuji tetap berstatus belum diuji.
- Mempertahankan OpenRouter sebagai integrasi tertunda untuk proyek
  mendatang tanpa mengubah kode dan konfigurasinya.

## 2026-11-29 — Roadmap 2 Evaluation & Improvement Completed

- Menyelesaikan pemeriksaan teknis utama Roadmap 2 berdasarkan
  cakupan dan bukti pengujian yang tersedia.
- Mengeluarkan integrasi Smart Memory dari runtime NEXT; modul
  historis tetap dipertahankan.
- Menambahkan enkripsi HISTORY berbasis Credential Vault.
- Menghapus HISTORY lama atas persetujuan pemilik proyek; HISTORY
  baru dimulai terenkripsi.
- Memperkuat pemeriksaan identitas path database dan validasi
  transaksi SEC-005.
- Rekap pengujian terkelompok: 458 passed, 3 skipped, 0 failed.
- Pengujian ulang database: 11 passed, 1 skipped; HISTORY encryption:
  6 passed. Hasil pengujian ulang tidak dihitung ganda.
- Mencatat keterbatasan hard-link Termux dan batasan SEC-005
  terhadap proses berbahaya dengan UID yang sama.
- Laporan: `docs/ROADMAP_2_COMPLETION_REPORT.md`.
- Tidak ada commit atau rilis yang dilakukan.


## 2026-11-28 — Roadmap 1 UI Refinement Completed

- Menambahkan TUI tiga zona berbasis curses khusus mode percakapan interaktif.
- Mempertahankan CLI lama untuk menu utama, pengaturan provider, dan Credential Vault.
- Mempertahankan streaming provider dan jalur non-interaktif.
- Menambahkan scrolling area percakapan, pembungkusan teks, pembaruan status,
  dukungan resize terminal, dan pemisahan warna pesan.
- Menambahkan dukungan suspend curses untuk input rahasia Credential Vault.
- Merapikan tampilan metrik waktu respons dan token tanpa baris kosong tambahan.
- Validasi terakhir: 11 tes UI, 34 tes aplikasi, dan 481 passed, 3 skipped
  pada seluruh test suite.
- Uji visual dan interaksi langsung dikonfirmasi benar oleh pemilik proyek.
- Laporan lengkap: `docs/ROADMAP_1_UI_REFINEMENT_COMPLETION.md`.
- Bug setelah penutupan ditangani melalui Bug Maintenance Lane terpisah;
  urutan roadmap tidak berubah.

## 2026-11-28 — Native Provider Streaming

- Menetapkan Standard Streaming Interface sebagai bagian permanen arsitektur NEXUS.
- Menambahkan CoreEngine.send_stream() dengan jalur Persona, permission, dan Vault yang sama dengan send().
- Gemini dan Groq menggunakan native Server-Sent Events (SSE).
- Provider tanpa native streaming tetap kompatibel melalui fallback adapter.
- Respons streaming dirakit menjadi respons lengkap beserta metadata penggunaan sebelum disimpan ke HISTORY.
- Kegagalan stream tidak memicu retry otomatis dan respons parsial tidak disimpan sebagai pertukaran lengkap.
- Terminal interaktif menampilkan chunk saat diterima; jalur non-interaktif tetap menggunakan send().

## 2026-11-28 — SMART MEMORY Ditunda

- Mengeluarkan SMART MEMORY dari ruang lingkup dan roadmap CYHOEDDUSS NEXUS v1.0.
- Mengembalikan Phase 7 ke System Testing & Security Hardening.
- Mengembalikan Phase 8 ke Release CYHOEDDUSS NEXUS v1.0.
- Spesifikasi SMART MEMORY lama dipertahankan sebagai arsip, bukan rencana implementasi aktif.
- Tidak ada aktivasi atau pengembangan SMART MEMORY; izin Memory provider tetap default-deny.
- Implementasi di versi mendatang memerlukan persetujuan eksplisit baru.


## 2026-11-27 — SMART MEMORY Dedicated Phase Before Release

- Menetapkan Phase 7 sebagai phase khusus implementasi lengkap SMART MEMORY.
- Menggeser System Testing & Security Hardening ke Phase 8.
- Menggeser Release CYHOEDDUSS NEXUS v1.0 ke Phase 9.
- Menetapkan SMART MEMORY sebagai release gate wajib sebelum v1.0.
- Mempertahankan pemisahan HISTORY, SYSTEM PERSONA, dan SMART MEMORY.
- Mempertahankan persetujuan global dan izin per-provider dengan default-deny.
- Menambahkan kriteria penerimaan persistence, retrieval, lifecycle, privacy,
  audit, integrasi, dan pemulihan setelah restart.

## 2026-11-27 — Provider Status and Registration

- Gemini and Groq ditetapkan sebagai provider aktif yang diprioritaskan.
- Model Gemini dan Groq dibatasi pada model yang memiliki bukti pengujian.
- OpenRouter ditunda, tidak didaftarkan otomatis, dan tidak ditampilkan
  sebagai provider aktif.
- Kode adapter, tes offline, dan seluruh catatan audit OpenRouter
  dipertahankan.
- Mencatat bukti pengujian API langsung Gemini dan Groq serta smoke test
  live NEXUS Groq dengan batasan kualifikasi yang jelas.
- Memperbarui dokumentasi keamanan, spesifikasi provider, dan roadmap.

## 2026-12-04 — Web Search for Gemini and Groq

- Menambahkan Web Search opsional untuk tiga model Gemini dan dua model
  GPT-OSS Groq yang telah disetujui.
- Menambahkan perintah `/search`, `/search status`, dan `/search off`;
  aktivasi hanya berlaku untuk satu pesan berikutnya.
- Gemini menggunakan Google Search Grounding dan mengekstrak sumber dari
  grounding metadata dengan validasi URL.
- Groq menggunakan `browser_search` pada jalur non-streaming.
- Menampilkan sumber pencarian yang dikembalikan provider.
- Menambahkan diagnostik HTTP Gemini yang disanitasi tanpa membocorkan
  isi respons mentah atau kredensial.
- Menambahkan tes regresi command, aplikasi, CoreEngine, Gemini, dan Groq.
- Uji live Gemini Search menerima HTTP 429 `RESOURCE_EXHAUSTED`;
  keberhasilan live Gemini Search tidak diklaim. Tier dan kuota proyek
  belum diverifikasi secara independen.
- OpenRouter tetap di luar cakupan. Tidak ada perubahan Smart Memory,
  Credential Vault, HISTORY, Persona, atau kebijakan kredensial.
- Laporan: `docs/WEB_SEARCH_COMPLETION_REPORT.md`.

## Unreleased
- Identitas dan misi CYHOEDDUSS ditetapkan.
- Termux, Python, Git, OpenSSL, HTTPX, dan Pytest disiapkan.
- Struktur direktori awal dibuat.
- Fungsi inti BRIDGE, SECURITY, dan HISTORY disepakati.
- Riwayat lokal per provider disimpan sampai dihapus pengguna.
- Provider gratis menjadi prioritas; daftar final menunggu pengujian.
- Antarmuka NEXUS mengikuti referensi pengguna.
- Penambahan fitur ditunda sampai v1.0 selesai.

## 2026-11-23 — Revisi Arsitektur Persona

- Menambahkan target Persona ke ruang lingkup v1.0.
- Menambahkan rancangan Provider Compatibility Layer.
- Menetapkan satu format Persona internal dengan adapter per provider.
- Memasukkan pekerjaan Persona ke Phase 0-8.
- Smart Memory tetap dikecualikan.

## 2026-11-23 — Smart Memory Scope Revision

- Memperbarui keputusan sebelumnya yang mengecualikan Smart Memory.
- Menetapkan Smart Memory sebagai target Phase 0-8 dan v1.0.
- Memisahkan Memory Manager dari History Manager.
- Memastikan pengguna mengendalikan data memorinya.

## 2026-11-23 — Credential Vault Security Implementation

- Added a dedicated Credential Vault separate from application configuration.
- Added authenticated encryption using Fernet.
- Added Scrypt-based passphrase key derivation.
- Added validation for vault data, provider identifiers, and credential sizes.
- Added restrictive vault and lock-file permissions.
- Added atomic vault replacement and filesystem synchronization.
- Added exclusive process-level locking to protect concurrent operations.
- Added protection against symbolic-link lock files.
- Added handling for uncertain storage commits.
- Added Credential Vault security and concurrency tests.
- Added tests for lock acquisition and release failure handling.
- Added validation tests for passphrase encoding and plaintext size limits.
- Verification: 105 tests passed; Python compilation and git diff checks passed.
- Credential Vault implementation checks completed; broader Phase 3 security audit remains in progress.

## 2026-11-23 — Request Validation

- Added centralized ProviderRequest validation.
- Added application-level limits for message, model, system instruction, and conversation ID fields.
- Added memory context type, item-count, per-item, and aggregate length validation.
- Added rejection of null characters and invalid UTF-8 text.
- Added request revalidation in CoreEngine before provider routing.
- Added dedicated request validation tests, including validation-before-routing coverage.
- Verification: 129 tests passed; Python compilation and git diff checks passed.

## 2026-11-24 — Configuration & Logging Security Audit

- Hardened configuration directory traversal using directory file descriptors and no-follow path opening.
- Added configuration file type, hard-link, permission, and size checks.
- Added strict JSON parsing, duplicate-key rejection, and configuration value validation.
- Added secure temporary-file creation, atomic replacement, and filesystem synchronization.
- Hardened audit directory and log-file access against symbolic links and hard links.
- Added validation of log rotation entries before permission changes and renames.
- Added best-effort restoration of original file permissions if rotation hardening fails midway.
- Added process-level locking for coordinated audit writes and rotation.
- Hardened forked-process lock reopening so a failed reopen cannot leave a stale inherited file descriptor.
- Added tests for configuration and logging security boundaries, failure handling, fork-lock recovery, and concurrent logging.
- Preserved before-and-after source snapshots and SHA-256 checksums in the audit archive.
- Verification: 164 tests passed; Python compilation and git diff checks passed.
- Limitations: advisory locks coordinate cooperating processes only; log rotation is not transactionally atomic against filesystem failures.
- Configuration and logging security audit implementation checks completed; broader Phase 3 security work remains in progress.

## 2026-11-24 — Provider Context Permission Foundation

- Added a centralized ProviderPermissionManager for Persona and Smart Memory.
- Added independent per-provider permissions with default-deny behavior.
- Integrated permission checks into CoreEngine before provider request dispatch.
- Restricted Smart Memory context to requests with both global enablement and provider-specific consent.
- Ensured provider unregistration clears associated permissions.
- Added tests for permission validation, isolation, revocation, Persona gating, Memory gating, and unregister cleanup.
- Permissions are currently process-local and reset to default-deny after application restart; secure persistence remains future work.
- Verification: 183 tests passed; Python compilation and git diff checks passed.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## 2026-11-28 — NEXUS v1.0 Verification and Documentation

- Mencatat hasil full suite clean-test: 470 passed, 3 skipped.
- Mencatat uji instalasi bersih dan percakapan provider yang dinyatakan lulus oleh pemilik proyek.
- Mencatat perbaikan loop menu Help dan Credential Vault beserta tes regresinya.
- Menegaskan SMART MEMORY dan backup/restore tidak termasuk ruang lingkup v1.0.
- Memperjelas SEC-004 sebagai keterbatasan enkripsi HISTORY at-rest dan SEC-005 sebagai risiko TOCTOU yang ditunda.
- Menambahkan dokumen status rilis dan batas kualifikasi provider.

## 2026-12-09 — CYHOEDDUSS-MNEMOS Integration Completion

- Mencatat penyelesaian integrasi Smart Memory ke CYHOEDDUSS dalam laporan MNEMOS terpisah.
- Menegaskan bahwa integrasi Smart Memory saat ini hanya untuk PowerBrain; provider lain tidak termasuk.
- Mendokumentasikan persetujuan eksplisit kandidat, izin provider default-deny, dan izin yang kembali OFF setelah restart.
- Mendokumentasikan pemisahan HISTORY dan Smart Memory serta lifecycle kunci yang terikat pada Vault.
- Mencatat penyelesaian `/help`, autocomplete slash, dan perbaikan bracketed paste.
- Mencatat verifikasi terakhir: 666 passed, 3 skipped; compileall dan git diff checks berhasil.
- `/copy` enhancement tetap ditunda; Roadmap 4 tidak menjadi pekerjaan aktif.
- Mempertahankan laporan audit Roadmap 3 sebelumnya sebagai catatan historis pra-integrasi.
