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
