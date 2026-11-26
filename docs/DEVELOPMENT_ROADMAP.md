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
Implementasi CLI sesuai referensi visual.

## Phase 7 — Testing & Security Hardening
Pengujian integrasi, keamanan, stabilitas, dan instalasi.

## Phase 8 — Release
Dokumentasi penggunaan, pemeriksaan dependensi, clean-install test, dan rilis v1.0.

Ekspansi fitur dilakukan setelah v1.0 selesai.

## Addendum Roadmap Persona — 2026-11-23

Persona menjadi target pengembangan dalam Phase 0-8:

- Phase 0: spesifikasi Persona, ruang lingkup, dan arsitektur adapter.
- Phase 1: tidak memerlukan pekerjaan Persona khusus.
- Phase 2: struktur Persona internal dan Provider Compatibility Layer.
- Phase 3: perlindungan konfigurasi, instruksi, dan data Persona.
- Phase 4: implementasi adapter berdasarkan provider yang lolos evaluasi.
- Phase 5: integrasi Persona dengan AI Engine, BRIDGE, dan HISTORY.
- Phase 6: pengelolaan Persona melalui NEXUS.
- Phase 7: pengujian kompatibilitas, keamanan, dan konsistensi.
- Phase 8: dokumentasi dan rilis Persona bersama v1.0 jika seluruh
  kriteria pengujian terpenuhi.

Ketentuan: satu format Persona internal, banyak adapter provider.
Pemilihan provider tetap berdasarkan pengujian aktual.

## Smart Memory — Phase 0-8

- Phase 0: spesifikasi dan batasan Smart Memory.
- Phase 1: kebutuhan teknis.
- Phase 2: Memory Manager dan struktur penyimpanan.
- Phase 3: keamanan dan privasi memori.
- Phase 4: kompatibilitas konteks antar-provider.
- Phase 5: penyimpanan, retrieval, pembaruan, dan integrasi.
- Phase 6: pengelolaan melalui NEXUS.
- Phase 7: pengujian relevansi, akurasi, dan keamanan.
- Phase 8: rilis bersama v1.0 jika seluruh pengujian lulus.


## Addendum — Final Phase 3 Security Foundation

Phase 3 establishes the following security foundations before real provider transport integration:

- A verified TLS context factory is available in `providers.transport`.
- The TLS foundation requires certificate verification, hostname verification, and TLS 1.2 or newer.
- Real provider HTTPS transports in Phase 4 must use this foundation or an equivalently strict implementation, with no insecure fallback.
- The internal request model preserves `system_instruction`, `persona_instruction`, and `memory_context` as separate fields.
- CoreEngine validates requests and enforces provider-specific Persona and Smart Memory permissions.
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
