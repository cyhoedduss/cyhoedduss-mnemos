# CYHOEDDUSS — Project Overview

**Identitas:** CYHOEDDUSS NEXUS
**Subtitle:** Intelligent & Secure AI Provider Gateway
**Platform:** Android Termux
**Bahasa:** Python

## Misi
CYHOEDDUSS bukan AI. CYHOEDDUSS adalah jembatan yang aman antara pengguna dan berbagai penyedia AI.

## Tiga fungsi inti
- BRIDGE: menghubungkan pengguna dengan berbagai provider AI.
- SECURITY: melindungi API key, konfigurasi, komunikasi, dan data.
- HISTORY: menyimpan percakapan secara lokal dan terpisah per provider sampai dihapus pengguna.

## Prinsip
Sederhana, aman, terdokumentasi, dan tidak memperluas fitur inti sebelum v1.0 selesai.

## Addendum: Persona dan Multi-Provider

CYHOEDDUSS dirancang mendukung sistem Persona lintas provider.
Persona menggunakan format internal CYHOEDDUSS dan mekanisme
adaptasi khusus untuk setiap provider. Target pengembangan berada
dalam Phase 0-8, dengan rilis pada v1.0 bergantung pada kelulusan
pengujian dan persyaratan keamanan.

## Standard Streaming Interface

NEXUS menyediakan antarmuka streaming standar pada CoreEngine. Gemini dan Groq
menggunakan native SSE untuk mengirim teks secara bertahap. Adapter provider
lain tetap kompatibel melalui fallback non-streaming. Respons akhir dirakit
dan divalidasi sebelum diteruskan ke HISTORY. Stream yang gagal tidak diulang
otomatis untuk menghindari request dan biaya ganda.

## Batasan v1.0

SMART MEMORY tidak termasuk ruang lingkup CYHOEDDUSS NEXUS v1.0.
Spesifikasi terdahulu dipertahankan sebagai arsip untuk pertimbangan
versi mendatang dan bukan bagian dari implementasi aktif.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — Scope and Verification 2026-11-28

SMART MEMORY bukan pilar maupun fitur aktif NEXUS v1.0. Fitur tersebut dikeluarkan dari ruang lingkup dan roadmap versi ini; izin Memory provider tetap default-deny. Dokumen spesifikasi lama dipertahankan sebagai arsip historis.

Backup/restore bukan fitur v1.0. HISTORY tetap tersimpan lokal dan belum dienkripsi saat at-rest; lihat SEC-004. Risiko SEC-005 tetap ditunda.

Clean-test dinyatakan lulus oleh pemilik proyek pada 2026-11-28, dengan 470 passed dan 3 skipped serta uji percakapan provider yang dikonfirmasi berhasil. Ini tidak sama dengan kualifikasi produksi seluruh provider/model.

## Status CYHOEDDUSS-MNEMOS — 2026-12-09

Working copy CYHOEDDUSS-MNEMOS menyelesaikan integrasi Smart Memory secara terbatas dengan PowerBrain. Smart Memory belum diintegrasikan ke provider lain. Penyimpanan memerlukan persetujuan eksplisit pengguna; izin Memory provider default-deny dan kembali OFF setelah restart. Kunci Smart Memory mengikuti lifecycle Vault.

HISTORY tetap menyimpan arsip percakapan lengkap, sedangkan Smart Memory menyimpan konteks terpilih untuk kesinambungan. Peningkatan `/help`, autocomplete slash, dan bracketed paste telah diverifikasi. Peningkatan `/copy` tetap ditunda. Lihat `MNEMOS_INTEGRATION_COMPLETION_REPORT.md`.

Catatan ruang lingkup NEXUS v1.0 pada 2026-11-28 tetap dipertahankan sebagai riwayat keputusan versi tersebut, bukan gambaran status MNEMOS saat ini.
