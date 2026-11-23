# Security Policy

Keamanan adalah fondasi sejak awal.

## Aturan
- Jangan menyimpan API key di source code, Git, log, atau database riwayat.
- Input kredensial tidak boleh menampilkan rahasia.
- Batasi izin akses file.
- Gunakan HTTPS dan verifikasi sertifikat TLS.
- Terapkan validasi input dan timeout.
- Jangan mengeksekusi input atau konfigurasi sebagai kode.
- Samarkan rahasia pada pesan error dan log.
- Pisahkan kredensial dan konfigurasi tiap provider.

## History
Riwayat disimpan lokal, terpisah per provider, dan dipertahankan tanpa batas waktu sampai pengguna menghapusnya.

## Audit
Catat perubahan dan hasil pengujian tanpa merekam API key atau rahasia. Status keamanan hanya boleh ditampilkan jika sudah diperiksa.
