# Audit — Curses Conversation UI

Tanggal: 2026-11-28
Tahap: Persiapan sebelum implementasi

## Ruang lingkup
- Curses hanya digunakan pada mode percakapan.
- Menu utama tetap menggunakan UI lama.
- Vault dan pengaturan provider tetap menggunakan UI lama.
- Streaming engine.send_stream() harus dipertahankan.
- Input rahasia Vault tetap melalui secret_fn.
- Pengujian non-interaktif tidak boleh mengaktifkan curses.

## Backup
- app.py.before
- test_app.py.before
- SHA256SUMS.before

## Ketentuan
- Jangan mengubah CYHOEDDUSS v1.0.
- Pertahankan seluruh backup historis.
- Jangan mengubah urutan roadmap.
- Perubahan harus diuji dan dicatat.
- Tidak melakukan Git commit tanpa persetujuan.

Status: Backup awal dibuat sebelum implementasi.
