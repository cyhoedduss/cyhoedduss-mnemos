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
- Google Gemini dan Groq: provider aktif.
- Z.ai: terintegrasi; `glm-4.5-flash` terkonfirmasi tersedia pada pengujian refresh, sedangkan `glm-4.7-flash` belum tersedia pada pemeriksaan tersebut.
- Cloudflare Workers AI: terintegrasi; `@cf/zai-org/glm-4.7-flash` dan `@cf/google/gemma-4-26b-a4b-it` lulus evaluasi model dan integrasi.
- AI Horde: dipertahankan sebagai provider eksperimental.
- OpenRouter: ditunda ke proyek berikutnya; kode dan konfigurasi dipertahankan.

Status ketersediaan model dapat berubah. Hasil pengujian bukan jaminan
ketersediaan layanan, kuota, atau status gratis di masa mendatang.

Model yang ditawarkan harus dibatasi pada katalog yang memiliki bukti pengujian. Keberhasilan API langsung tidak otomatis membuktikan kualifikasi live melalui NEXUS.

## Status verifikasi 2026-11-29

- Roadmap 2 — evaluasi dan peningkatan NEXUS v1.0 telah menyelesaikan
  pemeriksaan teknis utama berdasarkan cakupan pengujian yang tersedia.
- Pengujian terkelompok: **458 passed, 3 skipped, 0 failed**.
- Pengujian ulang database: **11 passed, 1 skipped**.
- Pengujian ulang HISTORY encryption: **6 passed**.
- Tiga tes dilewati karena keterbatasan dukungan hard-link di Termux.
- Smart Memory tidak aktif dalam runtime NEXT; modul historis tetap
  dipertahankan.
- HISTORY baru dienkripsi menggunakan mekanisme Credential Vault.
- SEC-005 telah diperkuat dan diuji, dengan batasan terhadap proses
  berbahaya yang berjalan menggunakan UID sama.
- Gemini dan Groq tetap menjadi prioritas provider. OpenRouter ditunda
  dan AI Horde tetap eksperimental.
- Tidak ada klaim penetration test independen, sertifikasi keamanan,
  atau kualifikasi live untuk seluruh model provider.

Laporan lengkap: [Roadmap 2 Completion Report](docs/ROADMAP_2_COMPLETION_REPORT.md).

## Batasan v1.0
- Backup/restore bukan fitur v1.0.
- SMART MEMORY bukan fitur v1.0.
- OpenRouter tidak aktif dan tidak menjalani pengujian operasional.
- Pengujian hard-link tertentu tidak dapat dijalankan pada platform Termux.
- SEC-005 mendeteksi penggantian identitas pada titik pemeriksaan,
  tetapi bukan jaminan atomis terhadap proses berbahaya dengan UID sama.
- Tidak ada sertifikasi keamanan atau penetration test independen.

## Target
CYHOEDDUSS NEXUS v1.0 hanya dapat dinyatakan siap rilis setelah seluruh pemeriksaan akhir, risiko, dokumentasi, dan kriteria penerimaan yang tersisa ditinjau.
