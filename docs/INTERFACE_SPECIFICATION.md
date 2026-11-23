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
