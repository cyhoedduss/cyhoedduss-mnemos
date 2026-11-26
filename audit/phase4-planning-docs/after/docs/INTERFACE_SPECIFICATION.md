# Interface Specification — NEXUS

## Identitas
- Header: CYHOEDDUSS NEXUS
- Subtitle: Intelligent & Secure AI Provider Gateway
- Prompt: NEXUS >
- Petunjuk: Gunakan /help untuk perintah operasional.
- Mint Green: #70DDB5
- Cyan: #55C7E8

## Tampilan
CLI native Termux menggunakan stdin/stdout, bukan GUI atau TUI layar penuh.
Divider adaptif maksimal 64 karakter.
Lebar terminal minimum target: 24 kolom.

## Ketentuan
Pertahankan referensi visual pengguna. Status koneksi dan keamanan harus berasal dari pemeriksaan aktual. Input percakapan hanya dikirim setelah provider dipilih dengan jelas. Tidak ada perintah Smart Memory.

## Addendum: Pengelolaan Persona

NEXUS direncanakan menyediakan operasi untuk:
- Melihat daftar Persona.
- Membuat Persona.
- Melihat dan mengubah Persona.
- Memilih Persona untuk percakapan.
- Menghapus Persona.

Nama perintah dan detail interaksi ditetapkan pada Phase 6.
Antarmuka terminal tetap mengikuti desain NEXUS yang telah disepakati.

## Smart Memory Interface

NEXUS direncanakan menyediakan perintah untuk melihat, mengubah,
menghapus, dan mengatur penggunaan Smart Memory.
Detail perintah ditetapkan pada Phase 6.


## Credential Vault Interface — Planned

Pengelolaan Vault direncanakan menggunakan perintah terminal:
- `/vault status` — menampilkan status terkunci/terbuka tanpa informasi rahasia.
- `/vault lock` — mengunci Vault secara manual.
- `/vault add <provider>` — meminta passphrase bila Vault masih terkunci,
  kemudian meminta API credential melalui input tersembunyi.
- `/vault remove <provider>` — meminta verifikasi passphrase sebelum menghapus.
- `/vault list` — menampilkan hanya nama provider yang memiliki credential.

Perintah dan perilaku ini masih merupakan rancangan. Belum ada perintah
Vault yang diimplementasikan pada parser atau CLI saat dokumen ini diperbarui.
