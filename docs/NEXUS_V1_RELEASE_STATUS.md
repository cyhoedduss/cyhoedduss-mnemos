# CYHOEDDUSS NEXUS v1.0 — Status Rilis dan Catatan Audit

**Tanggal pembaruan:** 2026-11-28
**Status:** Pengujian utama dan pembaruan dokumentasi selesai; pemeriksaan commit dan pembersihan direktori masih berlangsung.

## 1. Ruang lingkup dan keputusan yang berlaku

Termasuk dalam target v1.0:
- CLI native Termux.
- BRIDGE dan integrasi provider melalui adapter.
- Pemilihan provider/model berdasarkan katalog yang telah diverifikasi.
- Credential Vault untuk penyimpanan kredensial terenkripsi.
- HISTORY lokal per provider menggunakan SQLite.
- System Persona CYHOEDDUSS dan integrasinya melalui jalur provider.
- Validasi, kontrol izin, keamanan transport, pengujian, dan dokumentasi.

Tidak termasuk dalam v1.0:
- SMART MEMORY: tidak dikembangkan dan tidak diaktifkan. Spesifikasi lama dipertahankan sebagai arsip historis. Izin Memory provider harus tetap default-deny.
- Backup/restore: tidak dikembangkan sebagai fitur v1.0 dan bukan release gate.
- GUI atau TUI layar penuh.
- Aktivasi operasional OpenRouter.
- Aktivasi AI Horde sebagai provider utama.

Setiap perubahan terhadap keputusan tersebut memerlukan persetujuan eksplisit pemilik proyek.

## 2. Bukti pengujian

| Pemeriksaan | Hasil |
|---|---|
| Full pytest suite pada clean-test | 470 passed, 3 skipped |
| Tes aplikasi terfokus setelah perbaikan Vault | 34 passed |
| Tes regresi menu Vault baru | 1 passed |
| Instalasi paket pada lingkungan clean-test | Berhasil |
| Uji manual menu Help | Lulus menurut konfirmasi pengguna |
| Uji manual menu Vault | Lulus menurut output dan konfirmasi pengguna |
| Uji percakapan dengan provider pada instalasi bersih | Dinyatakan lulus oleh pemilik proyek |

Tiga tes dilewati karena lingkungan Termux tidak menyediakan dukungan hard-link yang dibutuhkan tes tersebut. Hasil ini bukan kegagalan assertion.

Uji instalasi bersih menggunakan direktori `~/CYHOEDDUSS-CLEAN-TEST` dan HOME terpisah `~/CYHOEDDUSS-TEST-HOME`. Hasil tersebut tidak dengan sendirinya membuktikan semua kombinasi provider/model, seluruh kondisi jaringan, atau kesiapan produksi.

## 3. Perbaikan antarmuka yang telah diverifikasi

- Menu Help dipertahankan dalam loop sampai pengguna memilih kembali/keluar dari menu.
- Menu Credential Vault dipertahankan dalam loop sampai pengguna memilih `0` untuk kembali.
- Regresi Vault mencakup tampilan status UNLOCKED, daftar provider berkredensial, dan penutupan aplikasi.
- Patch `src/cyhoedduss/app.py` dan `tests/test_app.py` pada repository utama memiliki SHA-256 identik dengan pasangan file pada clean-test saat diverifikasi.

Perbaikan ini tidak berarti seluruh opsi antarmuka dan seluruh jalur interaksi telah mendapat pengujian manual menyeluruh.

## 4. Provider dan batas kualifikasi

- Gemini dan Groq merupakan provider aktif yang diprioritaskan.
- Gemini memiliki bukti pengujian API langsung untuk model yang dicatat dalam `PROVIDER_SPECIFICATION.md`; bukti tersebut tidak boleh disebut sebagai live NEXUS test kecuali tes live tersebut benar-benar dilakukan.
- Groq memiliki bukti pengujian API langsung dan smoke test live NEXUS yang dicatat dalam dokumentasi provider.
- Uji percakapan provider pada clean-install dinyatakan lulus oleh pemilik proyek. Provider, model, dan rincian sesi tidak ditambahkan di sini karena belum dicatat secara spesifik dalam bukti percakapan.
- OpenRouter tetap ditunda, tidak otomatis terdaftar, dan tidak diklaim lolos pengujian operasional.
- AI Horde tetap eksperimental.

## 5. Status keamanan dan risiko

| ID | Status | Catatan |
|---|---|---|
| SEC-001 | Diterapkan dan diuji | Verifikasi passphrase ulang sebelum perubahan kredensial Vault. |
| SEC-002 | Diterapkan dan diuji | Validasi credential stream Gemini/Groq terhadap karakter CR/LF. |
| SEC-003 | Diterapkan dan diuji | Validasi penyelesaian stream Gemini; respons tidak lengkap ditolak dan tidak disimpan sebagai pertukaran lengkap. |
| SEC-004 | Keterbatasan terbuka | SQLite HISTORY tidak dienkripsi saat tersimpan. Izin direktori 0700 dan file database 0600 telah diverifikasi. Ini bukan enkripsi at-rest. |
| SEC-005 | Ditunda, belum diselesaikan | Potensi TOCTOU antara validasi file descriptor dan `sqlite3.connect(path)`. Tidak boleh ditandai selesai atau diperbaiki tanpa persetujuan dan audit tersendiri. |

Risiko lain:
- Tiga tes hard-link belum berjalan pada platform ini.
- Izin Persona/Memory bersifat process-local dan kembali default-deny setelah restart.
- Python tidak menjamin zeroization kriptografis untuk seluruh salinan secret immutable di memori.
- Pengujian offline tidak membuktikan seluruh perilaku jaringan produksi.
- Kuota, rate limit, harga, ketersediaan, dan stabilitas jangka panjang provider dapat berubah.
- Backup/restore tidak tersedia sebagai fitur v1.0; pengguna harus memahami risiko kehilangan data lokal.

## 6. Storage dan privasi

HISTORY disimpan lokal menggunakan SQLite di `~/.local/share/cyhoedduss/nexus.db`. Database tidak mengandung API key atau passphrase Vault. Izin direktori dan file database telah diverifikasi pada lingkungan yang diuji.

**SEC-004 tetap terbuka:** izin filesystem membatasi akses pengguna lain, tetapi tidak mengenkripsi isi database saat media penyimpanan dibaca di luar konteks izin tersebut.

Credential Vault disimpan terpisah dari konfigurasi biasa dan HISTORY. Rahasia tidak boleh dicetak, dicatat dalam log, atau dikirim melalui pesan percakapan audit.

## 7. Audit dan perubahan

- Branch kerja yang diperiksa: `master`.
- Commit dasar saat pemeriksaan dokumentasi: `b88ba00`.
- Perubahan source dan test masih berada di working tree saat dokumentasi ini disusun.
- Backup `.bak` dan arsip audit merupakan bahan bukti historis dan tidak boleh dihapus dalam pembersihan rutin.
- Commit hanya dilakukan setelah diff ditinjau, pengujian ulang yang relevan selesai, dan tidak ada rahasia atau backup yang ikut staged.
- Pembersihan direktori dilakukan terpisah setelah commit diverifikasi.

## 8. Pekerjaan tersisa sebelum keputusan rilis

1. Meninjau diff source, test, dan dokumentasi sebelum commit.
2. Memastikan tidak ada rahasia atau file backup yang ikut commit.
3. Melakukan commit yang teridentifikasi jelas setelah staged diff disetujui.
4. Memverifikasi commit dan working tree.
5. Melakukan pembersihan direktori secara selektif dengan mempertahankan arsip audit dan bukti yang diwajibkan.
6. Melakukan pemeriksaan akhir rilis dan mencatat setiap risiko yang tetap diterima/ditunda.

Lulus clean-install adalah checkpoint pengujian yang penting, bukan klaim bahwa seluruh risiko keamanan atau seluruh release gate telah ditutup.
