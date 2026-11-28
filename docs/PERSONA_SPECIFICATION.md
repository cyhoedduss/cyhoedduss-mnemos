# PERSONA SPECIFICATION
## CYHOEDDUSS NEXUS

### 1. Tujuan
Menyediakan sistem Persona yang dapat digunakan lintas provider
melalui satu representasi internal CYHOEDDUSS.

### 2. Prinsip desain
- Satu format Persona internal.
- Adapter terpisah untuk setiap provider.
- Tidak mengasumsikan semua model berperilaku identik.
- Pengguna memiliki kendali atas Persona dan penggunaannya.
- Persona tidak dapat menimpa batas keamanan sistem.

### 3. Kemampuan pengguna
- Membuat Persona.
- Melihat dan mengubah Persona.
- Memilih Persona untuk percakapan.
- Menghapus Persona.

### 4. Struktur konseptual
Persona memiliki identitas, nama, deskripsi, instruksi,
dan metadata yang diperlukan. Skema teknis final ditetapkan
ketika implementasi dimulai.

### 5. Provider Adapter
Adapter menerjemahkan instruksi internal ke mekanisme yang
didukung API provider. Kemampuan, batasan, dan fallback
setiap provider harus didokumentasikan dan diuji.

### 6. Integrasi
Persona terintegrasi dengan BRIDGE dan AI Engine.
Riwayat percakapan tetap dikelola oleh HISTORY.

### 7. Keamanan
Persona diperlakukan sebagai data, bukan kode. Persona tidak
boleh mengakses kredensial atau melewati kebijakan keamanan.

### 8. Pengujian dan rilis
Uji kompatibilitas, fallback, konsistensi, prompt injection,
dan kebocoran rahasia. Rilis pada v1.0 hanya jika kriteria
pengujian terpenuhi.

### 9. Batasan
Persona dan Smart Memory adalah dua sistem terpisah. Persona
menyediakan instruksi/pola interaksi yang dipilih pengguna,
sedangkan Smart Memory menyediakan konteks terpilih yang dikelola
secara terpisah. Smart Memory tidak menjadi bagian dari objek
Persona dan tetap mengikuti spesifikasi serta izin Memory sendiri.


### 10. Persetujuan Per Provider

- Persona tidak dikirim ke provider secara otomatis.
- Pengguna harus memberikan izin Persona secara eksplisit untuk setiap provider.
- Izin Persona terpisah dari izin Smart Memory.
- Provider baru tidak memperoleh izin secara otomatis.
- Pencabutan izin berlaku pada request berikutnya.
- Izin dihapus ketika provider di-unregister.
- Tanpa izin, request tetap dapat dikirim tanpa instruksi Persona aktif.
- Izin saat ini hanya berlaku selama proses aplikasi berjalan dan kembali nonaktif setelah restart.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — Memory Boundary 2026-11-28

Persona tetap menjadi bagian target v1.0. SMART MEMORY tetap sistem terpisah, tetapi dikeluarkan dari ruang lingkup dan roadmap v1.0 serta tidak boleh dikembangkan atau diaktifkan. Seluruh izin Memory provider harus tetap default-deny. Bagian yang membahas Memory di dokumen ini hanya menjelaskan batas pemisahan arsitektur dan bukan rencana implementasi v1.0.
