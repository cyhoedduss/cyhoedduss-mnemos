# CYHOEDDUSS NEXUS
**Intelligent & Secure AI Provider Gateway**

CYHOEDDUSS bukan AI. CYHOEDDUSS adalah jembatan aman antara pengguna dan berbagai AI provider melalui antarmuka terminal NEXUS.

## Pilar utama
- **BRIDGE** — koneksi, routing, dan integrasi AI provider.
- **SECURITY** — perlindungan kredensial, komunikasi, izin, dan data.
- **HISTORY** — penyimpanan percakapan lokal yang terpisah per provider.
- **PERSONA** — identitas dan instruksi CYHOEDDUSS yang diterapkan melalui adapter provider.

SMART MEMORY tidak termasuk ruang lingkup NEXUS v1.0 dan tidak dikembangkan atau diaktifkan. Izin Memory provider tetap default-deny.

## Platform
- Android dengan Termux
- Python 3.11+
- SQLite untuk penyimpanan lokal
- HTTPX untuk komunikasi provider

## Antarmuka
NEXUS menggunakan CLI native Termux. Menu utama, pengaturan provider,
dan Credential Vault tetap menggunakan antarmuka CLI. Mode percakapan
interaktif menggunakan TUI tiga zona berbasis curses dengan header dan
prompt tetap serta area percakapan yang dapat digulir. Jalur non-interaktif
tetap menggunakan alur CLI tanpa mengaktifkan curses.

Rincian implementasi dan hasil verifikasi UI tercatat dalam
[laporan penyelesaian Roadmap 1](docs/ROADMAP_1_UI_REFINEMENT_COMPLETION.md).

## Provider
- Google Gemini dan Groq: provider aktif yang diprioritaskan.
- OpenRouter: ditunda, tidak didaftarkan otomatis sebagai provider aktif.
- AI Horde: kandidat eksperimental, bukan provider aktif v1.0.

Model yang ditawarkan harus dibatasi pada katalog yang memiliki bukti pengujian. Keberhasilan API langsung tidak otomatis membuktikan kualifikasi live melalui NEXUS.

## Status verifikasi 2026-11-28
- Checkpoint clean-test sebelumnya: **470 passed, 3 skipped**.
- Regresi terbaru setelah UI Refinement: **481 passed, 3 skipped**.
- Tes UI: **11 passed**; tes aplikasi: **34 passed**.
- Uji visual dan interaksi UI percakapan dinyatakan benar oleh pemilik proyek.
- Uji instalasi bersih: dinyatakan lulus oleh pemilik proyek, termasuk uji percakapan dengan provider.
- Perbaikan menu Help dan menu Credential Vault telah diuji.
- Tiga tes dilewati karena keterbatasan dukungan hard-link pada lingkungan Termux.

Rincian, batas kualifikasi, risiko, dan pekerjaan tersisa tercatat dalam [Status Rilis NEXUS v1.0](docs/NEXUS_V1_RELEASE_STATUS.md).

## Batasan v1.0
- Backup/restore bukan fitur v1.0.
- SMART MEMORY bukan fitur v1.0.
- OpenRouter tidak aktif dan tidak menjalani pengujian operasional.
- SEC-005 masih merupakan risiko yang ditunda.
- HISTORY SQLite tidak dienkripsi saat tersimpan; perlindungan saat ini mengandalkan izin filesystem.

## Target
CYHOEDDUSS NEXUS v1.0 hanya dapat dinyatakan siap rilis setelah seluruh pemeriksaan akhir, risiko, dokumentasi, dan kriteria penerimaan yang tersisa ditinjau.
