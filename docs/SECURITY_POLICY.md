# Security Policy

Keamanan adalah fondasi sejak awal.

## Aturan
- Jangan menyimpan API key di source code, Git, log, atau database riwayat.
- Input kredensial tidak boleh menampilkan rahasia.
- Batasi izin akses file.
- Gunakan HTTPS dan verifikasi sertifikat TLS.
- Terapkan validasi input dan timeout.
- Jangan mengeksekusi input atau konfigurasi sebagai kode.
- Samarkan rahasia pada pesan error dan log.
- Pisahkan kredensial dan konfigurasi tiap provider.

## History
Riwayat disimpan lokal, terpisah per provider, dan dipertahankan tanpa batas waktu sampai pengguna menghapusnya.

## Audit
Catat perubahan dan hasil pengujian tanpa merekam API key atau rahasia. Status keamanan hanya boleh ditampilkan jika sudah diperiksa.

## Addendum: Keamanan Persona

- Instruksi Persona tidak boleh menimpa batas keamanan sistem.
- Konten Persona diperlakukan sebagai data konfigurasi, bukan kode.
- Persona tidak boleh mengakses atau mengungkap kredensial provider.
- Penyimpanan Persona mengikuti prinsip izin file minimum.
- Validasi input dan batas ukuran diterapkan pada data Persona.
- Penggunaan Persona dan adapter harus diuji terhadap prompt injection,
  kebocoran rahasia, dan perubahan instruksi yang tidak diinginkan.

## Smart Memory Security

- Memori diperlakukan sebagai data tidak tepercaya, bukan instruksi sistem.
- Memori tidak boleh menyimpan kredensial atau rahasia autentikasi.
- Akses memori mengikuti izin minimum.
- Pengguna dapat melihat, mengubah, dan menghapus memori.
- Penggunaan memori harus diuji terhadap kebocoran data dan prompt injection.

## Credential Vault Security Requirements

- API credentials must be stored separately from ordinary application configuration.
- Credentials must never be stored in plaintext on disk.
- The credential vault must use authenticated encryption.
- Encryption keys must be derived from a user-supplied passphrase using a password-based key derivation function.
- The vault must reject invalid passphrases, malformed data, duplicate JSON keys, and unsupported vault versions.
- Credential files and lock files must use restrictive permissions (0600).
- The dedicated vault directory must use restrictive permissions (0700).
- Vault writes must use temporary files and atomic replacement.
- Vault operations must use an exclusive process-level file lock.
- Lock-file opening must reject symbolic links.
- Credential updates must not silently overwrite changes made by another cooperating process.
- Credential errors and security logs must never expose plaintext credentials or passphrases.
- The application must not claim that a vault operation succeeded when storage durability is uncertain.
- Credential values returned to application components must only be used when required for provider authentication.
- Credential storage must remain separate from HISTORY, Persona, and Smart Memory.

## Request Validation Security

- All provider requests must be validated before provider routing or network activity.
- Request fields must use the expected data types.
- Message content must not be empty or contain null characters.
- Model identifiers must not be empty or contain null characters.
- Optional conversation IDs and system instructions must be validated when provided.
- Text fields must reject invalid UTF-8 encodings.
- Request fields must enforce application-level length limits.
- Memory context must be a tuple containing only valid text items.
- Memory context must enforce item-count, per-item, and aggregate length limits.
- CoreEngine must revalidate requests before resolving a provider.
- Provider adapters must retain their own defensive validation.
- Validation errors must not expose credentials, passphrases, or other secrets.
- Provider-specific request and context limits must be handled separately during provider integration.

## Configuration Security Requirements

- Application configuration must remain separate from provider credentials.
- Configuration files must be stored only in approved application directories.
- Directory traversal must reject symbolic-link components.
- Configuration files must be regular files with a single hard link.
- Configuration files must use restrictive permissions (0600).
- Configuration loading must enforce a maximum file size.
- JSON parsing must reject duplicate keys and non-standard constants.
- Configuration values must be validated against an explicit allowlist and expected types.
- Configuration writes must use exclusive temporary-file creation and atomic replacement.
- Temporary configuration files must use restrictive permissions.
- Configuration file data and its containing directory must be synchronized where supported.
- In-memory settings must remain consistent with the committed file state when directory synchronization fails.
- Configuration errors must not expose credentials or other secrets.

## Audit Logging Security Requirements

- Audit events must use an explicit allowlist.
- Event fields must be type-checked and constrained to expected formats.
- Audit records must not contain API credentials, passphrases, prompts, or arbitrary message content.
- Audit directories must be restricted to approved locations and protected against symbolic-link traversal.
- Audit files and lock files must be regular files with a single hard link.
- Audit files and lock files must use restrictive permissions (0600).
- Audit logging must use process-level file locking when writing and rotating logs.
- Rotation entries must be validated before they are modified or renamed.
- If permission hardening fails midway, restoration of previously changed permissions is attempted on a best-effort basis; restoration itself may also fail.
- Log size and backup count must be bounded.
- Logging failures must be surfaced rather than silently reported as successful audit writes.
- File locking is advisory and coordinates only cooperating processes; it does not protect against a malicious process running under the same user identity.
- Multi-file log rotation is not transactionally atomic; filesystem errors during rotation may leave backup files partially moved.


## Provider Context Permissions

- Persona dan Smart Memory memerlukan persetujuan terpisah untuk setiap provider.
- Semua izin menggunakan prinsip default-deny, termasuk untuk provider baru.
- CoreEngine wajib memeriksa izin sebelum memasukkan Persona atau Smart Memory ke request provider.
- Smart Memory hanya boleh dikirim jika fitur global aktif dan izin provider terkait aktif.
- Konteks Smart Memory yang diberikan melalui request tidak boleh melewati pemeriksaan izin.
- Pencabutan izin berlaku untuk request berikutnya.
- Seluruh izin provider dihapus ketika provider berhasil di-unregister.
- Kegagalan atau ketiadaan izin tidak boleh menghalangi pengiriman request biasa.
- Implementasi izin saat ini bersifat in-memory; restart aplikasi mengembalikan seluruh izin ke default-deny. Persistensi izin memerlukan implementasi penyimpanan aman tersendiri.


## Provider Context Separation and Trust Boundaries

- `system_instruction`, `persona_instruction`, and `memory_context` must remain separate fields in the internal provider request model through CoreEngine and up to the provider adapter.
- `system_instruction` represents user-provided instructions; it is not an application-owned security instruction.
- CoreEngine is responsible for request validation and enforcing provider-specific Persona and Smart Memory permissions before dispatch.
- Provider adapters are responsible for mapping each context independently according to the target provider API's supported roles and semantics.
- Adapters must preserve context origin and trust distinctions wherever the provider API supports them.
- If a provider API cannot safely represent a context separately, the adapter must omit or reject that context rather than silently flattening it into another instruction field.
- Request validation must be repeated at the adapter boundary to defend against mutation after request construction.
- Persona and Smart Memory remain untrusted contextual data and must never be treated as application security policy.
- Provider-specific integration tests must verify role mapping, permission enforcement, context isolation, and resistance to unintended context disclosure.

## Verified TLS Transport Foundation

- The shared TLS foundation is provided by `providers.transport.create_secure_ssl_context`.
- Real HTTPS provider transports implemented in Phase 4 must use the verified TLS foundation or an equivalently strict provider-specific implementation.
- Certificate-chain verification and hostname verification are mandatory.
- TLS 1.2 is the minimum permitted protocol version; newer supported secure versions may be negotiated.
- Insecure certificate-verification modes, disabled hostname checks, and automatic insecure fallbacks are prohibited.
- TLS initialization or verification failures must fail closed; provider requests must not silently continue over an insecure connection.
- Provider transports must apply explicit connection and read timeouts and must not expose credentials in transport errors or logs.
- The TLS foundation alone does not constitute a completed provider network transport. Actual HTTPS behavior must be verified during Phase 4 integration testing.


## Credential Vault Session Lifecycle — Design

Target perilaku Lazy Vault Unlock:

- Startup NEXUS tidak meminta passphrase dan tidak membuka Credential Vault.
- Fitur yang tidak memerlukan kredensial tetap dapat digunakan ketika Vault terkunci.
- Ketika operasi pertama membutuhkan API credential, NEXUS meminta passphrase
  melalui input terminal tanpa menampilkan karakter yang diketik.
- Setelah autentikasi berhasil, Vault tetap terbuka selama sesi aplikasi agar
  pengguna tidak diminta passphrase berulang kali untuk setiap request.
- Perintah penguncian manual dan proses keluar harus menutup sesi Vault.
- Jalur keluar normal wajib memanggil penutupan Vault melalui mekanisme
  `finally`; kegagalan penutupan harus dicatat tanpa membocorkan rahasia.
- Penambahan, penggantian, dan penghapusan kredensial memerlukan verifikasi
  passphrase ulang sebelum perubahan dilakukan.
- Perubahan passphrase memerlukan passphrase lama dan passphrase baru yang
  dikonfirmasi melalui input tersembunyi.
- Passphrase dan API credential tidak boleh ditulis ke konfigurasi biasa,
  HISTORY, Persona, Smart Memory, audit log, atau pesan error.
- Jika autentikasi gagal, Vault tetap terkunci dan request provider yang
  memerlukan kredensial tidak boleh dikirim.
- Tidak ada pemulihan passphrase atau backdoor. Jika passphrase hilang,
  kredensial terenkripsi tidak dapat dipulihkan; pengguna harus membuat Vault
  baru dan memasukkan ulang kredensial setelah memahami konsekuensinya.

Batasan implementasi:
- Penutupan Vault harus menghapus referensi kredensial, objek Fernet, dan
  material passphrase dari objek aktif sejauh yang dapat dilakukan runtime.
- Python tidak menjamin zeroization sempurna untuk semua salinan objek immutable
  di memori. Dokumentasi dan antarmuka tidak boleh mengklaim penghapusan memori
  yang terjamin secara kriptografis.
- Credential Vault hanya boleh dibuka saat diperlukan; adapter hanya menerima
  credential selama kebutuhan autentikasi dan tidak boleh menyimpannya sebagai
  cache jangka panjang.
- Perilaku penguncian otomatis karena idle belum ditetapkan. Implementasi awal
  menggunakan penguncian manual dan penutupan saat aplikasi keluar; kebijakan
  idle dapat ditambahkan setelah evaluasi penggunaan dan risiko.


## Phase 4 Transport Verification Boundaries — 2026-11-26

Gemini and Groq have implemented transports with offline test coverage. Groq also has recorded direct API tests and a NEXUS live smoke test. OpenRouter implementation and offline tests are retained but deferred; it is not automatically registered and is not operationally tested.

Timeout, disconnect, malformed JSON, and response-handling tests use offline
test transports. These tests provide deterministic regression coverage but
must not be described as live network qualification.

Live evidence is provider-specific: Gemini has direct API model verification; Groq has direct API tests and a NEXUS live smoke test. These results do not establish production readiness or Free Plan quota. OpenRouter has no operational test in this project.

Python runtime cleanup clears active references where implemented, but
cannot guarantee cryptographic zeroization of all immutable secret copies
in process memory.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — Security Status and Deferred Risks 2026-11-28

### SMART MEMORY scope
SMART MEMORY bukan fitur NEXUS v1.0 dan tidak boleh dikembangkan atau diaktifkan pada versi ini. Izin Memory provider harus tetap default-deny. Ketentuan keamanan lama mengenai pemisahan konteks dan validasi dipertahankan sebagai fondasi keamanan, bukan otorisasi untuk mengaktifkan fitur Memory.

### Security findings
- **SEC-001:** verifikasi ulang passphrase sebelum perubahan credential Vault telah diterapkan dan diuji.
- **SEC-002:** validasi CR/LF pada credential stream Gemini/Groq telah diterapkan dan diuji.
- **SEC-003:** kebijakan penyelesaian stream Gemini telah diterapkan dan diuji; respons tidak lengkap/finish reason non-normal ditolak dan tidak disimpan sebagai pertukaran lengkap.
- **SEC-004:** HISTORY SQLite tidak dienkripsi saat tersimpan. Direktori 0700 dan database 0600 membatasi akses filesystem, tetapi tidak setara dengan enkripsi at-rest.
- **SEC-005:** potensi TOCTOU antara validasi file descriptor dan `sqlite3.connect(path)` masih ditunda. Statusnya terbuka, bukan selesai.

### Release boundary
Backup/restore tidak termasuk v1.0. Jangan mengklaim seluruh keamanan telah tersertifikasi atau seluruh risiko telah ditutup hanya berdasarkan hasil pytest dan clean-install. Detail verifikasi tercatat dalam `NEXUS_V1_RELEASE_STATUS.md`.
