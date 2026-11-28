# System Architecture

Arsitektur dibuat kecil dan mudah dirawat.

## Komponen
1. NEXUS CLI: input pengguna, perintah, dan tampilan.
2. CYHOEDDUSS Core: mengatur alur permintaan, sesi, konfigurasi, dan error.
3. Provider adapters: menghubungkan API resmi provider melalui antarmuka seragam.
4. Security: melindungi kredensial, validasi, isolasi, dan komunikasi.
5. Local History: menyimpan sesi dan pesan secara lokal per provider.

## Alur
Pengguna -> NEXUS -> Core -> Adapter provider -> API provider -> Core -> NEXUS dan penyimpanan riwayat.

## Prinsip teknis
Hindari eval/exec untuk input atau konfigurasi. Jangan mencampur riwayat provider. Jangan mengirim percakapan ke provider lain secara otomatis. Pilih implementasi paling sederhana yang memenuhi kebutuhan.

## Addendum: Provider Compatibility dan Persona

Tambahkan Provider Compatibility Layer di antara AI Engine/BRIDGE
dan API provider.

Lapisan ini menangani perbedaan format permintaan, autentikasi,
mekanisme instruksi, kemampuan model, dan format respons.

Persona menggunakan satu representasi internal CYHOEDDUSS.
Persona Adapter menerjemahkan representasi tersebut sesuai
kemampuan dan ketentuan API masing-masing provider.

Adapter tidak boleh mengubah pesan pengguna secara tidak transparan
atau menjanjikan perilaku identik antar-model.

## Smart Memory Architecture

Memory Manager menjadi komponen terpisah dari History Manager.
HISTORY menyimpan arsip percakapan lengkap, sedangkan Smart Memory
menyimpan informasi kontekstual terpilih. Pengiriman konteks memori
ke provider dilakukan melalui BRIDGE.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — v1.0 Component Boundaries 2026-11-28

SMART MEMORY tidak termasuk implementasi v1.0. Tidak ada Memory Manager aktif yang menjadi target rilis versi ini. Permission gate dan pemisahan `memory_context` tetap dipertahankan sebagai fondasi keamanan dan harus tetap default-deny. Dokumen arsitektur Memory yang lebih lama merupakan catatan historis, bukan arahan implementasi.

HISTORY menggunakan SQLite lokal. Backup/restore bukan fitur v1.0. Database HISTORY tidak dienkripsi at-rest; izin filesystem bukan pengganti enkripsi. SEC-004 tetap dicatat sebagai keterbatasan terbuka.
