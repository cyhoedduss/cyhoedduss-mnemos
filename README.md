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

## Status Verifikasi Terbaru (2026-12-13)
- Suite pengujian lengkap: **774 passed, 3 skipped** (3 tes *hard-link* dilewati karena keterbatasan sistem berkas Termux).
- Rincian pembaruan tiap rilis tercatat di `docs/CHANGELOG.md`.
