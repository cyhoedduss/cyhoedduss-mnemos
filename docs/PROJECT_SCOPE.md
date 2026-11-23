# Project Scope

## Termasuk v1.0
- CLI native NEXUS untuk Termux.
- Pemilihan provider dan model.
- Routing request dan response.
- Pengelolaan koneksi dan error.
- Sesi dan riwayat percakapan per provider (HISTORY).
- Pengelolaan Persona: membuat, mengubah, memilih, dan menghapus.
- Smart Memory dengan kendali pengguna.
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
Persona dan Smart Memory termasuk target pengembangan Phase 0-8.
HISTORY, Persona, dan Smart Memory adalah tiga sistem berbeda.

Smart Memory menyimpan konteks jangka panjang yang relevan,
terpisah dari arsip percakapan lengkap HISTORY. Pengguna harus
dapat melihat, mengubah, menghapus, dan mengendalikan penggunaan
memori.

Persona mengatur instruksi dan pola interaksi pengguna. Representasi
internal Persona diterjemahkan melalui adapter sesuai mekanisme
masing-masing provider.

Rilis seluruh fitur tetap bergantung pada pengujian kompatibilitas,
keamanan, privasi, stabilitas, dan kriteria penerimaan v1.0.

## Riwayat keputusan
Keputusan awal yang mengecualikan Persona dan Smart Memory dari
v1.0 telah diperbarui melalui keputusan tanggal 2026-11-23.
Ketentuan dalam bagian ruang lingkup terbaru ini menggantikan
pengecualian sebelumnya.
