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

## Addendum: Keamanan Persona

- Instruksi Persona tidak boleh menimpa batas keamanan sistem.
- Konten Persona diperlakukan sebagai data konfigurasi, bukan kode.
- Persona tidak boleh mengakses atau mengungkap kredensial provider.
- Penyimpanan Persona mengikuti prinsip izin file minimum.
- Validasi input dan batas ukuran diterapkan pada data Persona.
- Penggunaan Persona dan adapter harus diuji terhadap prompt injection,
  kebocoran rahasia, dan perubahan instruksi yang tidak diinginkan.

## Smart Memory Security

- Memori diperlakukan sebagai data tidak tepercaya, bukan instruksi sistem.
- Memori tidak boleh menyimpan kredensial atau rahasia autentikasi.
- Akses memori mengikuti izin minimum.
- Pengguna dapat melihat, mengubah, dan menghapus memori.
- Penggunaan memori harus diuji terhadap kebocoran data dan prompt injection.
