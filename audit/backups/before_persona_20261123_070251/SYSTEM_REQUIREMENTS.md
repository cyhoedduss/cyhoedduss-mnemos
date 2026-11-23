# System Requirements

## Lingkungan
- Android dengan Termux.
- Python 3, Git, dan OpenSSL.
- Koneksi internet untuk API provider.

## Dependensi awal
- HTTPX: komunikasi API.
- Pytest: pengujian.
- SQLite: kandidat penyimpanan riwayat lokal.

## Kebutuhan fungsional
- Memilih provider dan model.
- Mengirim permintaan dan menerima respons.
- Menangani error, timeout, dan rate limit.
- Menyimpan, membuka, melanjutkan, dan menghapus riwayat secara manual.

## Kebutuhan keamanan
- API key tidak masuk source code, log, atau database percakapan.
- HTTPS dengan verifikasi sertifikat.
- Izin akses file yang ketat.
- Status sistem harus berdasarkan pemeriksaan nyata.
