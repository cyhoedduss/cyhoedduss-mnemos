# Changelog

## Unreleased
- Identitas dan misi CYHOEDDUSS ditetapkan.
- Termux, Python, Git, OpenSSL, HTTPX, dan Pytest disiapkan.
- Struktur direktori awal dibuat.
- Fungsi inti BRIDGE, SECURITY, dan HISTORY disepakati.
- Riwayat lokal per provider disimpan sampai dihapus pengguna.
- Provider gratis menjadi prioritas; daftar final menunggu pengujian.
- Antarmuka NEXUS mengikuti referensi pengguna.
- Penambahan fitur ditunda sampai v1.0 selesai.

## 2026-11-23 — Revisi Arsitektur Persona

- Menambahkan target Persona ke ruang lingkup v1.0.
- Menambahkan rancangan Provider Compatibility Layer.
- Menetapkan satu format Persona internal dengan adapter per provider.
- Memasukkan pekerjaan Persona ke Phase 0-8.
- Smart Memory tetap dikecualikan.

## 2026-11-23 — Smart Memory Scope Revision

- Memperbarui keputusan sebelumnya yang mengecualikan Smart Memory.
- Menetapkan Smart Memory sebagai target Phase 0-8 dan v1.0.
- Memisahkan Memory Manager dari History Manager.
- Memastikan pengguna mengendalikan data memorinya.

## 2026-11-23 — Credential Vault Security Implementation

- Added a dedicated Credential Vault separate from application configuration.
- Added authenticated encryption using Fernet.
- Added Scrypt-based passphrase key derivation.
- Added validation for vault data, provider identifiers, and credential sizes.
- Added restrictive vault and lock-file permissions.
- Added atomic vault replacement and filesystem synchronization.
- Added exclusive process-level locking to protect concurrent operations.
- Added protection against symbolic-link lock files.
- Added handling for uncertain storage commits.
- Added Credential Vault security and concurrency tests.
- Added tests for lock acquisition and release failure handling.
- Added validation tests for passphrase encoding and plaintext size limits.
- Verification: 105 tests passed; Python compilation and git diff checks passed.
- Credential Vault implementation checks completed; broader Phase 3 security audit remains in progress.

## 2026-11-23 — Request Validation

- Added centralized ProviderRequest validation.
- Added application-level limits for message, model, system instruction, and conversation ID fields.
- Added memory context type, item-count, per-item, and aggregate length validation.
- Added rejection of null characters and invalid UTF-8 text.
- Added request revalidation in CoreEngine before provider routing.
- Added dedicated request validation tests, including validation-before-routing coverage.
- Verification: 129 tests passed; Python compilation and git diff checks passed.
