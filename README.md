# CYHOEDDUSS NEXUS
**Intelligent & Secure AI Provider Gateway**

CYHOEDDUSS bukan AI. CYHOEDDUSS adalah jembatan aman antara pengguna dan berbagai AI provider melalui Termux dengan pilihan antarmuka terminal, browser lokal, maupun Telegram Bot.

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
CYHOEDDUSS menyediakan 4 antarmuka percakapan yang dapat dipilih melalui **Menu 7 (Antarmuka Percakapan)** atau perintah `/ui`, serta ditampilkan status aktifnya di Menu Utama dan `/status`:
- **Plain Terminal UI** — antarmuka terminal polos yang ringan.
- **Curses UI** — TUI tiga zona dengan header dan area percakapan yang dapat digulir.
- **Web Chat** — antarmuka browser lokal (`127.0.0.1`) dengan token sesi.
- **Telegram Bot** — antarmuka *long-polling* resmi dengan token bot terenkripsi di Vault, *whitelist* User ID Telegram, pemecahan pesan otomatis, dan 33 perintah menu `/`.

## Provider & Fitur Utama
- **PowerBrain** (`gpt-5` via `tgpt`, provider awal saat startup).
- **Google Gemini**, **Groq**, **Z.ai**, dan **Cloudflare Workers AI** (`@cf/zai-org/glm-4.7-flash`, `@cf/google/gemma-4-26b-a4b-it`).
- **OpenRouter** — terintegrasi dengan 9 model `:free` terverifikasi dan kebijakan routing *model-aware*.
- **AI Horde** — mode anonim maupun API key.
- **DeepSeek Web** — terintegrasi dengan pengecualian untuk Smart Memory dan Web Search *client-side*.
- **Web Search Client-Side & Pembaca Isi Link (`/search`)** — pencarian web melalui DuckDuckGo HTML dan ekstraksi konten halaman/URL dengan proteksi SSRF untuk seluruh provider aktif (kecuali `deepseek_web`).

Status ketersediaan model dapat berubah sewaktu-waktu sesuai kebijakan masing-masing provider.

## Instalasi Cepat di Termux
1. Unduh `installer.sh` dari menu **Releases** (`v1.0.0`), lalu jalankan:

       bash installer.sh

2. Setelah selesai, jalankan aplikasi dari mana saja dengan mengetik:

       cyhoedduss

3. Untuk memperbarui kode dari repo ini di perangkat yang sudah terpasang:

       cd ~/MNEMOS && git pull

## Tata Cara Penggunaan

Ikuti urutan langkah berikut setelah menjalankan `cyhoedduss`:

### 1. Membuat atau Membuka Vault
1. Dari Menu Utama, pilih **`2. Vault`**.
2. **Pengguna baru:** pilih **`2. Buat Vault`**, lalu buat passphrase (minimal 10 karakter) sebagai kunci enkripsi Vault, History, dan Smart Memory.
3. **Pengguna lama:** pilih **`3. Buka Vault`**, lalu masukkan passphrase Anda hingga status header berubah menjadi `Vault: TERBUKA`.

### 2. Memasukkan Kredensial Provider
1. Pastikan Vault dalam keadaan terbuka (`2. Vault`).
2. Pilih **`5. Simpan kredensial provider`**, tentukan provider target (`gemini`, `groq`, `openrouter`, `zai`, `cloudflare`, atau `aihorde`), lalu masukkan API key/token (untuk `cloudflare`, masukkan Account ID dan API token).
3. Pilih **`7. Daftar credential`** untuk mengecek kredensial tersimpan, atau **`6. Hapus kredensial provider`** untuk menghapusnya.
4. Provider **`powerbrain`** dan **`aihorde`** (mode anonim) dapat langsung digunakan tanpa menyimpan API key.

### 3. Mengaktifkan Smart Memory
1. Dari Menu Utama (dengan Vault terbuka), pilih **`4. Smart Memory`** → **`2. Aktifkan Smart Memory`**.
2. Di menu yang sama tersedia **`4. Kelola memori`** (lihat/cari/hapus memori), **`5. Backup Smart Memory (Terenkripsi)`**, **`6. Restore Smart Memory (Terenkripsi)`**, dan **`7. Auto-Ekstrak AI`** (opsional, default `OFF`).
3. Untuk mengizinkan provider membaca konteks Smart Memory saat chat, jalankan `/provider memory on` di dalam percakapan.

### 4. Memilih Provider & Memulai Percakapan
- **Lewat Menu:** pilih **`3. Provider`** untuk menentukan provider dan model aktif, lalu pilih **`1. Mulai percakapan`** (Anda dapat melanjutkan sesi tersimpan atau memulai sesi baru).
- **Lewat Chat:** gunakan `/provider list` → `/provider select ID`, serta `/model list` → `/model select NAMA`.

### 5. Opsi Bantuan & Perintah Penting
Pilih **`6. Bantuan`** di Menu Utama atau ketik `/help` di dalam chat untuk melihat daftar perintah lengkap:

- **`/help`** — menampilkan seluruh perintah yang tersedia secara terkelompok.
- **`/status`** — memeriksa status provider, model, Vault, Smart Memory, dan antarmuka aktif.
- **`/search`** / **`/search off`** — mengaktifkan atau menonaktifkan pencarian web *client-side* untuk giliran chat berikutnya.
- **`/history list`**, **`/history continue NOMOR`**, **`/history search TEKS`** — melihat daftar sesi lokal, melanjutkan sesi, atau mencari pesan lintas sesi.
- **`/project`** — mengelola konteks proyek lintas sesi (`/project create`, `/project decide`, `/project task`).
- **`/ingat daftar`**, **`/ingat setujui NOMOR`**, **`/ingat patch NOMOR TEKS`**, **`/ingat ekstrak`** — meninjau kandidat memori, memperbarui memori lama, atau mengekstrak fakta berbantuan AI.
- **`/agent on`** / **`/agent off`** / **`/agent status`** — mengaktifkan, mematikan, atau mengecek mode Agent Tool Loop (beserta tool *read-only* web, memori, history, dan workspace).
- **`/skill list`**, **`/skill create NAMA|DESK|ISI`**, **`/skill use NOMOR`**, **`/skill pending`** — mengelola SOP/skill *reusable* (`SKILL.md`).
- **`/compact`** — memeriksa statistik kompresi konteks otomatis pada sesi aktif.
- **`/schedule list`**, **`/schedule add NAMA|JADWAL|PROMPT`**, **`/schedule run NOMOR`**, **`/schedule tick`** — mengelola tugas terjadwal dengan pengiriman otomatis ke Telegram Bot.
- **`/storage list`**, **`/storage info`**, **`/storage access on|off|status`** — melihat isi folder kerja `/sdcard/Download/cyhoedduss-storage`, mengecek status, serta mengatur izin global agar Agent dapat memeriksa file/dokumen (pada Web Chat juga tersedia panel **📁** untuk unggah/unduh hingga 50 MB).
- **`/new`** & **`/back`** — memulai sesi percakapan baru atau kembali ke Menu Utama.

## Status Verifikasi Terbaru (2026-12-14)
- Suite pengujian lengkap: **800 passed, 3 skipped** (3 tes *hard-link* dilewati karena keterbatasan sistem berkas Termux).
- Rincian pembaruan tiap rilis tercatat di `docs/CHANGELOG.md`.
