> **STATUS: DITUNDA — BUKAN BAGIAN CYHOEDDUSS NEXUS v1.0**
>
> Dokumen ini dipertahankan sebagai arsip spesifikasi terdahulu. SMART MEMORY tidak boleh dikembangkan atau diaktifkan pada versi sekarang. Pertimbangan implementasi di versi mendatang memerlukan persetujuan eksplisit baru. Izin Memory provider harus tetap default-deny.

# SMART MEMORY SPECIFICATION

## Tujuan
Mengelola informasi kontekstual jangka panjang dengan kendali pengguna.

## Perbedaan dari HISTORY
HISTORY menyimpan arsip percakapan lengkap.
Smart Memory menyimpan informasi kontekstual terpilih.

## Fungsi
- Menyimpan dan mengambil memori relevan.
- Memperbarui dan menghapus memori.
- Menyediakan kontrol pengguna.
- Mengirim konteks melalui BRIDGE sesuai izin.

## Keamanan
Memori bukan instruksi sistem, tidak boleh menyimpan kredensial,
dan harus dilindungi dari akses tanpa izin.

## Pengujian
Uji relevansi, retrieval, penghapusan, privasi, dan kompatibilitas provider.


## Persetujuan Per Provider

- Pengiriman konteks Smart Memory memerlukan dua kondisi: fitur Smart Memory global aktif dan izin Memory untuk provider tujuan aktif.
- Persetujuan Memory terpisah dari persetujuan Persona.
- Provider baru selalu default-deny.
- CoreEngine mengendalikan penyisipan konteks; data memory_context dari request tidak boleh menjadi jalur untuk melewati izin.
- Pencabutan izin berlaku pada request berikutnya.
- Izin dihapus ketika provider di-unregister.
- Tanpa izin, request tetap berjalan tanpa konteks Smart Memory.
- Izin saat ini bersifat in-memory dan kembali nonaktif setelah restart aplikasi.

## Phase 7 — SMART MEMORY Development

Phase 7 berfokus pada penyelesaian SMART MEMORY sebelum pengujian
menyeluruh pada Phase 8 dan release v1.0 pada Phase 9.

### Ruang Lingkup

- Mengembangkan penyimpanan permanen menggunakan SQLite.
- Mendukung penyimpanan, pembacaan, pembaruan, dan penghapusan memori.
- Mengambil memori yang relevan untuk percakapan.
- Mempertahankan izin global dan izin per-provider.
- Menjaga pemisahan SMART MEMORY, HISTORY, dan SYSTEM PERSONA.
- Melindungi privasi dan tidak menyimpan credential atau API key.

### Kriteria Penyelesaian

- [ ] Memori tersimpan dan tetap tersedia setelah aplikasi restart.
- [ ] Pengguna dapat melihat, memperbarui, dan menghapus memori.
- [ ] Retrieval memori berjalan dengan relevan.
- [ ] Kontrol izin dan keamanan berfungsi dengan benar.
- [ ] Integrasi Conversation Engine berjalan dengan benar.
- [ ] Pengujian utama SMART MEMORY lulus.

Phase 7 dinyatakan selesai setelah seluruh kriteria diverifikasi.
Phase 8 tetap melakukan pengujian sistem sebelum release v1.0.
