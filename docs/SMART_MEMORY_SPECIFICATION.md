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
