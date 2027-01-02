# CYHOEDDUSS-MNEMOS

> **"Satu Pikiran Lintas Model. Otonom Berkarya, Terkunci Aman di Genggamanmu."**

**CYHOEDDUSS-MNEMOS** adalah asisten AI pribadi yang otonom, berkesinambungan, dan sadar keamanan — berjalan ringan di **Android Termux**, nyaman digunakan lewat **Web UI**, serta dapat dikendalikan melalui **Terminal** dan **Telegram Bot**.

> 📖 Untuk panduan lengkap penggunaan Web UI, Terminal, dan seluruh fitur, baca **[PANDUAN_PENGGUNA.md](./PANDUAN_PENGGUNA.md)**.

## Pilar Utama

- **HYBRID NATIVE AGENT & MULTI-AGENT SYSTEM** — Mendukung pemanggilan *tool* native di 5 provider (`gemini`, `groq`, `openrouter`, `zai`, `cloudflare`) dengan fallback otomatis, mode **Tugas Panjang (12 langkah)** + *Loop Breaker*, serta `delegate_tasks` paralel hingga 4 sub-agen spesialis.
- **ISOLATED STORAGE SANDBOX & PYTHON RUNNER** — Agen bebas mengelola folder, file teks/kode, pencarian regex, hingga menjalankan script Python di `/sdcard/Download/cyhoedduss-storage` dengan perlindungan *AST guard*, runtime `sys.addaudithook`, hash **SHA-256**, dan **wajib konfirmasi `ya`**, plus *soft-trash* `.trash/`.
- **SMART MEMORY & REUSABLE SKILLS** — Memori jangka panjang lintas provider (`cyhoedduss_smart_memory` v2) dan sistem *Skill* prosedural (`SKILL.md`, termasuk 5 skill `[bawaan]` yang dapat diedit dan di-reset) yang bisa dikelola langsung dari sidebar Web UI.
- **SECURITY & PORTABLE BRANKAS (`.cyenc`)** — Credential Vault & SQLite history terenkripsi (`0o700`/`0o600`), proteksi SSRF, whitelist Telegram, serta enkripsi file mandiri **AES-256-GCM + Scrypt** (`/brankas`) yang terisolasi total dari Agent AI.

## Workspace proot (opsional)

Ketik `/python on` sekali. File storage yang namanya ditulis di skrip disalin otomatis (ditampilkan sebelum `ya`), dan hasil masuk ke `proot_out/`. Daftar folder atau nama file yang dirakit saat berjalan tidak terdeteksi; untuk itu pakai `/proot import <file>`, lalu baca sebagai `inbox/<nama>` (salinan; perubahan di `inbox/` tidak disimpan). Modul pendukung juga harus di-import dulu. Job tanpa file hasil dihapus otomatis; inbox dikosongkan dengan `/proot clean --inbox`.

## Instalasi Cepat di Termux (`v4.3.0`)
### 1. Instalasi Satu Baris (Direkomendasikan)
Jalankan perintah berikut di Termux untuk mengaktifkan izin storage dan memasang **CYHOEDDUSS-MNEMOS v4.3.0**:

    termux-setup-storage && pkg install -y curl && curl -fsSL https://github.com/cyhoedduss/cyhoedduss-mnemos/releases/download/v4.3.0/installer.sh -o installer.sh && bash installer.sh

### 2. Instalasi Manual dari Releases
1. Unduh `installer.sh` dari halaman **Releases (`v4.3.0`)**, lalu jalankan:

       bash installer.sh

2. Setelah selesai, jalankan aplikasi dari mana saja:

       cyhoedduss          # Buka Vault & lanjutkan sesi terakhir (auto-resume)
       cyhoedduss --new    # Mulai sesi percakapan baru
       cyhoedduss setup    # Buka menu pengaturan lengkap

3. Untuk memperbarui kode dari repo ini di perangkat yang sudah terpasang:

       cd ~/MNEMOS && git fetch origin master && git checkout -B master FETCH_HEAD

## Tata Cara Penggunaan

### 1. Vault & Pengaturan Awal (`cyhoedduss setup`)
1. Saat pertama kali menjalankan `cyhoedduss`, Vault Gate akan meminta Anda membuat Vault baru (passphrase minimal 10 karakter) sebagai kunci enkripsi Vault, History, dan Smart Memory.
2. Pada kunjungan berikutnya, masukkan passphrase untuk membuka Vault (`Vault: TERBUKA`).
3. Jalankan `cyhoedduss setup` kapan saja untuk mengakses 3 grup pengaturan:
   - **`[Percakapan & Sesi]`** (1–3): Mulai Percakapan, Riwayat & Sesi, Antarmuka Percakapan.
   - **`[Model, Memori & Alat]`** (4–9): Provider & Model, Smart Memory, Persona, Agent & Skill, Storage Kerja, Jadwal & Otomasi.
   - **`[Keamanan & Sistem]`** (10–12): Vault, Info Status, Bantuan.

### 2. Memasukkan Kredensial Provider
1. Buka `cyhoedduss setup` → **Vault** → **Simpan kredensial provider**, pilih provider (`gemini`, `groq`, `openrouter`, `zai`, `cloudflare`, atau `aihorde`), lalu masukkan API key/token.
2. Provider **`powerbrain`** dan **`aihorde`** (mode anonim) dapat langsung digunakan tanpa menyimpan API key.

### 3. Mengaktifkan Smart Memory & Agent
1. Di `cyhoedduss setup` → **Smart Memory**, aktifkan Smart Memory (atau backup/restore terenkripsi & kelola memori).
2. Di dalam percakapan, jalankan `/provider memory on` agar provider aktif dapat membaca konteks memori, dan `/agent on` untuk mengaktifkan Agent Tool Loop.

### 4. Perintah Penting (`/`)
Ketik `/help` di dalam chat untuk melihat daftar perintah lengkap:

- **`/help`** & **`/status`** — menampilkan daftar perintah terkelompok serta status provider, model, Vault, Smart Memory, Storage, dan UI aktif.
- **`/search`** / **`/search off`** — mengaktifkan atau menonaktifkan pencarian web *client-side* untuk giliran chat berikutnya.
- **`/history list`**, **`/history continue NOMOR`**, **`/history search TEKS`** — melihat daftar sesi lokal, melanjutkan sesi, atau mencari pesan lintas sesi.
- **`/project`** — mengelola konteks proyek lintas sesi (`/project create`, `/project decide`, `/project task`).
- **`/ingat TEKS`**, **`/ingat daftar`**, **`/ingat edit NOMOR TEKS`**, **`/ingat hapus NOMOR`**, **`/ingat hapus semua`**, **`/ingat pulihkan NOMOR`**, **`/ingat on|off`** — menyimpan otomatis, melihat, mengedit, menghapus, atau memulihkan memori jangka panjang.
- **`/agent on`** / **`/agent off`** / **`/agent status`** — mengaktifkan, mematikan, atau mengecek mode Agent Tool Loop (`web_search`, `read_url`, `memory_search`, `history_search`, `list_workspace_files`, `read_workspace_file`, `skill_view`, `skill_propose`, `delegate_task`, `delegate_tasks`, serta tool storage).
- **`/skill list`**, **`/skill use NOMOR`**, **`/skill create NAMA|DESK|ISI`**, **`/skill pending`**, **`/skill approve NOMOR`** — mengelola SOP/skill *reusable* (`SKILL.md`) beserta 5 skill `[bawaan]` *read-only*.
- **`/compact`** — memeriksa statistik dan menjalankan kompresi konteks pada sesi aktif.
- **`/schedule list`**, **`/schedule add NAMA|JADWAL|PROMPT`**, **`/schedule run NOMOR`**, **`/schedule tick`** — mengelola tugas terjadwal dengan pengiriman otomatis ke Telegram Bot.
- **`/storage list`**, **`/storage read NAMA|NOMOR`**, **`/storage write NAMA|ISI`**, **`/storage info`**, **`/storage access on|off|status`** — mengelola folder kerja `/sdcard/Download/cyhoedduss-storage` dan mengatur izin baca, tulis, serta edit file teks/kode oleh Agent (`list_storage_files`, `read_storage_file`, `write_storage_file`, `edit_storage_file`, `create_storage_dir`, `move_storage_file`, `copy_storage_file`, `search_storage`, `trash_storage_file` ke `.trash/` tanpa hapus permanen, serta `run_storage_python` dengan konfirmasi `ya`).
- **`/ui plain|curses|web|telegram`**, **`/new`**, **`/back`**, **`/exit`** — berpindah antarmuka, memulai sesi baru, kembali ke menu, atau keluar.

## Pembaruan Utama v3.1.2

- **Dependensi `prompt_toolkit` (`pyproject.toml`):** menambahkan `"prompt_toolkit>=3.0"` agar *fresh install* lewat `installer.sh` otomatis memakai `HermesTerminalUI` tanpa jatuh ke `CursesConversationUI` lama.
- **Perbaikan Resize Hermes/Curses (`hermes_terminal_ui.py`):** menahan `_invalidate()` selama debounce `SIGWINCH` (`0.12s`), membatasi patch `previous_screen.height` hanya saat lebar terminal tidak berubah, dan menghapus `app.renderer.reset()` prematur agar status bar tidak terduplikasi saat keluar/masuk Termux (`full_screen=False` tetap dipertahankan).

### Sebelumnya (`v3.1.0`)

- **Kuota Harian OpenRouter di `/status` (`providers/openrouter.py`, `app.py`):** membaca `free_model_daily_requests` (`used`, `limit`, `remaining`) dan `limit_reset` dari `GET /api/v1/key`, menampilkan baris `Kuota Free Harian` (selaras pewarnaan Curses), serta menyembunyikan nilai `rate_limit` non-positif (`-1 req / 10s`) dan `sisa 0 / 0`.
- **Optimasi `/storage list` Lintas UI (`commands.py`, `app.py`, `telegram_bot/client.py`, `web_chat/static/`):** mengelompokkan subfolder menjadi 1 baris ringkasan per level atas tanpa batas baris, mendukung `/storage list <folder>` dan `/storage list all`, menambah tombol navigasi subfolder interaktif di bubble **Telegram** (plus perbaikan `translate_telegram_command` untuk `/storage` berargumen) dan **Web UI**.
- **Bubble Konfirmasi Inline Web UI (`web_chat/static/app.js`, `style.css`):** mengganti pop-up layar penuh menjadi bubble kanan sejajar di bawah banner provider/tool dengan tombol **`Ya`** (hijau), **`Tidak`** (merah), dan hitung mundur waktu tunggu.
- **Persona Inti Ringkas (`persona/manager.py`):** mengunci `SYSTEM_INSTRUCTIONS` baru (`809` karakter, hemat ~44% dari `1.442` karakter) yang fokus pada efisiensi tool, verifikasi hasil, ketahanan prompt-injection, dan keamanan Vault/API key.
- **Stabilitas Agent Loop & Telegram (`agent_loop.py`, `agent_tools.py`, `app.py`):** deteksi JSON `tool_call` rusak yang sadar pagar ```` ``` ```` (tanpa salah menolak jawaban JSON biasa), antrean `_pending_updates` Telegram saat menunggu konfirmasi, callback profil terisolasi per subagent paralel dan scheduler, serta `before_fallback` + `AgentLoopRunner.compact_request_for_profile()` untuk memadatkan request fallback pertama (menggantikan *dead flag* `_preflight_trim_needed`).
- **Tes Regresi (`tests/test_openrouter.py`, `tests/test_v303_fixes.py`):** 10 tes baru (`988 passed, 3 skipped`).

### Sebelumnya (`v3.0.2`)

- **Lazy-Loading `muat_tool` Lebih Tegas (`agent_tools.py`, `agent_loop.py`):** respons `muat_tool` kini menyertakan `status`/`note` eksplisit (termasuk `already_loaded`), injeksi satu kali `[TOOL BARU AKTIF]` pada langkah berikutnya, serta perluasan kata kunci `storage_manage_kw` (`remove`, `erase`, `rm `, `singkirkan`, `rapikan`).
- **Konfirmasi Telegram Bersih & Multi-Kanal (`app.py`, `telegram_bot/client.py`, `telegram_bot/conversation_ui.py`, `web_chat/conversation_ui.py`):** dukung pemanggilan dari event loop aktif via thread terpisah, format Markdown tanpa tag HTML mentah, hapus pesan tombol sementara (`delete_message`) dan catat status di gelembung `| gemini`, serta batalkan semua konfirmasi tertunda saat tombol **Stop** Web Chat ditekan.
- **Preview & Kosmetik Konfirmasi (`app.py`, `terminal_ui.py`, `hermes_terminal_ui.py`):** prioritas `name` tanpa isi `content` panjang dan tanpa baris JSON duplikat, ditambah `flush=True` sebelum prompt `[y/N]`.
- **Stabilitas Agent Loop & `read_url` (R1–R3):** perbaikan urutan `body_limit` sebelum jendela `query` di `read_url`, penyempitan heuristik `has_broken_tc`, flag preflight trim untuk budget ≤ 20.000 token, penerusan `task_token_budget` di scheduler, serta `max_calls_per_step + 1` di fallback teks.
- **Redraw Curses & Blok Kode Markdown (`terminal_ui.py`, `hermes_terminal_ui.py`):** handler `SIGWINCH` untuk redraw bersih saat pindah aplikasi di Android/Termux, serta pelacakan blok kode ```` ``` ```` agar komentar `#` tidak dianggap heading dan pagar penutup tidak menyisakan backtick.
- **Tes Regresi (`tests/test_v302_fixes.py`):** 12 tes regresi baru mencakup seluruh perbaikan `v3.0.2`.

### Sebelumnya (`v3.0.1`)

- **Profil Provider & Fallback Dinamis (`providers/profiles.py`):** satu sumber batas karakter, `max_calls_per_step`, `preflight_token_limit`, dan batas paralel subagent (`groq` = 1, `cloudflare` = 2, `gemini` = 4) yang otomatis dihitung ulang saat sticky fallback pindah provider (B3, B6).
- **Batas Keras & Preflight Token (`context_compression.py`, `agent_loop.py`):** `compact_tool_working_message()` menjaga batas `max_chars` sekaligus melindungi hasil tool terbaru (B4), dan `preflight_token_limit` aktif juga di luar Gemini/`thought_signature` (B5).
- **Cooldown 429 Konsisten & Gemini `retryDelay` (`app.py`, `providers/transport.py`):** seluruh jalur HTTP 429 dengan `retry_after` menandai cooldown model (B7), dan `retryDelay` JSON Gemini ikut diparsing sebagai fallback header.
- **Anggaran Token, Cache Bersama & Ringkasan Riset:** `task_token_budget` (peringatan 80%, berhenti di 100%), `tool_cache` bersama lintas subagent (otomatis hapus cache file saat mutasi), serta `_summarize_research_result` yang mempertahankan angka dan URL.
- **Efisiensi Tool Lanjutan:** loader dinamis `muat_tool(kategori)`, multi-tool pada mode fallback teks (`parse_tool_calls`), dan `read_url` bertahap (`query`, `offset`, `max_chars`).
- **Suite Pengujian Permanen:** menambahkan `tests/test_token_efficiency.py` (9 tes regresi efisiensi token).

### Sebelumnya (`v2.9.2`)

- **Perbaikan `LOOP_BREAKER`:** mereset cache panggilan setelah tool mutasi berhasil agar alur baca → edit → verifikasi berjalan lancar (tetap memblokir saat gagal/ditolak).
- **Filter Tool Lebih Ramping:** `select_tools_for_prompt` hanya membaca pesan terbaru + 1 pesan pengguna sebelumnya agar hemat token dan lebih akurat.
- **Cadangan `.trash` & Konfirmasi Aman:** `overwrite`/`edit` otomatis mencadangkan versi lama ke `.trash`; `move`/`trash` selalu meminta konfirmasi, dan aksi mutasi setelah membaca web ikut meminta konfirmasi (mitigasi *prompt injection*).
- **Streaming Mode Agent:** live streaming pada sintesis akhir saat `max_steps` tercapai (dengan fallback otomatis) serta streaming halus untuk jawaban akhir.
- **Rencana Kerja (`manage_todo`):** checklist langkah di memori sesi aktif (aktif di tugas bertahap/`deep_agent`) dengan tawaran `lanjutkan` saat batas langkah habis.
- **Verifikasi Sintaks `.py`:** cek `ast.parse()` non-blocking saat simpan/edit skrip Python beserta arahan alur uji & perbaikan.
- **Scheduler Termux:** perintah `cyhoedduss --install-scheduler [MENIT]` dan `--uninstall-scheduler` untuk memasang `--run-due-jobs` ke `termux-job-scheduler`.

### Sebelumnya (`v2.9.1`)
- **Compact Tool Display & `/details`:** tampilan eksekusi tool ringkas lintas Web UI (banner akordeon inline), Hermes/Curses UI (status bar + panel `TAB`), dan Plain UI (side-by-side + `/details`).
- **Plain UI & Groq:** hapus indikator `● ONLINE/OFFLINE` pojok kanan atas, divider status satu baris (`<model> · online/offline`), streaming halus Mode #2 (`28 ms`/baris, `150 ms`/paragraf, DEC Mode 2026), serta penggabungan pesan `system` + `persona` untuk Groq.
- **Hermes/Curses UI:** streaming native mengikuti pola `_cprint` asli Hermes Agent (`call_soon_threadsafe` + `run_in_terminal`), warna model di status bar mengikuti `ONLINE`/`OFFLINE`, hapus indikator pojok kanan atas, `CompletionsMenu(max_height=6)`, dan debounce `100 ms` pada resize keyboard.
- **Web UI:** hapus logo perisai di header, teks `CYHOEDDUSS-MNEMOS` mepet kiri dengan font **Georgia serif** responsif (anti-terpotong), serta render Markdown `---`/`***`/`___` sebagai garis `<hr>`.

## Pembaruan Utama v2.9.0
- **Log error terpusat:** error provider, tool, Web UI, dan crash dicatat otomatis; lihat dengan `/logs`, `/logs ID`, hapus dengan `/logs clear`.

## Pembaruan Utama v2.8.4

- **Resilience & Fallback Lintas Provider (`core.py`, `app.py`):** HTTP sementara (`429`/`502`/`503`/`504`) dan `retry_after` kini diteruskan untuk seluruh provider HTTP (`groq`, `openrouter`, `cloudflare`, `zai`) sambil tetap meredaksi error non-sementara seperti `403`. Jalur *safety-net* Groq setelah menunggu cooldown kini jatuh ke provider cadangan, dan mode chat biasa (`live_stream`) otomatis beralih ke `_send_with_resilience` jika gagal sebelum chunk pertama tampil.
- **Sticky Agent Fallback (`app.py`):** Dalam satu giliran `AgentLoopRunner` (chat Agent & jadwal), perpindahan ke provider cadangan bertahan untuk langkah-langkah berikutnya tanpa mengubah pilihan permanen user.
- **Web UI Scroll & Banner Retry (`web_chat/static/`):** Penambahan `overflow-anchor: none` pada `.messages`, pembatalan timer pin saat user scroll manual atau teks jawaban mulai mengalir, serta pembaruan satu banner `↻` *in-place* termasuk untuk pesan yang mengandung `HTTP 429`.

## Pembaruan Utama v2.8.3

- **UI & Tampilan Lintas Antarmuka:** Badge model berwarna (`[terverifikasi]`, `[utama]`, `[promoted]`, `[chat-only]`, `[baru]`, `[gagal]`) kini tampil di `/status`, `/model list`, Plain UI, dan Web UI; model bawaan terverifikasi tidak lagi ditandai `[baru]`. Plain UI mendukung word-wrap penuh per kata utuh, input gold terang, dan spinner langsung muncul; Curses UI memakai warna gold input senada header, redraw penuh saat resize/pindah aplikasi, dan refresh status kanan atas.
- **Kontrol Stop Paksa & Kuota OpenRouter:** Penambahan aksi **Stop** di Plain UI & Curses UI (`Ctrl+C` tanpa menutup chat) serta Web UI (`#stop-button` + `AbortController` + `POST /api/stop`); informasi sisa limit/pemakaian/rate-limit resmi khusus OpenRouter (`GET /api/v1/key`, cache 60 detik) pada `/status`; navigasi `0. Kembali` pada `_menu_model`/`_menu_aihorde` kembali 1 level ke daftar Provider.
- **Web UI Smooth & Terurut:** Penataan `#turn-spacer` agar bubble user naik mulus ke atas tanpa ruang kosong atau getaran, chip tool teks kecil berikon gear berputar, satu banner retry/fallback ringkas di luar bubble, error merah (`429`/`503`/dll), dan indikator `Sedang mengetik` tepat di bawah tool saat bekerja.

## Pembaruan Utama v2.8.2

- **Hardening Keamanan `v2.8.2`:** Perbaikan routing endpoint discovery `zai`/`cloudflare` (mencegah kebocoran kredensial ke Groq + validasi ketat `account_id`), penulisan cache atomik berizin privat `0o700`/`0o600` (`tempfile.mkstemp` + `fsync` + `replace`), sanitasi alasan error & parsing cache fail-closed, deteksi HTTP `429` terpadu, scope `"history"` opt-in di `ProviderPermissionManager`, batas ukuran baca workspace 2 MB, serta penguatan sandbox Python (`realpath` `/dev/null`, blokir `socket.getaddrinfo`/`sendmsg`, flag `-I`).

## Pembaruan Utama v2.8.1

- **Candidate Model Discovery & Manual Probe (`[baru]` / `[promoted]` / `[utama]`):** Kandidat baru dari cache `/models` ditampilkan dengan badge warna signature (`AMBER_GOLD` `[baru]`, `MINT` `[promoted]`/`[utama]`, `BRONZE_GOLD` `[chat-only]`, merah lembut `[gagal]`) di menu model dan `/model list`, dengan tombol manual **`P`** untuk menguji chat + tool calling.
- **Passive Auto-Promotion & Fallback Reputation Cache (`model_probe.py`):** Cache terisolasi `~/.config/cyhoedduss/model_probe_cache.json` mempromosikan model yang lolos chat + tool calling (hanya setelah jawaban teks akhir berhasil), menaikkan model stabil (`>=10` sukses, `>=2` tool OK, rasio `>=95%`) ke **`[utama]`** di urutan terdepan `_fallback_models_for()` tanpa pernah menimpa `default_model`, auto-demotion pada 3 gagal beruntun non-429, serta imunitas penuh terhadap HTTP `429`.

- **Hybrid Model Discovery & Cache 24 Jam (`8f9e69c`, `b7bcc25`)**: `model_discovery.py` menyaring model chat/agent kompatibel di **semua 5 provider HTTP** (`gemini`, `openrouter`, `groq`, `zai`, `cloudflare`) lewat endpoint metadata `GET /models` (0 token). Model yang pensiun otomatis dilewati dari fallback, sedangkan kandidat baru diisolasi di `new_candidates` (fitur `generate_image` tetap terpisah di `image_gen.py`).
- **Automatic Cross-Provider Fallback (`9c33d6b`)**: aktif secara default tanpa perintah `/` baru — saat semua model di satu provider gagal/429, MNEMOS mencoba satu hop ke provider lain yang memiliki kredensial di Vault terbuka.
- **Lazy Tool Schemas & Adaptive Web Cache (`46acc50`, `4770e71`)**: skema tool awal diringkas menjadi 5 tool dasar (plus pemisahan storage dasar vs manajemen), batas kutipan `read_url` menyesuaikan kapasitas tiap provider, dan hasil `web_search`/`read_url` di-cache sementara di memori.
- **Resilience & Free-Tier Token Guard (`28844f9`, `9a5e847`, `89f0d3d`, `a5cc7ac`, `49e14bf`)**: estimasi token pre-flight untuk `groq` (`4_500`) & `cloudflare` (`6_000`), parsing `Retry-After`/`X-RateLimit-Reset` di semua 5 provider HTTP, indikator cooldown di `/status`, `Status MNEMOS:`, fast-fallback 429 dengan cooldown 60 detik, dan kompresi riwayat yang menjaga `call_id` serta `thought_signature`.

## Pembaruan Utama Pasca-v2.4.0

- **Autonomous Agent & Multi-Agent System (Fase 1–3, Terisolasi di `cyhoedduss-storage`)**:
  - **Fase 1 — Manajemen Workspace Penuh & Soft-Trash**: Dukungan subfolder bersarang (maks. 6 level), `list_dirs()` (folder kosong tampil di Panel Storage & `list_storage_files`), `create_storage_dir`, `move_storage_file`, `copy_storage_file`, `search_storage` (mendukung regex `use_regex` & pencocokan nama file), serta `trash_storage_file` (soft-delete file maupun folder utuh ke `.trash/`, memblokir `.cyenc` & symlink) dengan fitur **Pulihkan / Kosongkan Sampah** di Panel Storage Web UI.
  - **Fase 2 — Eksekusi Python Terisolasi (`run_storage_python`)**: Menjalankan file `.py` di dalam `cyhoedduss-storage` dengan *AST guard* + **runtime `sys.addaudithook`** (memblokir akses runtime ke luar `cyhoedduss-storage`, file `.cyenc`, `subprocess`, `ctypes`, dan koneksi jaringan), verifikasi hash **SHA-256** anti-tampering, environment bersih tanpa rahasia Vault/API, timeout ketat (15–30 detik), serta **preview kode otomatis + wajib konfirmasi ketik `ya`** sebelum eksekusi.
  - **Fase 3 — Multi-Agent Paralel, Tugas Panjang & Log Aktivitas**: Tool `delegate_tasks` untuk menjalankan hingga 4 sub-agen spesialis secara paralel (anti-rekursi, timeout per sub-agen 45 detik, validasi `target_file` unik + *thread-safe write lock*), mode **Tugas Panjang** (`max_steps=12` dengan *Loop Breaker* anti-pengulangan identik), dan panel **Log Aktivitas Agent** di Web UI (`⚙ Setelan` → `Log ▸`) yang juga mencatat jejak sub-agen berlabel peran.
- **Hybrid Native Function Calling (5 API Provider)**: `gemini`, `groq`, `openrouter`, `zai`, dan `cloudflare` kini mendukung pemanggilan tool secara native melalui skema fungsi API masing-masing, dengan fallback otomatis ke mode JSON teks jika model belum mendukung parameter `tools`.
- **Brankas File Portabel (`.cyenc`)**: Perintah `/brankas` (`list`, `encrypt`, `decrypt`) dan menu `13. Brankas File (.cyenc)` untuk mengenkripsi file di `cyhoedduss-storage` menggunakan **AES-256-GCM + Scrypt** dengan passphrase terpisah (terisolasi dari Vault utama, Smart Memory, History, dan Agent AI).
- **Agent Read/Write/Edit Storage**: Dukungan `write_storage_file` dan `edit_storage_file` serta perintah `/storage read` dan `/storage write` khusus file teks/kode UTF-8 di `cyhoedduss-storage` (dengan proteksi anti-traversal, anti-symlink, dan tanpa izin hapus permanen (hanya soft-delete ke `.trash/`)).
- **Web UI Sidebar & Panel Pengelolaan**:
  - Hapus sesi langsung secara inline di sidebar (`✕` dengan konfirmasi) serta penomoran ordered list berurutan.
  - Panel **Skill Agent** di `⚙ Setelan` (semua tool tetap aktif otomatis saat Agent Mode ON; mendukung pilih skill aktif, buat skill baru, edit skill custom maupun `[bawaan]`, hapus skill custom, serta **Reset** skill `[bawaan]` ke default).
  - Panel **Smart Memory** (pencarian, saklar **Simpan Otomatis ON/OFF**, **Hapus Semua**, edit isi/kategori, **Pulihkan** versi lama, dan hapus memori).
  - Panel **Akses Storage** (daftar file dan pratinjau isi file teks secara read-only).
  - Sinkronisasi penuh antara pilihan **Provider** dan daftar **Model** di sidebar Web UI.

## Status Verifikasi Terbaru (2027-01-02)

- **Rilis:** CYHOEDDUSS-MNEMOS `v4.3.0` (`pyproject.toml` `4.3.0`, tag `v4.3.0`, di GitHub Releases).
- **Suite pengujian lengkap:** **1110 passed, 3 skipped** (Termux).
- **Notifikasi undo:** diuji langsung di Web UI (WebView) dan Telegram.
- **Audit keamanan:** lolos pemeriksaan injeksi/eksekusi perintah, proteksi XSS/CSRF/CSP pada Web Chat, izin berkas sensitif (`0o700` / `0o600`), proteksi SSRF *web reader*, *whitelist* Telegram User ID, isolasi storage dengan *soft-delete* `.trash/` (tanpa hapus permanen oleh agen), serta *AST guard* + `sys.addaudithook` pada sandbox Python.
- **Uji instalasi bersih & sinkronisasi:** terverifikasi berjalan normal pada dua perangkat Android Termux melalui `installer.sh` rilis `v2.8.2` dan uji langsung UI/fitur per provider untuk `v2.8.3` (Plain UI, Curses UI, Web UI, Stop paksa, badge berwarna, dan kuota OpenRouter).
- Rincian pembaruan tiap rilis tercatat di `docs/CHANGELOG.md`.
