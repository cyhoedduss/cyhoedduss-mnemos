# Roadmap 2 — NEXUS v1.0 Evaluation & Improvement

Tanggal penutupan teknis dan dokumentasi: 2026-11-29

## 1. Ringkasan

Roadmap 2 berfokus pada evaluasi dan peningkatan NEXUS v1.0:
arsitektur, keamanan, provider, penyimpanan, UI/operasional,
kualitas kode, dan pengujian regresi.

Pemeriksaan teknis utama telah diselesaikan berdasarkan cakupan
dan bukti pengujian yang tersedia. Keamanan dinilai berdasarkan
pengujian yang benar-benar dilaksanakan, bukan klaim kebal terhadap
seluruh ancaman.

## 2. Perubahan utama

- Smart Memory dikeluarkan dari runtime dan konfigurasi aktif NEXT.
  Modul dan spesifikasi historis dipertahankan sebagai arsip.
- HISTORY lokal menggunakan enkripsi Fernet dengan kunci yang
  diturunkan dari Credential Vault dan salt acak tersendiri.
- HISTORY lama dihapus secara permanen atas persetujuan pemilik
  proyek. HISTORY baru dimulai dalam keadaan terenkripsi.
- Akses SQLite dipusatkan melalui `storage/database.py`.
- Pemeriksaan identitas direktori dan file database diperkuat,
  termasuk penggunaan file descriptor dan pemeriksaan sebelum
  COMMIT.
- Integrasi dan regresi Gemini, Groq, OpenRouter, Vault, Persona,
  routing, UI, serta validasi request diperiksa.
- OpenRouter tetap ditunda; AI Horde tetap eksperimental dan
  bukan provider aktif mainline.

## 3. SEC-004 — Enkripsi HISTORY

Status: implementasi dan validasi operasional selesai.

- HISTORY menggunakan `HistoryCipher`.
- Kunci diturunkan melalui mekanisme Credential Vault dengan salt
  acak 16 byte.
- Judul dan isi pesan dienkripsi sebelum disimpan.
- Tidak ada fallback plaintext jika dekripsi gagal.
- Aplikasi membatasi penyimpanan HISTORY ketika Vault terkunci
  atau status migrasi memerlukan tindakan.
- Pengujian operasional membuktikan satu sesi Gemini dan dua pesan
  tersimpan dalam bentuk terenkripsi dan dapat dibaca kembali
  melalui aplikasi setelah Vault dibuka.
- HISTORY lama dihapus sesuai keputusan pemilik proyek; data
  Persona, app_state, dan data lain yang tidak termasuk HISTORY
  tidak ikut dihapus.

Batas verifikasi: pengujian ini bukan sertifikasi kriptografi
independen atau penetration test profesional.

## 4. SEC-005 — Integritas identitas database

Status: implementasi dan pengujian sesuai cakupan saat ini selesai.

- File database diperiksa melalui file descriptor.
- Identitas direktori induk dan entri database diverifikasi.
- Penggantian path pada titik pemeriksaan yang diuji ditolak.
- Penggantian database saat transaksi aktif dideteksi sebelum
  COMMIT; transaksi pada database asli dibuktikan rollback.
- Tes database terbaru: 11 passed, 1 skipped.

Batas teknis: pemeriksaan identitas tidak memberikan jaminan
atomis terhadap proses berbahaya dengan UID yang sama yang
mengganti file tepat di antara pemeriksaan dan COMMIT.
Perlindungan ini tidak boleh diklaim mencegah semua kemungkinan
manipulasi oleh proses dengan hak akses yang sama.

## 5. Hasil pengujian

Pengujian dijalankan dalam kelompok untuk mengurangi risiko
kehabisan sumber daya Termux.

Rekap kelompok pengujian yang telah dijalankan:
- 458 passed
- 3 skipped
- 0 failed

Tiga tes yang dilewati berkaitan dengan pemeriksaan hard-link
yang tidak didukung oleh lingkungan platform saat pengujian.

Sebanyak 27 dari 28 modul tes NEXT telah dijalankan dalam
kelompok pengujian. `tests/test_memory.py` tidak dijalankan
karena merupakan tes modul Smart Memory historis yang sudah
dikeluarkan dari runtime NEXT.

Pengujian ulang khusus setelah perubahan SEC-005:
- `tests/test_database.py`: 11 passed, 1 skipped.
- `tests/test_history_encryption.py`: 6 passed.

Hasil pengujian ulang tersebut tidak ditambahkan lagi ke total
458 passed karena merupakan pengujian ulang modul yang sudah
tercakup dalam rekap kelompok.

Pemeriksaan `git diff --check` terakhir menghasilkan exit code 0.
Pengujian seluruh suite dalam satu proses tidak diulang karena
percobaan sebelumnya menyebabkan aplikasi Termux berhenti.
Tidak ada klaim bahwa seluruh suite telah lulus dalam satu proses.

## 6. Batas kualifikasi provider

- Gemini dan Groq merupakan prioritas provider aktif.
- Pengujian offline dan integrasi tercakup dalam kelompok tes.
- Terdapat bukti smoke test live NEXUS Groq menggunakan
  `openai/gpt-oss-20b`.
- Bukti API langsung Gemini tidak otomatis berarti seluruh model
  telah lulus uji live melalui NEXUS.
- OpenRouter tetap ditunda dan tidak dikualifikasi secara
  operasional.
- AI Horde tetap eksperimental.
- Kuota dan ketersediaan paket gratis provider pihak ketiga tidak
  dijamin oleh CYHOEDDUSS.

## 7. Batasan dan risiko tersisa

- Tiga pengujian hard-link tidak dapat dilaksanakan pada platform.
- Belum ada penetration test independen atau sertifikasi keamanan.
- Perlindungan SEC-005 memiliki batasan terhadap proses berbahaya
  dengan UID yang sama sebagaimana dijelaskan di atas.
- Kualifikasi live provider hanya berlaku pada bukti pengujian
  yang tercatat, bukan seluruh model atau seluruh kondisi layanan.
- Keamanan perlu ditingkatkan secara bertahap seiring perkembangan
  arsitektur dan fitur CYHOEDDUSS.

## 8. Tata kelola dan keputusan

- Roadmap tetap berurutan dan tidak berubah tanpa persetujuan
  pemilik proyek.
- Bug dikelola melalui jalur pemeliharaan terpisah.
- Backup dan artefak audit dipertahankan.
- Tidak ada commit yang dilakukan sebagai bagian dari laporan ini.
- Dokumentasi ini tidak menyatakan produk telah dirilis atau
  seluruh provider telah dikualifikasi.

## 9. Kesimpulan

Pekerjaan teknis utama Roadmap 2 telah diselesaikan berdasarkan
cakupan pemeriksaan dan bukti pengujian yang tersedia. Hasil,
keterbatasan, dan risiko dicatat secara transparan.

Peningkatan keamanan tetap menjadi proses berkelanjutan dan dapat
dilakukan seiring perkembangan CYHOEDDUSS, tanpa mengklaim
perlindungan absolut terhadap seluruh ancaman.
