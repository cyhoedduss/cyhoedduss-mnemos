# CYHOEDDUSS-MNEMOS — Panduan Pengguna Lengkap

> **"Satu Pikiran Lintas Model. Otonom Berkarya, Terkunci Aman di Genggamanmu."**

---

## 1. Filosofi & Wajah Baru CYHOEDDUSS-MNEMOS

**CYHOEDDUSS-MNEMOS** bukan lagi sekadar gerbang chat AI di terminal. Ia adalah **asisten AI pribadi yang otonom, berkesinambungan, dan sadar keamanan** — dirancang khusus agar bisa berjalan ringan di Android Termux, diakses nyaman lewat Web UI di browser HP, maupun dikendalikan dari Terminal dan Telegram.

Tiga prinsip utama yang menopang CYHOEDDUSS-MNEMOS hari ini:
1. **Lanjutan Lintas Provider:** Percakapan, memori jangka panjang (*Smart Memory*), dan riwayat sesi terenkripsi tetap utuh meski kamu berganti-ganti model dan provider AI.
2. **Otonom namun Terkendali:** Agen bisa meriset web, mengelola proyek multi-file, menulis lalu menguji kode Python, hingga membagi kerja ke beberapa sub-agen secara paralel — namun **seluruh aksi tulis dan eksekusi terkunci di folder kerja khusus** dan aksi sensitif selalu menunggu persetujuanmu.
3. **Privasi Berlapis:** API key dan riwayat tersimpan di *Credential Vault* terenkripsi, sementara file sensitif di penyimpanan HP bisa dikunci terpisah dengan **Brankas `.cyenc`** yang tidak dapat disentuh oleh AI.

---

## 2. Instalasi & Menjalankan

### Instalasi Cepat di Termux (Android Non-Root)
```bash
termux-setup-storage && pkg install -y curl && curl -fsSL https://github.com/cyhoedduss/cyhoedduss-mnemos/releases/download/v2.9.0/installer.sh -o installer.sh && bash installer.sh
```

### Pembaruan dari GitHub
```bash
cd ~/MNEMOS && git pull --ff-only origin master
```

### Menjalankan Aplikasi
Ketik langsung dari mana saja di Termux:
```bash
cyhoedduss
```
Saat pertama kali berjalan, ikuti menu setup untuk:
1. Membuat/membuka **Credential Vault** (dengan passphrase pribadimu).
2. Memasukkan API key untuk provider yang ingin dipakai.
3. Mengaktifkan **Smart Memory** dan memilih antarmuka utama (**Web UI** disarankan).

---

## 3. Provider & Hybrid Native Function Calling

CYHOEDDUSS-MNEMOS mendukung banyak provider sekaligus:
- **5 Provider dengan Hybrid Native Function Calling:** `gemini`, `groq`, `openrouter`, `zai`, dan `cloudflare`.
  - Pemanggilan *tool* dilakukan langsung lewat skema fungsi resmi (*native*) masing-masing API agar lebih cepat dan akurat, dengan **fallback otomatis** ke mode JSON teks apabila suatu model belum mendukung parameter `tools`.
- **Provider Tambahan:** `aihorde`, `powerbrain`, dan `deepseek_web`.

Di **Web UI**, dropdown **Provider** dan **Model** di sidebar saling tersinkronisasi otomatis sehingga pilihan model selalu sesuai dengan provider yang aktif.

---

## 4. Panduan Antarmuka Web UI

Web UI berjalan lokal di `http://127.0.0.1:<port>` dengan token sesi acak yang aman. Ketuk ikon **`☰`** di pojok kiri atas untuk membuka sidebar:

### A. Manajemen Sesi
- **`+ Sesi Baru`**: Memulai percakapan baru tanpa menghapus riwayat lama.
- **Daftar Sesi**:
  - Ketuk judul sesi untuk berpindah dan memuat ulang riwayat percakapan.
  - Ketuk ikon **`✎`** untuk mengubah nama sesi.
  - Ketuk ikon **`✕`** (lalu konfirmasi `✓`) untuk menghapus sesi secara langsung.

### B. Panel `⚙ Setelan` (Saklar + Pengelolaan Isi)
Setiap fitur memiliki saklar **ON/OFF** sekaligus tombol kelola di sebelah kanannya:

1. **Agent Mode** (`Skill ▸`)
   - Saat **ON**, seluruh *tool* agen otomatis aktif.
   - Ketuk **`Skill ▸`** untuk membuka panel **Skill Agent**:
     - Memilih atau menonaktifkan **Skill Aktif** untuk mengarahkan gaya kerja agen.
     - Membuat skill baru (`+ Skill Baru`), mengedit deskripsi/instruksi skill custom maupun 5 skill `[bawaan]`.
     - Menghapus skill custom, atau menekan **Reset** pada skill `[bawaan]` untuk mengembalikannya ke isi default asli.
2. **Tugas Panjang** (`Log ▸`)
   - Saat **ON**, batas langkah agen naik dari 4 menjadi **12 langkah** (*deep task*), dilengkapi **Loop Breaker** untuk mencegah pengulangan tool yang sama berturut-turut.
   - Ketuk **`Log ▸`** untuk membuka **Log Aktivitas Agent**: menampilkan hingga 40 jejak pemanggilan tool terbaru (termasuk aktivitas sub-agen berlabel `[peran]`) lengkap dengan jam dan argumen singkatnya.
3. **Smart Memory** (`Isi ▸`)
   - Mengaktifkan/mematikan memori lintas sesi.
   - Ketuk **`Isi ▸`** untuk mencari memori tersimpan, mengatur **Simpan Otomatis ON/OFF**, **Hapus Semua**, **Edit** isi atau kategori, **Pulihkan** versi lama, dan **Hapus** memori (`/ingat`).
4. **Akses Storage** (`Isi ▸`)
   - Memberi/mencabut izin agen terhadap folder kerja `/sdcard/Download/cyhoedduss-storage`.
   - Ketuk **`Isi ▸`** untuk melihat daftar folder (termasuk folder kosong), daftar file, **Lihat Isi** file teks secara *read-only*, serta mengelola bagian **SAMPAH (`.trash`)** dengan tombol **Pulihkan** atau **Kosongkan Sampah**.

---

## 5. Panduan Percakapan Terminal & Perintah Penting

Jika menggunakan mode Terminal (atau mengetik perintah slash di Web UI), berikut perintah yang tersedia:

| Perintah | Fungsi |
| :--- | :--- |
| `/help` | Menampilkan daftar perintah yang tersedia |
| `/agent on\|off\|status` | Menyalakan, mematikan, atau cek status Agent Mode |
| `/skill list\|use <nama>\|clear\|create` | Mengelola dan mengaktifkan skill prosedural |
| `/memory on\|off\|list\|search` | Mengelola Smart Memory dan kandidat memori |
| `/storage list\|info\|read\|write` | Melihat, membaca, atau menulis file di `cyhoedduss-storage` |
| `/storage access on\|off\|status` | Mengatur izin agen terhadap folder storage |
| `/brankas list\|encrypt\|decrypt` | Mengunci atau membuka file terenkripsi `.cyenc` |
| `/logs` | Menampilkan 10 error terbaru (terbaru di atas) |
| `/logs <ID>` | Melihat detail satu error beserta jejaknya (`E-xxxxxx`) |
| `/logs clear` | Menghapus semua log error (tidak bisa dibatalkan) |
| `/compact` | Meringkas konteks percakapan panjang agar hemat token |
| `/schedule` | Mengatur tugas terjadwal otomatis (terhubung ke Telegram) |
| `/back` / `/menu` | Kembali ke menu utama (Terminal) |

---

## 6. Autonomous Agent & Multi-Agent System

CYHOEDDUSS-MNEMOS memisahkan secara tegas **2 lokasi akses agen**:

1. **Workspace Proyek (`~/MNEMOS`) — *Read-Only***
   - Agen hanya dapat melihat dan membaca kode proyek (`list_workspace_files`, `read_workspace_file`). Tidak ada izin tulis, ubah, atau eksekusi di sini.
2. **Storage Kerja (`/sdcard/Download/cyhoedduss-storage`) — *Sandbox Otonom*** (saat **Akses Storage** ON)
   - **Manajemen File & Subfolder:** Agen dapat membuat subfolder hingga 6 level (`create_storage_dir`), menulis & mengedit file teks/kode (`write_storage_file`, `edit_storage_file`), membaca (`read_storage_file`), menyalin (`copy_storage_file`), memindah/rename (`move_storage_file`), dan mencari teks/regex maupun nama file (`search_storage`).
   - **Soft-Trash Aman:** Agen tidak bisa menghapus permanen. Perintah `trash_storage_file` hanya memindahkan file atau folder utuh ke subfolder `.trash/` agar selalu bisa kamu pulihkan dari Web UI.
   - **Eksekusi Python Terisolasi (`run_storage_python`):**
     - Agen dapat menulis script `.py` lalu mengajukannya untuk dijalankan dan memperbaiki error dari output `stdout`/`stderr`.
     - **Lapisan Keamanan:** Dilindungi *AST guard* + **runtime `sys.addaudithook`** (memblokir akses ke luar `cyhoedduss-storage`, file `.cyenc`, `subprocess`, `ctypes`, dan koneksi jaringan), verifikasi hash **SHA-256** anti-tampering, `env` bersih tanpa kunci Vault/API, `HOME`/`TMPDIR` terisolasi di `.sandbox_tmp`, timeout 15–30 detik, serta **preview kode otomatis + wajib konfirmasi ketik `ya`** darimu sebelum script benar-benar dieksekusi.
   - **Multi-Agent Paralel (`delegate_tasks`):**
     - Dengan kalimat alami seperti *"bagi tugas ini secara paralel ke 2 sub-agent..."*, agen utama dapat menjalankan hingga **4 sub-agen spesialis** secara bersamaan (dengan timeout 45 detik per sub-agen, anti-rekursi, validasi `target_file` unik, dan *write lock* agar tidak bentrok).

---

## 7. Keamanan Data & Brankas File (`.cyenc`)

- **Credential Vault:** Semua API key dan database riwayat/memori dilindungi enkripsi dengan izin file ketat (`0o700`/`0o600`).
- **Izin Riwayat di Mode Agent:** Secara default **OFF** demi privasi. Aktifkan per provider dengan `/history allow on` (matikan dengan `/history allow off`, cek dengan `/history allow status`).
- **Hasil Terakhir Jadwal:** Gunakan `/schedule output NOMOR` untuk melihat output terakhir jadwal yang tersimpan (termasuk saat pengiriman Telegram gagal).
- **Brankas File Portabel (`.cyenc`):**
  - Melalui menu `13. Brankas File (.cyenc)` atau perintah `/brankas`, kamu bisa mengenkripsi file di `cyhoedduss-storage` menggunakan **AES-256-GCM + Scrypt** dengan passphrase tersendiri.
  - Brankas `.cyenc` **terisolasi total** dari Vault utama, Smart Memory, History, dan **diblokir** dari pembacaan, pemindahan, soft-trash, maupun eksekusi oleh Agent AI.

---

## 8. Telegram Bot & Penjadwalan

- Melalui menu setup Telegram, kamu dapat menghubungkan bot Telegram pribadimu (dikunci hanya untuk `telegram_allowed_user_id` milikmu).
- Tugas yang dijadwalkan lewat `/schedule` dapat dijalankan otomatis di latar belakang melalui `--run-due-jobs` dan mengirimkan hasilnya langsung ke Telegram-mu.

---

## 9. Log Error & Melacak Bug

- **Lokasi file:** `~/.local/state/cyhoedduss/logs/errors.jsonl` (format JSON Lines, satu baris = satu entri; baru muncul setelah ada error).
- **Rotasi otomatis:** Maksimal 1 MB per file, arsip `.1` sampai `.3`.
- **Perintah cepat:**
  - `/logs` untuk melihat 10 error terbaru.
  - `/logs E-xxxxxx` untuk melihat detail `where` dan `trace`.
  - `/logs clear` untuk mengosongkan log.
- **Catatan:** Error berulang dicatat pada kejadian ke-1, 10, 100, dst. (ditandai `10+`), dan error provider tetap tercatat meski berhasil diselamatkan fallback. Sensor rahasia berbasis pola, jadi periksa isi pesan sebelum membagikannya.

## Bot Telegram di Grup

- Sebut bot di dalam pesan, misalnya `apa kabar @namabot`. Hanya pemilik yang dijawab.
- Tersedia pencarian web dan baca tautan. Memori, riwayat, file, persona, dan perintah `/` tidak aktif.
- Bila tombol kirim hilang saat pesan diawali `@namabot`, matikan Inline Mode di @BotFather.
- Pesan yang dikirim saat bot mati tidak akan dijawab.
