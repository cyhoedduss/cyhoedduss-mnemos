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
