# Provider Specification

## Status dan Prioritas Integrasi

Daftar final provider v1.0 tetap bergantung pada evaluasi dan pengujian.
Urutan kerja integrasi yang telah disetujui untuk Phase 4:

1. Google Gemini — provider aktif; model yang ditampilkan dibatasi
   pada model yang telah terbukti dapat digunakan.
2. Groq — provider aktif; model pilihan dibatasi pada model yang telah
   diuji.
3. OpenRouter — ditunda sebagai kandidat evaluasi. Tidak didaftarkan
   otomatis atau ditampilkan sebagai provider aktif. Kode adapter, tes,
   dan catatan audit tetap dipertahankan.
4. AI Horde — kandidat eksperimental komunitas; bukan bagian dari
   gelombang integrasi utama.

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

Prioritas aktif ditetapkan berdasarkan hasil evaluasi dan keputusan
proyek. Status implementasi, pengujian, dan kualifikasi setiap provider
harus dibedakan secara eksplisit.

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

## Phase 4 implementation evidence — 2026-11-27

### Provider status

- **Google Gemini:** adapter dan transport autentikasi tersedia. Model yang
  terbukti dapat digunakan melalui pengujian API langsung:
  `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, dan
  `gemini-3.5-flash-lite`. Jangan tampilkan model katalog yang belum
  diverifikasi.
- **Groq:** adapter dan transport autentikasi tersedia. Tiga model telah
  lulus pengujian API langsung: `openai/gpt-oss-20b`,
  `openai/gpt-oss-120b`, dan `qwen/qwen3.8-27b`. NEXUS juga lulus smoke
  test live menggunakan `openai/gpt-oss-20b`. Kuota Free Plan belum
  diverifikasi.
- **OpenRouter:** implementasi dan tes offline dipertahankan, tetapi
  integrasi ditunda untuk evaluasi lebih lanjut. Tidak didaftarkan otomatis,
  tidak ditampilkan sebagai provider aktif, dan tidak dilakukan pengujian
  operasional.
- **AI Horde:** tetap kandidat eksperimental, belum menjadi provider aktif.

### Credential and context controls

- Kredensial diteruskan sementara melalui jalur autentikasi CoreEngine dan
  Vault, bukan melalui ProviderRequest atau konfigurasi adapter.
- `system_instruction`, `persona_instruction`, dan `memory_context`
  tetap dipisahkan.
- Izin Persona dan Memory bersifat independen, spesifik per provider,
  dan default-deny.
- Kode OpenRouter dan catatan kebijakan routing historis tetap disimpan.
  Keberadaan kode tersebut tidak berarti provider aktif atau telah
  memperoleh kualifikasi live.

### Verification evidence

- Full suite terakhir sebelum perubahan registrasi provider:
  **402 passed, 2 skipped**.
- Dua tes dilewati karena dukungan hard link tidak tersedia pada platform.
- Setelah perubahan registrasi OpenRouter, pengujian terarah:
  **46 passed**.
- Hasil full suite terbaru setelah perubahan registrasi masih perlu dicatat.
- `git diff --check` harus dijalankan kembali sebelum checkpoint.

### Qualification boundaries

- Pengujian langsung Gemini tidak boleh disamakan dengan pengujian live
  melalui integrasi NEXUS.
- Pengujian langsung tiga model Groq tidak berarti ketiganya telah diuji
  melalui NEXUS; smoke test NEXUS yang tercatat menggunakan
  `openai/gpt-oss-20b`.
- Status kuota, harga aktual, rate limit, dan kelayakan Free Plan tidak
  boleh diasumsikan dari respons API yang berhasil.
- Pengujian offline tidak membuktikan seluruh perilaku jaringan produksi.
- Kontrol routing privasi OpenRouter tidak menjamin perilaku pemrosesan,
  retensi, atau logging pihak upstream.
- Python tidak menjamin zeroisasi kriptografis setiap salinan secret
  immutable di memori proses.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — Provider and Memory Scope 2026-11-28

SMART MEMORY tidak termasuk ruang lingkup v1.0 dan tidak boleh diaktifkan. Izin Memory provider tetap default-deny. Referensi Memory pada bagian spesifikasi di atas adalah catatan batas arsitektur/riwayat desain, bukan kewajiban integrasi provider untuk rilis ini.

Uji percakapan provider pada instalasi bersih dinyatakan lulus oleh pemilik proyek. Karena provider/model yang diuji pada sesi tersebut tidak dicatat secara rinci di bukti proyek, catatan ini tidak memperluas klaim kualifikasi Gemini/Groq atau seluruh model yang tersedia. OpenRouter tetap ditunda dan AI Horde tetap eksperimental.


## Z.ai Provider Integration — 2026-11-30

- Provider ID: `zai`
- API resmi: `https://api.z.ai/api/paas/v4/chat/completions`
- Autentikasi: Bearer API key melalui Credential Vault.
- Persona: diizinkan melalui permission per-provider.
- Smart Memory: tidak diaktifkan.
- Model terdaftar: `glm-4.5-flash`, `glm-4.7-flash`.
- `glm-4.5-flash`: lulus evaluasi awal yang tercatat; belum merupakan sertifikasi menyeluruh.
- `glm-4.7-flash`: menunggu retest karena respons API sebelumnya HTTP 429.
- Transport mengikuti pola keamanan HTTPS, validasi TLS, batas respons, larangan redirect, dan streaming SSE yang digunakan provider lain.
- Pendaftaran model tidak menyatakan ketersediaan, kuota, atau status gratis.

## Addendum — Status Integrasi Provider 2026-11-30

Bagian ini mencatat kondisi integrasi setelah evaluasi Roadmap 2. Status
ketersediaan model merupakan hasil pengujian pada waktu pemeriksaan dan
dapat berubah.

### Gemini dan Groq
- Tetap terintegrasi sebagai provider aktif.
- Katalog model dan hasil kualifikasi tetap dibatasi oleh bukti pengujian
  yang tersedia.

### Z.ai
- Provider ID: `zai`.
- Endpoint: `https://api.z.ai/api/paas/v4/chat/completions`.
- Kredensial API key dikelola melalui Credential Vault.
- Persona diizinkan melalui permission provider.
- `glm-4.5-flash` terkonfirmasi tersedia pada pemeriksaan refresh terakhir.
- `glm-4.7-flash` belum tersedia pada pemeriksaan refresh terakhir.
- Status tersebut bukan jaminan ketersediaan berikutnya.

### Cloudflare Workers AI
- Provider ID: `cloudflare`.
- Endpoint OpenAI-compatible:
  `/accounts/{account_id}/ai/v1/chat/completions`.
- Account ID dan API Token disimpan melalui struktur kredensial khusus
  Cloudflare di Credential Vault.
- Persona diizinkan melalui permission provider.
- Allowlist model:
  - `@cf/zai-org/glm-4.7-flash`
  - `@cf/google/gemma-4-26b-a4b-it`
- Kedua model lulus empat pengujian evaluasi awal dan pengujian integrasi
  offline yang tercatat.
- Refresh ketersediaan melakukan probe chat terautentikasi. Status
  `TERSEDIA` hanya diberikan jika probe memperoleh respons chat valid.
- Uji langsung menunjukkan latensi dapat berubah; tidak ada retry otomatis.
- Keberhasilan pengujian tidak menjamin kuota, harga, atau ketersediaan
  layanan di masa mendatang.

### AI Horde
- Dipertahankan sebagai provider eksperimental.
- Keberadaan adapter dan pengujian tidak menyatakan kualifikasi sebagai
  provider utama release.

### OpenRouter
- Ditunda ke proyek berikutnya karena belum ada model terpilih untuk
  release ini.
- Kode, konfigurasi, dan pengujian yang ada dipertahankan.
- Tidak ada pekerjaan integrasi atau evaluasi tambahan untuk release ini.

### Batas ruang lingkup
- Smart Memory tidak diaktifkan dan bukan bagian dari runtime release ini.
- Persona tidak memberikan izin untuk mengirim Smart Memory atau data
  internal sensitif.
- Status provider dan model harus dibedakan dari kualifikasi live.
- Tidak ada klaim bahwa seluruh provider/model telah menjalani penetration
  test independen atau sertifikasi keamanan.
