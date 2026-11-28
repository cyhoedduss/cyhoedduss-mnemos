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

## Addendum: Persyaratan Persona

- FR-PER-01: Sistem menyediakan format Persona internal yang seragam.
- FR-PER-02: Pengguna dapat membuat, mengubah, memilih, dan menghapus Persona.
- FR-PER-03: Persona dapat digunakan melalui BRIDGE.
- FR-PER-04: Sistem menyesuaikan instruksi dengan kemampuan API provider.
- FR-PER-05: Sistem menyediakan fallback ketika mekanisme Persona tidak didukung.
- NFR-PER-01: Perbedaan perilaku antar-model harus diuji dan didokumentasikan.
- NFR-PER-02: Persona tidak boleh melewati kebijakan keamanan CYHOEDDUSS.

## Persyaratan Smart Memory

- FR-MEM-01: Menyimpan informasi kontekstual terpilih.
- FR-MEM-02: Mengambil memori yang relevan.
- FR-MEM-03: Pengguna dapat melihat, mengubah, dan menghapus memori.
- FR-MEM-04: Penggunaan memori dapat dikendalikan pengguna.
- FR-MEM-05: Memori dapat digunakan lintas sesi dan provider sesuai izin.
- NFR-MEM-01: Memori tidak boleh otomatis menimpa instruksi keamanan.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — v1.0 Scope Clarification 2026-11-28

Persyaratan Smart Memory FR-MEM/NFR-MEM di atas merupakan catatan historis dan tidak menjadi persyaratan implementasi atau release gate NEXUS v1.0. SMART MEMORY tidak dikembangkan atau diaktifkan; izin Memory provider tetap default-deny.

Backup/restore tidak termasuk persyaratan v1.0. Penyimpanan HISTORY menggunakan SQLite lokal. HISTORY tidak dienkripsi saat at-rest; keterbatasan ini dicatat sebagai SEC-004.
