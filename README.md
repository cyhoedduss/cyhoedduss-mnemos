# CYHOEDDUSS-MNEMOS
**Intelligent & Secure AI Provider Gateway (v2.0.0)**

CYHOEDDUSS-MNEMOS bukan AI. CYHOEDDUSS-MNEMOS adalah jembatan aman antara pengguna dan berbagai AI provider melalui Termux dengan pilihan antarmuka terminal, browser lokal, maupun Telegram Bot.

## Pilar Utama
- **BRIDGE** — koneksi, routing, dan integrasi multi-provider AI beserta pencarian web *client-side* dan pembaca isi link.
- **SECURITY** — perlindungan kredensial melalui Credential Vault terenkripsi, komunikasi TLS aman, izin per-provider (*default-deny*), proteksi SSRF pada pembaca link, serta *whitelist* User ID untuk Telegram Bot.
- **HISTORY** — penyimpanan percakapan lokal terenkripsi yang terpisah per provider.
- **PERSONA** — identitas dan instruksi CYHOEDDUSS yang diterapkan melalui adapter provider.
- **SMART MEMORY** — ingatan jangka panjang berbasis kandidat (`/ingat`) dengan izin *opt-in* lintas provider yang mendukung `system_instruction` (`powerbrain`, `gemini`, `groq`, `openrouter`, `zai`, `cloudflare`, `aihorde`), dengan pengecualian eksplisit untuk `deepseek_web`.

## Platform
- Android dengan Termux
- Python 3.11+
- SQLite untuk penyimpanan lokal
- HTTPX & Cryptography untuk komunikasi dan enkripsi

## Antarmuka Percakapan
CYHOEDDUSS-MNEMOS menyediakan 4 antarmuka percakapan yang dapat dipilih melalui `cyhoedduss setup` atau perintah `/ui`, serta ditampilkan status aktifnya di header dan `/status`:
- **Plain Terminal UI** — antarmuka terminal polos yang ringan dengan header `provider · model`.
- **Curses UI** — TUI tiga zona dengan tema Amber-Gold, header `provider · model`, dan area percakapan yang dapat digulir.
- **Web Chat** — antarmuka browser lokal (`127.0.0.1`) dengan token sesi, tema AMOLED Amber-Gold, sidebar geser (sesi, rename inline, pemilih provider/model, toggle setelan), renderer Markdown aman, dan tombol salin.
- **Telegram Bot** — antarmuka *long-polling* resmi dengan token bot terenkripsi di Vault, *whitelist* User ID Telegram, pemecahan pesan otomatis, dan menu 11 perintah inti `/` (serta dukungan penuh perintah manual).

## Provider & Fitur Utama
- **PowerBrain** (`gpt-5` via `tgpt`, provider awal saat startup).
- **Google Gemini**, **Groq**, **Z.ai**, dan **Cloudflare Workers AI** (`@cf/zai-org/glm-4.7-flash`, `@cf/google/gemma-4-26b-a4b-it`).
- **OpenRouter** — terintegrasi dengan model `:free` terverifikasi dan kebijakan routing *model-aware*.
- **AI Horde** — mode anonim maupun API key.
- **DeepSeek Web** — terintegrasi dengan pengecualian untuk Smart Memory dan Web Search *client-side*.
- **Web Search Client-Side & Pembaca Isi Link (`/search`)** — pencarian web melalui DuckDuckGo HTML dan ekstraksi konten halaman/URL dengan proteksi SSRF untuk seluruh provider aktif (kecuali `deepseek_web`).
- **5 Skill Bawaan (`[bawaan]`)** — `riset-web-terverifikasi`, `tinjau-kode-dan-bug`, `ringkas-dokumen-storage`, `susun-rencana-harian`, dan `buat-draf-pesan-profesional` (aktif permanen dan *read-only*).

Status ketersediaan model dapat berubah sewaktu-waktu sesuai kebijakan masing-masing provider.

## Instalasi Cepat di Termux (`v2.0.0`)
### 1. Instalasi Satu Baris (Direkomendasikan)
Jalankan perintah berikut di Termux untuk mengaktifkan izin storage dan memasang **CYHOEDDUSS-MNEMOS v2.0.0**:

    termux-setup-storage && pkg install -y curl && curl -fsSL https://github.com/cyhoedduss/cyhoedduss-mnemos/releases/download/v2.0.0/installer.sh -o installer.sh && bash installer.sh

### 2. Instalasi Manual dari Releases
1. Unduh `installer.sh` dari halaman **Releases (`v2.0.0`)**, lalu jalankan:

       bash installer.sh

2. Setelah selesai, jalankan aplikasi dari mana saja:

       cyhoedduss          # Buka Vault & lanjutkan sesi terakhir (auto-resume)
       cyhoedduss --new    # Mulai sesi percakapan baru
       cyhoedduss setup    # Buka menu pengaturan lengkap

3. Untuk memperbarui kode dari repo ini di perangkat yang sudah terpasang:

       cd ~/MNEMOS && git pull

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
- **`/ingat TEKS`**, **`/ingat daftar`**, **`/ingat setujui NOMOR`**, **`/ingat tolak NOMOR`**, **`/ingat patch NOMOR TEKS`**, **`/ingat ekstrak`** — mengajukan, meninjau, menyetujui/menolak, atau memperbarui memori.
- **`/agent on`** / **`/agent off`** / **`/agent status`** — mengaktifkan, mematikan, atau mengecek mode Agent Tool Loop (`web_search`, `read_url`, `memory_search`, `history_search`, `list_workspace_files`, `read_workspace_file`, `skill_view`, `skill_propose`, `delegate_task`, serta tool storage).
- **`/skill list`**, **`/skill use NOMOR`**, **`/skill create NAMA|DESK|ISI`**, **`/skill pending`**, **`/skill approve NOMOR`** — mengelola SOP/skill *reusable* (`SKILL.md`) beserta 5 skill `[bawaan]` *read-only*.
- **`/compact`** — memeriksa statistik dan menjalankan kompresi konteks pada sesi aktif.
- **`/schedule list`**, **`/schedule add NAMA|JADWAL|PROMPT`**, **`/schedule run NOMOR`**, **`/schedule tick`** — mengelola tugas terjadwal dengan pengiriman otomatis ke Telegram Bot.
- **`/storage list`**, **`/storage read NAMA|NOMOR`**, **`/storage write NAMA|ISI`**, **`/storage info`**, **`/storage access on|off|status`** — mengelola folder kerja `/sdcard/Download/cyhoedduss-storage` dan mengatur izin baca, tulis, serta edit file teks/kode oleh Agent (`list_storage_files`, `read_storage_file`, `write_storage_file`, `edit_storage_file` — tanpa tool hapus).
- **`/ui plain|curses|web|telegram`**, **`/new`**, **`/back`**, **`/exit`** — berpindah antarmuka, memulai sesi baru, kembali ke menu, atau keluar.

## Pembaruan Utama Pasca-v2.0.0

- **Autonomous Agent & Multi-Agent System (Fase 1–3, Terisolasi di `cyhoedduss-storage`)**:
  - **Fase 1 — Manajemen Workspace Penuh & Soft-Trash**: Dukungan subfolder bersarang (maks. 6 level), `list_dirs()` (folder kosong tampil di Panel Storage & `list_storage_files`), `create_storage_dir`, `move_storage_file`, `copy_storage_file`, `search_storage` (mendukung regex `use_regex` & pencocokan nama file), serta `trash_storage_file` (soft-delete file maupun folder utuh ke `.trash/`, memblokir `.cyenc` & symlink) dengan fitur **Pulihkan / Kosongkan Sampah** di Panel Storage Web UI.
  - **Fase 2 — Eksekusi Python Terisolasi (`run_storage_python`)**: Menjalankan file `.py` di dalam `cyhoedduss-storage` dengan *AST guard* + **runtime `sys.addaudithook`** (memblokir akses runtime ke luar `cyhoedduss-storage`, file `.cyenc`, `subprocess`, `ctypes`, dan koneksi jaringan), verifikasi hash **SHA-256** anti-tampering, environment bersih tanpa rahasia Vault/API, timeout ketat (15–30 detik), serta **preview kode otomatis + wajib konfirmasi ketik `ya`** sebelum eksekusi.
  - **Fase 3 — Multi-Agent Paralel, Tugas Panjang & Log Aktivitas**: Tool `delegate_tasks` untuk menjalankan hingga 4 sub-agen spesialis secara paralel (anti-rekursi, timeout per sub-agen 45 detik, validasi `target_file` unik + *thread-safe write lock*), mode **Tugas Panjang** (`max_steps=12` dengan *Loop Breaker* anti-pengulangan identik), dan panel **Log Aktivitas Agent** di Web UI (`⚙ Setelan` → `Log ▸`) yang juga mencatat jejak sub-agen berlabel peran.
- **Hybrid Native Function Calling (5 API Provider)**: `gemini`, `groq`, `openrouter`, `zai`, dan `cloudflare` kini mendukung pemanggilan tool secara native melalui skema fungsi API masing-masing, dengan fallback otomatis ke mode JSON teks jika model belum mendukung parameter `tools`.
- **Brankas File Portabel (`.cyenc`)**: Perintah `/brankas` (`list`, `encrypt`, `decrypt`) dan menu `13. Brankas File (.cyenc)` untuk mengenkripsi file di `cyhoedduss-storage` menggunakan **AES-256-GCM + Scrypt** dengan passphrase terpisah (terisolasi dari Vault utama, Smart Memory, History, dan Agent AI).
- **Agent Read/Write/Edit Storage**: Dukungan `write_storage_file` dan `edit_storage_file` serta perintah `/storage read` dan `/storage write` khusus file teks/kode UTF-8 di `cyhoedduss-storage` (dengan proteksi anti-traversal, anti-symlink, dan tanpa izin hapus).
- **Web UI Sidebar & Panel Pengelolaan**:
  - Hapus sesi langsung secara inline di sidebar (`✕` dengan konfirmasi) serta penomoran ordered list berurutan.
  - Panel **Skill Agent** di `⚙ Setelan` (semua tool tetap aktif otomatis saat Agent Mode ON; mendukung pilih skill aktif, buat skill baru, edit skill custom maupun `[bawaan]`, hapus skill custom, serta **Reset** skill `[bawaan]` ke default).
  - Panel **Smart Memory** (pencarian, edit isi/kategori, hapus memori aktif, serta setujui/tolak kandidat `/ingat`).
  - Panel **Akses Storage** (daftar file dan pratinjau isi file teks secara read-only).
  - Sinkronisasi penuh antara pilihan **Provider** dan daftar **Model** di sidebar Web UI.

## Status Verifikasi Terbaru (2026-12-15)
- **Rilis**: **CYHOEDDUSS-MNEMOS `v2.0.0`** (`pyproject.toml` `2.0.0`, tag `v2.0.0`, dan aset `installer.sh` di GitHub Releases).
- **Suite pengujian lengkap**: **818 passed, 3 skipped** (3 tes *hard-link* dilewati karena keterbatasan sistem berkas Termux).
- **Audit keamanan**: lolos pemeriksaan injeksi/eksekusi perintah, proteksi XSS/CSRF/CSP pada Web Chat, izin berkas sensitif (`0o700`/`0o600`), proteksi SSRF *web reader*, *whitelist* Telegram User ID, serta isolasi storage tanpa tool hapus.
- **Uji instalasi bersih**: terverifikasi berjalan normal pada dua perangkat Android Termux melalui `installer.sh` rilis `v2.0.0`.
- Rincian pembaruan tiap rilis tercatat di `docs/CHANGELOG.md`.
