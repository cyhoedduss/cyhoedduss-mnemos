# Credential Vault Session Design
## CYHOEDDUSS NEXUS — Phase 4 Readiness

**Status:** Keputusan desain disetujui; implementasi fondasi sesi sedang diverifikasi.
**Sasaran:** Lazy Vault Unlock pada NEXUS CLI Android Termux.

## 1. Tujuan

Credential Vault tidak dibuka saat startup. Vault baru dibuka ketika
pengguna menjalankan operasi yang benar-benar memerlukan API credential.
Setelah berhasil dibuka, Vault dapat digunakan sepanjang sesi aplikasi
tanpa meminta passphrase untuk setiap request.

## 2. State model

| State | Arti | Perilaku |
|---|---|---|
| LOCKED | Tidak ada objek Vault aktif | Tidak ada credential yang dapat diambil |
| UNLOCKED | Autentikasi berhasil pada sesi ini | Credential dapat digunakan sesuai kebutuhan |
| CLOSED | Sesi aplikasi berakhir atau Vault ditutup | Referensi rahasia pada objek Vault dibersihkan sebaik mungkin |

Transisi:
- Startup -> LOCKED.
- Operasi ber-kredensial saat LOCKED -> prompt passphrase tersembunyi -> UNLOCKED
  hanya jika autentikasi berhasil.
- `/vault lock` dari UNLOCKED -> LOCKED; manager tetap dapat melakukan unlock kembali.
- Exit atau exception pada loop utama -> penutupan dalam blok `finally`.
- Kegagalan autentikasi -> tetap LOCKED; jangan mengirim request.

## 3. Startup dan unlock

1. NEXUS memulai tanpa meminta passphrase.
2. Fitur lokal yang tidak memerlukan provider credential tetap tersedia.
3. Sebelum request provider ber-kredensial, CLI memeriksa state Vault.
4. Jika LOCKED, CLI meminta passphrase dengan `getpass` atau mekanisme
   terminal setara yang tidak menampilkan input.
5. Untuk Vault yang sudah ada, autentikasi dilakukan dengan membuka file
   terenkripsi. Untuk Vault baru, pembuatan Vault harus menjadi alur setup
   eksplisit dengan konfirmasi passphrase; jangan membuat Vault baru secara
   diam-diam hanya karena autentikasi gagal.
6. Setelah berhasil, objek Vault disimpan oleh komponen pengelola sesi,
   bukan oleh ConfigManager atau provider adapter.

## 4. Penggunaan credential

- Credential diambil tepat sebelum proses autentikasi request.
- Credential tidak dimasukkan ke ProviderRequest, HISTORY, Persona,
  Smart Memory, konfigurasi biasa, atau log.
- Adapter menerima credential melalui jalur autentikasi yang terdefinisi
  dan tidak menyimpannya setelah request selesai.
- Error HTTP dan exception harus disanitasi agar header Authorization,
  API key, dan passphrase tidak muncul.
- Jika credential tidak tersedia, request dihentikan dengan pesan aman
  yang menjelaskan provider memerlukan konfigurasi credential.

## 5. Operasi sensitif

- Add/update/delete credential memerlukan verifikasi passphrase ulang.
- Perubahan passphrase memerlukan passphrase lama dan passphrase baru
  yang dimasukkan dua kali secara tersembunyi.
- `/vault list` hanya menampilkan ID provider, tidak menampilkan nilai key.
- `/vault status` hanya menunjukkan state sesi; tidak menampilkan path atau detail filesystem Vault.
- `/vault lock` menutup sesi dan menghapus referensi aktif.

## 6. Penutupan dan batas memori

Metode `close()` pada CredentialVault harus:
- Mengosongkan mapping credential internal.
- Menghapus referensi objek Fernet dan salt.
- Menghapus atau menimpa buffer passphrase yang dapat dimutasi, bila desain
  implementasi memungkinkan.
- Menandai objek sebagai tertutup agar semua operasi berikutnya ditolak.
- Idempotent: pemanggilan lebih dari sekali aman.

Python tidak memberikan jaminan zeroization untuk semua salinan immutable
atau salinan internal library kriptografi. `close()` adalah pengurangan
masa hidup referensi dan pembersihan best-effort, bukan jaminan bahwa semua
byte rahasia hilang dari RAM.

## 7. Kegagalan dan pemulihan

- Passphrase salah: tetap LOCKED; tidak ada fallback plaintext.
- File rusak atau versi tidak didukung: fail closed dan tampilkan error umum.
- Vault terkunci: fitur provider yang memerlukan key tidak berjalan sampai
  unlock berhasil.
- Passphrase terlupa: tidak ada recovery/backdoor; buat Vault baru hanya
  setelah pengguna memahami bahwa credential lama tidak dapat dipulihkan.
- Reset Vault tidak boleh terjadi otomatis setelah kegagalan unlock.

## 8. Kebijakan penguncian sesi

Rancangan awal:
- Vault tetap UNLOCKED selama sesi NEXUS setelah unlock pertama.
- Pengguna dapat mengunci manual.
- Aplikasi mengunci Vault ketika keluar, termasuk jalur exception normal
  melalui `finally`.
- Auto-lock idle tidak diwajibkan untuk versi awal. Vault tetap terbuka
  sampai dikunci manual atau aplikasi berakhir.

## 9. Integrasi arsitektur

- CLI: meminta passphrase secara tersembunyi dan menampilkan status.
- Session/Vault Manager: memiliki state LOCKED/UNLOCKED dan lifecycle.
- CredentialVault: bertanggung jawab atas penyimpanan terenkripsi dan
  operasi file, bukan interaksi terminal.
- CoreEngine: meminta credential melalui dependency/interface yang jelas
  hanya untuk provider yang memerlukannya.
- Provider adapter: menggunakan credential hanya untuk autentikasi transport.
- ConfigManager: tidak menyimpan passphrase atau API key.

## 10. Kriteria penerimaan sebelum provider transport

- Startup tidak meminta passphrase.
- Request tanpa kebutuhan credential tidak memicu unlock.
- Request provider ber-key meminta passphrase hanya jika Vault terkunci.
- Input passphrase dan API key tidak ditampilkan.
- Salah passphrase tidak mengirim request.
- Unlock berhasil berlaku untuk sisa sesi.
- Manual lock dan exit menutup Vault.
- Penutupan idempotent dan operasi pada objek tertutup ditolak.
- Add/update/delete meminta verifikasi ulang.
- Tidak ada credential/passphrase di config, history, persona, memory, log,
  atau pesan error.
- Tes mencakup startup, unlock, wrong passphrase, lock, close, exception,
  dan kebocoran rahasia.

## 11. Keputusan yang telah disetujui

- Lokasi default: `~/.local/share/cyhoedduss/vault.json`.
- Auto-lock idle tidak diwajibkan pada versi awal.
- Setup pertama kali dilakukan secara eksplisit dengan passphrase pilihan
  pengguna dan konfirmasi tersembunyi.
- CLI bertanggung jawab atas prompt tersembunyi; Vault Session Manager
  tidak membaca input terminal.
- `lock()` menutup objek Vault aktif dan mengembalikan manager ke LOCKED.
  Manager dapat dibuka kembali selama lifecycle-nya belum berakhir.
- `close()` menutup objek Vault aktif dan mengakhiri lifecycle manager
  secara permanen.
- Credential diteruskan melalui jalur autentikasi khusus, terpisah dari
  ProviderRequest dan konteks Persona/Memory.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — Implementation Status 2026-11-28

Desain lifecycle Vault telah diimplementasikan dan diuji pada clean-test. Menu Vault tetap terbuka setelah tindakan status dan daftar credential, serta kembali ke menu utama melalui pilihan `0`. Uji regresi menu Vault lulus dan pengujian manual clean-test dikonfirmasi berhasil.

Status desain ini menggantikan label lama “implementasi fondasi sesi sedang diverifikasi” untuk perilaku yang telah diuji. Hal ini tidak mengklaim semua jalur kegagalan atau semua opsi Vault telah diuji manual.
