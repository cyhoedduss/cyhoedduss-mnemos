# Project Scope

## Termasuk v1.0
- CLI native NEXUS untuk Termux.
- Pemilihan provider dan model.
- Routing request dan response.
- Pengelolaan koneksi dan error.
- Sesi dan riwayat percakapan per provider (HISTORY).
- Pengelolaan Persona: membuat, mengubah, memilih, dan menghapus.
- Provider Compatibility Layer dan adapter provider.
- Perlindungan kredensial, komunikasi, Persona, dan data lokal.
- Pengujian keamanan, kompatibilitas, dan dokumentasi.

## Tidak termasuk v1.0
- Membuat AI sendiri.
- Sistem plugin kompleks.
- Automasi yang tidak mendukung BRIDGE atau SECURITY.
- GUI atau TUI layar penuh.

## Kendali perubahan
Fitur tambahan dicatat untuk dipertimbangkan setelah v1.0.
Perbaikan bug, keamanan, dan stabilitas tetap menjadi bagian
proyek inti.

## Keputusan dan batasan implementasi
Persona termasuk target pengembangan Phase 0-8.
HISTORY dan Persona memiliki tanggung jawab serta lifecycle
masing-masing.

SMART MEMORY tidak termasuk ruang lingkup atau target release v1.0.
Spesifikasi terdahulu disimpan sebagai arsip untuk pertimbangan
versi mendatang dan tidak boleh diimplementasikan tanpa persetujuan baru.

Persona mengatur instruksi dan pola interaksi pengguna. Representasi
internal Persona diterjemahkan melalui adapter sesuai mekanisme
masing-masing provider.

Rilis seluruh fitur tetap bergantung pada pengujian kompatibilitas,
keamanan, privasi, stabilitas, dan kriteria penerimaan v1.0.

## Riwayat keputusan
Keputusan tanggal 2026-11-23 memasukkan Persona ke ruang lingkup v1.0.
Keputusan terbaru tanggal 2026-11-28 menetapkan SMART MEMORY dikeluarkan
dari ruang lingkup dan roadmap v1.0. Keputusan terbaru ini menggantikan
keputusan SMART MEMORY sebelumnya.
