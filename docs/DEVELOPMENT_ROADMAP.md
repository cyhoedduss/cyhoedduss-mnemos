# Development Roadmap

## Phase 0 — Project Foundation
Misi, ruang lingkup, kebutuhan, arsitektur, keamanan, spesifikasi, dan dokumentasi.

## Phase 1 — Development Environment
Persiapan dan verifikasi Termux, Python, Git, virtual environment, dan dependensi.

## Phase 2 — Core Architecture
Core aplikasi, konfigurasi, pemrosesan perintah, routing, dan error handling.

## Phase 3 — Security Foundation
Perlindungan kredensial, validasi, isolasi provider, izin file, TLS, dan audit.

## Phase 4 — Provider Integration
Evaluasi provider gratis terlebih dahulu, integrasi API resmi, pengujian, dan optimasi.

## Phase 5 — Unified AI Engine & History
Routing terpadu, pemilihan model, sesi, dan riwayat lokal per provider.

## Phase 6 — NEXUS Interface
Implementasi CLI sesuai referensi visual, termasuk fondasi pengelolaan Persona dan akses fitur. Fitur hanya boleh ditampilkan sebagai aktif setelah implementasinya tersedia dan lolos pemeriksaan.

## Phase 7 — System Testing & Security Hardening
Pengujian menyeluruh terhadap integrasi, keamanan, privasi, stabilitas, kompatibilitas provider, pemulihan data, instalasi, Persona, dan HISTORY. Seluruh temuan kritis wajib diselesaikan sebelum release.

## Phase 8 — Release CYHOEDDUSS NEXUS v1.0
Dokumentasi penggunaan, pemeriksaan dependensi, clean-install test, validasi akhir, persiapan distribusi, dan rilis v1.0. Release hanya dilakukan setelah Phase 7 lulus dan seluruh kriteria penerimaan v1.0 terpenuhi.

Ekspansi fitur non-kritis dilakukan setelah v1.0 selesai.

## Addendum Roadmap Persona — 2026-11-23

Persona menjadi target pengembangan dalam Phase 0-8:

- Phase 0: spesifikasi Persona, ruang lingkup, dan arsitektur adapter.
- Phase 1: tidak memerlukan pekerjaan Persona khusus.
- Phase 2: struktur Persona internal dan Provider Compatibility Layer.
- Phase 3: perlindungan konfigurasi, instruksi, dan data Persona.
- Phase 4: implementasi adapter berdasarkan provider yang lolos evaluasi.
- Phase 5: integrasi Persona dengan AI Engine, BRIDGE, dan HISTORY.
- Phase 6: pengelolaan Persona melalui NEXUS.
- Phase 7: pengujian kompatibilitas, keamanan, dan konsistensi Persona.
- Phase 8: dokumentasi dan rilis Persona bersama v1.0 jika seluruh
  kriteria pengujian terpenuhi.

Ketentuan: satu format Persona internal, banyak adapter provider.
Pemilihan provider tetap berdasarkan pengujian aktual.

## Addendum — Final Phase 3 Security Foundation

Phase 3 establishes the following security foundations before real provider transport integration:

- A verified TLS context factory is available in `providers.transport`.
- The TLS foundation requires certificate verification, hostname verification, and TLS 1.2 or newer.
- Real provider HTTPS transports in Phase 4 must use this foundation or an equivalently strict implementation, with no insecure fallback.
- The internal request model preserves `system_instruction`, `persona_instruction`, and `memory_context` as separate fields.
- CoreEngine validates requests and enforces provider-specific Persona permissions. Legacy Memory permission checks remain default-deny and do not activate a Memory feature.
- Provider adapters map each context independently according to the provider API. If safe separation is unsupported, the adapter must omit or reject the context rather than silently flattening it.
- Persona, Memory, and provider adapters receive defensive validation, including type, text, encoding, NUL-character, and size checks, with adapter-boundary revalidation.

The TLS context factory is a security foundation, not a completed network transport. Actual HTTPS transport implementation and provider-specific context mapping remain Phase 4 work. Integration and adversarial security verification remain part of Phases 4 and 7.


## Addendum — Phase 4 Readiness and Credential Vault Session Design

Urutan perencanaan Phase 4 yang telah disetujui dan dilaksanakan:
1. Sinkronisasi dokumentasi terhadap keputusan arsitektur yang telah disetujui.
2. Finalisasi desain siklus hidup Credential Vault dan Lazy Vault Unlock.
3. Integrasi pengelolaan kredensial dengan aplikasi dan pengujian keamanan.
4. Implementasi transport HTTPS terverifikasi dan adapter Gemini, Groq,
   serta OpenRouter.
5. Evaluasi AI Horde secara terpisah sebagai kandidat eksperimental.

Status implementasi dan bukti pengujian terkini dicatat pada bagian
"Phase 4 Implementation Status" di bawah. Gemini dan Groq menjadi provider
aktif yang diprioritaskan. OpenRouter tetap dipertahankan sebagai kandidat
tertunda untuk evaluasi lebih lanjut; tidak didaftarkan otomatis dan tidak
menjadi bagian dari pengujian operasional saat ini.


## Phase 4 Implementation Status — 2026-11-27

Gemini and Groq are the active provider priorities. Their adapters and
authenticated transports have offline test coverage. Groq has passed direct
API tests for three models and a NEXUS live smoke test using
`openai/gpt-oss-20b`. This does not establish live NEXUS qualification for
every Groq model or verify Free Plan quota status.

Gemini models directly verified by API are `gemini-3.1-flash-lite`,
`gemini-3-flash-preview`, and `gemini-3.5-flash-lite`. This is direct API
evidence, not a claim that a NEXUS live integration test has passed.

The latest recorded full suite before the deferred-provider registration
change reported 402 passed and 2 skipped. The two skips concern unavailable
hard-link support on the current platform. The latest focused regression
after the registration change passed 46 tests. A new full-suite run remains
to be recorded.

OpenRouter adapter code, tests, and audit records are preserved, but the
provider is deferred: it is not automatically registered or offered as an
active provider. No operational OpenRouter testing is authorized at this
stage. AI Horde remains an experimental candidate for separate evaluation.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — Release Verification Status 2026-11-28

Keputusan ruang lingkup terbaru: SMART MEMORY tidak termasuk v1.0, tidak boleh dikembangkan atau diaktifkan, dan izin Memory provider tetap default-deny. Backup/restore juga bukan fitur v1.0 dan tidak menjadi release gate.

Urutan penyelesaian:
1. Perbaikan bug nyata pada UI dan opsi NEXUS, termasuk menu Help dan Vault.
2. Uji instalasi bersih dan uji percakapan provider.
3. Pembaruan dokumentasi setelah kedua tahap tersebut.
4. Pemeriksaan akhir, commit yang dapat diaudit, kemudian pembersihan direktori secara selektif.

Checkpoint clean-test dinyatakan lulus oleh pemilik proyek pada 2026-11-28: 470 passed, 3 skipped, dan uji percakapan provider berhasil menurut konfirmasi pengguna. Tiga tes hard-link dilewati karena keterbatasan platform.

Pekerjaan berikutnya adalah verifikasi regresi dari repository utama, review diff, commit, dan pembersihan yang mempertahankan arsip audit. SEC-005 tetap ditunda. Kelulusan clean-install tidak berarti seluruh release gate atau risiko keamanan telah ditutup.

Rincian bukti, batas kualifikasi, dan risiko terdapat pada `NEXUS_V1_RELEASE_STATUS.md`.


## Addendum — Roadmap 2 Completion Status — 2026-11-29

Roadmap 2 — NEXUS v1.0 Evaluation & Improvement telah menyelesaikan
pemeriksaan teknis utama berdasarkan cakupan dan bukti pengujian
yang tersedia.

Pekerjaan meliputi evaluasi source dan arsitektur, penghapusan
integrasi Smart Memory aktif, enkripsi HISTORY, penguatan identitas
database SEC-005, pemeriksaan provider, serta pengujian regresi
secara berkelompok.

Rekap pengujian terkelompok: 458 passed, 3 skipped, 0 failed.
Pengujian ulang database: 11 passed, 1 skipped. Pengujian ulang
HISTORY encryption: 6 passed. Pengujian ulang tidak dihitung
kembali dalam total kelompok.

Tiga tes hard-link dilewati karena keterbatasan platform Termux.
`tests/test_memory.py` tidak dijalankan karena merupakan tes
modul historis yang tidak aktif di NEXT.

SEC-004 dan SEC-005 dinilai berdasarkan implementasi dan pengujian
yang telah dilakukan. Batasan SEC-005 terhadap proses berbahaya
dengan UID yang sama tetap berlaku dan harus dijelaskan secara
transparan.

Laporan: `docs/ROADMAP_2_COMPLETION_REPORT.md`.

Roadmap berikutnya tidak berubah dan tidak dimulai otomatis oleh
addendum ini. Tidak ada commit atau rilis yang dilakukan.
