# Interface Specification — NEXUS

## Identitas
- Header: CYHOEDDUSS NEXUS
- Subtitle: Intelligent & Secure AI Provider Gateway
- Antarmuka utama: menu bernomor.
- Prompt menu: Pilihan >
- Perintah lanjutan: /help
- Mint Green: #70DDB5
- Cyan: #55C7E8

## Menu utama
1. Mulai percakapan
2. Pilih provider
3. Pilih model
4. Kelola API key
5. Status sistem
6. Bantuan
0. Keluar

CLI native Termux menggunakan stdin/stdout, bukan GUI atau TUI layar penuh.
Divider adaptif maksimal 64 karakter. Perintah slash tetap tersedia untuk
pengguna lanjutan.

## Indikator koneksi provider
Indikator berada di area kanan header dan menampilkan ONLINE, CHECKING,
atau OFFLINE.
- OFFLINE: belum ada respons provider yang berhasil atau permintaan terakhir gagal.
- CHECKING: permintaan provider sedang diproses.
- ONLINE: provider berhasil memberikan respons pada permintaan terakhir.

Saat ONLINE, tampilkan identitas provider dan model dari respons aktual.
Pergantian provider/model menghapus identitas koneksi sebelumnya. Status
ONLINE bukan jaminan ketersediaan provider secara terus-menerus dan tidak
ditentukan hanya dari keberadaan API key atau pilihan konfigurasi.
Pemeriksaan status tidak mengirim pesan tambahan.

## Ketentuan
Input percakapan hanya dikirim setelah provider dan model dipilih dengan jelas.
Jangan menampilkan fitur atau perintah yang belum diimplementasikan sebagai
fitur aktif. Pengelolaan Persona mengikuti Phase 6. Fitur yang ditunda
atau belum disetujui tidak boleh ditampilkan sebagai fitur aktif.

## Standard Streaming Interface

- Percakapan interaktif menampilkan teks provider secara bertahap ketika chunk diterima.
- Native streaming pada versi ini tersedia untuk Gemini dan Groq melalui SSE.
- Provider lain tetap dapat digunakan melalui fallback adapter tanpa native streaming.
- Respons hanya dianggap selesai setelah transport dan adapter mengembalikan respons lengkap yang tervalidasi.
- Respons lengkap, bukan potongan parsial, diteruskan ke HISTORY.
- Kegagalan streaming ditampilkan sebagai kegagalan request dan tidak diulang otomatis.

## Credential Vault
Vault tersedia melalui submenu dan perintah lanjutan:
- `/vault status` — status terkunci/terbuka tanpa informasi rahasia.
- `/vault init` — membuat Vault baru.
- `/vault unlock` — membuka Vault.
- `/vault lock` — mengunci Vault.
- `/vault add <provider>` — menyimpan credential melalui input tersembunyi.
- `/vault remove <provider>` — verifikasi passphrase sebelum menghapus.
- `/vault list` — hanya menampilkan nama provider yang memiliki credential.

Credential tidak boleh ditampilkan atau dicatat dalam output.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — Implemented Menu Behavior 2026-11-28

Menu Help dan submenu Credential Vault menggunakan loop interaktif sehingga setelah suatu tindakan, pengguna tetap berada di submenu sampai memilih kembali. Pada submenu Vault, pilihan `0` berarti kembali ke menu utama. Pilihan status dan daftar credential tidak menampilkan nilai rahasia.

Perbaikan menu Vault diuji dengan tes regresi yang memastikan status UNLOCKED dan daftar provider berkredensial tampil tanpa menutup submenu. Uji manual clean-test juga dikonfirmasi berhasil.

Daftar menu utama historis di atas harus dibaca bersama implementasi aktual `src/cyhoedduss/app.py`; jangan menganggap daftar lama sebagai bukti bahwa seluruh label/opsi masih identik.
