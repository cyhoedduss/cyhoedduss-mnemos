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
