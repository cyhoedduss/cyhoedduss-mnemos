# Provider Specification

## Status dan Prioritas Integrasi

Daftar final provider v1.0 tetap bergantung pada evaluasi dan pengujian.
Urutan kerja integrasi yang telah disetujui untuk Phase 4:

1. Google Gemini — prioritas utama.
2. Groq — prioritas utama.
3. OpenRouter — prioritas utama.
4. AI Horde — kandidat eksperimental komunitas; bukan bagian dari
   gelombang integrasi utama dan hanya dilanjutkan setelah evaluasi
   keamanan, privasi, ketersediaan, antrean, serta ketentuan penggunaan.

Urutan ini adalah prioritas pengerjaan, bukan pernyataan bahwa provider
telah lolos evaluasi atau bahwa semua modelnya gratis. Model, batas kuota,
harga, dan ketersediaan harus diverifikasi dari dokumentasi resmi ketika
integrasi dan benchmark dilakukan.

Provider lain tidak otomatis masuk ruang lingkup implementasi hanya
karena disebut sebagai kandidat atau referensi.

## Kriteria
- Memiliki API resmi dan dokumentasi.
- Ketentuan penggunaan mengizinkan integrasi.
- Autentikasi dan komunikasi aman.
- Kompatibel dengan adapter Python.
- Batas kuota dan biaya dapat diketahui.
- Stabilitas dan performa layak.

## Proses pengujian
1. Pelajari dokumentasi resmi.
2. Uji autentikasi dan koneksi.
3. Uji respons, timeout, error, dan rate limit.
4. Periksa keamanan dan pemisahan data.
5. Catat hasil dan putuskan kelayakan.

Tidak ada provider atau urutan integrasi yang ditetapkan sebelum pengujian.

## Addendum: Persona Adapter dan Kompatibilitas

Setiap integrasi provider harus mendokumentasikan:
- Dukungan terhadap instruksi sistem/developer atau mekanisme setara.
- Format pesan dan batasan instruksi.
- Kemampuan model yang relevan.
- Perilaku fallback jika instruksi Persona tidak didukung.
- Hasil uji konsistensi, kompatibilitas, dan penanganan kesalahan.

Provider yang berbeda dapat menghasilkan perilaku Persona berbeda.
Kesetaraan hasil tidak boleh diasumsikan.

## Smart Memory Compatibility

Setiap provider harus diuji terkait format pesan, batas konteks,
dan mekanisme penyampaian instruksi. Konteks memori hanya dikirim
sesuai kemampuan provider dan izin pengguna.


## Provider Context Permissions

Provider integration must respect the centralized CoreEngine permission gate:
- Persona and Smart Memory permissions are independent and provider-specific.
- New providers receive no permissions by default.
- Provider capability does not imply user consent.
- Revoked permissions must not affect already completed requests but must apply to subsequent requests.
- Unregistering a provider removes its stored permissions.
- The current permission manager is process-local; all permissions reset to default-deny after application restart.

## Phase 4 implementation evidence — 2026-11-26

### Implemented provider adapters

- **Google Gemini:** adapter and authenticated HTTPS transport implemented.
- **Groq:** Chat Completions adapter and authenticated HTTPS transport implemented.
- **OpenRouter:** Chat Completions adapter and authenticated HTTPS transport implemented.
- All three adapters use the CoreEngine and Vault credential path.
- Credentials are passed transiently to authenticated transports and are not
  included in ProviderRequest payloads or retained as adapter configuration.
- `system_instruction`, `persona_instruction`, and `memory_context` remain
  separately classified through provider request mapping.
- Persona and Memory permissions are independent, provider-specific, and
  default-deny.
- OpenRouter enforces the approved request-level routing constraints:
  `data_collection=deny` and `zdr=true`.

### Offline verification evidence

- Latest full test suite: **375 passed, 2 skipped**.
- The two skipped tests are in `tests/test_credential_vault.py` (lines 519
  and 531): hard links are unavailable on the current platform.
- Focused transport-hardening tests: **36 passed**.
- Three-provider NEXUS Testing Shell smoke test: **PASS**.
- `git diff --check`: **PASS** at the latest recorded repository check.
- Audit snapshots and SHA-256 manifests are retained under the `audit/`
  directory, including the transport-hardening evidence.

### Qualification and security limitations

- No live provider API request or real API credential test has been performed.
- Offline tests do not establish live availability, model eligibility, quota,
  pricing, latency, provider-side behavior, or production readiness.
- The TLS test verifies SSL context properties, including TLS 1.2 minimum,
  certificate verification, and hostname verification. It does not prove a
  successful real-world TLS handshake with any provider endpoint.
- Timeout, disconnect, and malformed-response tests use offline test
  transports; they do not replace real network integration tests.
- Gemini, Groq, and OpenRouter are implemented and offline-tested, but none
  is live-qualified.
- OpenRouter privacy parameters are request-level routing constraints. They
  are not a guarantee that OpenRouter performs no processing, retention,
  or logging.
- Python cannot guarantee cryptographic zeroization of every immutable
  credential or passphrase copy in process memory.
- AI Horde remains an experimental candidate pending separate evaluation.
