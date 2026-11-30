# Audit Integrasi Provider Z.ai

Tanggal: 2026-11-30

## Cakupan
- Provider ID: `zai`
- Endpoint resmi: `https://api.z.ai/api/paas/v4/chat/completions`
- Model terdaftar: `glm-4.5-flash`, `glm-4.7-flash`
- API key: Credential Vault; tidak disimpan dalam source code.
- Persona: diizinkan.
- Smart Memory: tidak diaktifkan.

## Status evaluasi model
- `glm-4.5-flash`: lulus evaluasi awal; bukan sertifikasi menyeluruh.
- `glm-4.7-flash`: menunggu retest setelah HTTP 429 dari layanan API.

## Batas audit
Pendaftaran adapter dan tes offline tidak membuktikan koneksi API langsung berhasil.
Ketersediaan, kuota, harga, dan kebijakan retensi data harus diperiksa terpisah.
Tidak ada API key atau rahasia yang dicatat dalam dokumen ini.

## Pengujian yang harus dijalankan
- Compile source.
- Tes `tests/test_zai.py` dan `tests/test_app.py`.
- `git diff --check`.
- Full test suite setelah tes terarah lulus.
- Uji API langsung hanya setelah tes offline lulus.
