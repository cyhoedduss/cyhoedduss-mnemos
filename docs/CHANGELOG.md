# Changelog

## 2026-11-27 — Provider Status and Registration

- Gemini and Groq ditetapkan sebagai provider aktif yang diprioritaskan.
- Model Gemini dan Groq dibatasi pada model yang memiliki bukti pengujian.
- OpenRouter ditunda, tidak didaftarkan otomatis, dan tidak ditampilkan
  sebagai provider aktif.
- Kode adapter, tes offline, dan seluruh catatan audit OpenRouter
  dipertahankan.
- Mencatat bukti pengujian API langsung Gemini dan Groq serta smoke test
  live NEXUS Groq dengan batasan kualifikasi yang jelas.
- Memperbarui dokumentasi keamanan, spesifikasi provider, dan roadmap.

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

## 2026-11-24 — Configuration & Logging Security Audit

- Hardened configuration directory traversal using directory file descriptors and no-follow path opening.
- Added configuration file type, hard-link, permission, and size checks.
- Added strict JSON parsing, duplicate-key rejection, and configuration value validation.
- Added secure temporary-file creation, atomic replacement, and filesystem synchronization.
- Hardened audit directory and log-file access against symbolic links and hard links.
- Added validation of log rotation entries before permission changes and renames.
- Added best-effort restoration of original file permissions if rotation hardening fails midway.
- Added process-level locking for coordinated audit writes and rotation.
- Hardened forked-process lock reopening so a failed reopen cannot leave a stale inherited file descriptor.
- Added tests for configuration and logging security boundaries, failure handling, fork-lock recovery, and concurrent logging.
- Preserved before-and-after source snapshots and SHA-256 checksums in the audit archive.
- Verification: 164 tests passed; Python compilation and git diff checks passed.
- Limitations: advisory locks coordinate cooperating processes only; log rotation is not transactionally atomic against filesystem failures.
- Configuration and logging security audit implementation checks completed; broader Phase 3 security work remains in progress.

## 2026-11-24 — Provider Context Permission Foundation

- Added a centralized ProviderPermissionManager for Persona and Smart Memory.
- Added independent per-provider permissions with default-deny behavior.
- Integrated permission checks into CoreEngine before provider request dispatch.
- Restricted Smart Memory context to requests with both global enablement and provider-specific consent.
- Ensured provider unregistration clears associated permissions.
- Added tests for permission validation, isolation, revocation, Persona gating, Memory gating, and unregister cleanup.
- Permissions are currently process-local and reset to default-deny after application restart; secure persistence remains future work.
- Verification: 183 tests passed; Python compilation and git diff checks passed.
