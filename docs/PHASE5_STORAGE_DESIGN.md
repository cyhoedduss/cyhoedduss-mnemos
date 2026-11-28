# CYHOEDDUSS NEXUS — Phase 5 Storage Design

Date: 2026-11-27
Status: Approved design foundation; implementation pending.

## 1. Approved storage decision

SQLite is approved as the local persistence foundation for Phase 5.

Database location:
`~/.local/share/cyhoedduss/nexus.db`

Security requirements:
- Create the application data directory with owner-only permissions (0700).
- Create the database with owner-only permissions (0600).
- Enable SQLite foreign-key enforcement.
- Use parameterized SQL statements.
- Use transactions for multi-step writes.
- Never store provider credentials, Vault passphrases, or API keys here.
- Do not expose database contents through logs.
- Fail safely when database initialization or integrity checks fail.
- Preserve existing project files and audit records.

## 2. Planned data domains

### Personas
Persona records will support:
- id
- name
- description
- identity
- personality
- communication_style
- behavior
- values
- expertise
- instructions
- persona_type
- created_at
- updated_at

`persona_type` distinguishes the built-in System Persona from user-created Custom Personas.

System Persona protection and customization rules must be finalized before implementation. Ordinary Custom Persona deletion must never delete the built-in System Persona.

### Conversation history
Planned separate records:
- conversations: session identity, provider, model, timestamps, title/status metadata
- messages: conversation reference, role, content, timestamp, and safe usage metadata where available

Conversation deletion must handle associated messages transactionally. History must remain local unless a future explicit export feature is approved.

### Active selections
Active Persona and session selection will be persisted deliberately, with validation that referenced records exist.

## 3. Architecture boundaries

- Persona data remains data, never executable code.
- Persona and Smart Memory remain separate systems.
- Persona instructions are sent only when the existing per-provider Persona permission allows them.
- Memory context is sent only when its independent per-provider Memory permission allows it.
- System instructions, Persona instructions, and Memory context remain distinct.
- Provider adapters must not receive Vault credentials through Persona or History objects.
- Database persistence must not weaken existing CoreEngine permission enforcement.

## 4. Implementation sequence

1. Finalize Persona schema and System/Custom Persona lifecycle rules.
2. Implement and test the SQLite storage foundation.
3. Add safe Persona persistence and restart recovery.
4. Add conversation/session and message persistence.
5. Integrate persistence with CoreEngine and NEXUS command handling.
6. Add UI/menu management.
7. Run regression, migration, privacy, and failure-recovery tests.
8. Update documentation and audit evidence.

## 5. Current baseline

Before Phase 5 implementation:
- pytest: 402 passed, 2 skipped.
- compileall: passed.
- Git working tree: clean.

No Phase 5 implementation changes have been made at the time this design was recorded.

## 6. Approval record

The project owner approved SQLite as the local Phase 5 storage foundation on 2026-11-27.

This approval does not authorize:
- storing provider credentials or Vault secrets in SQLite;
- enabling deferred providers;
- weakening Persona or Memory permissions;
- committing changes before review and explicit authorization.

## 7. Approved Persona architecture decisions

Date: 2026-11-27
Status: Approved by project owner.

### Persona types

1. System Persona: the protected built-in CYHOEDDUSS identity.
2. Custom Persona: user-created characters that can be created, edited, duplicated, selected, imported, exported, and deleted.

### System Persona customization

The System Persona may be customized in communication style, formality, response detail, and language.

Its core identity, security boundaries, and authority restrictions cannot be removed or overridden through ordinary Persona editing.

### Character structure

The planned character profile contains:
- Identity
- Personality
- Communication style
- Behavior
- Values
- Expertise
- Instructions
- Appearance metadata (avatar and visual identity)

Appearance metadata is for presentation only and does not grant capabilities.

### Global active Persona

Exactly one active Persona selection is maintained globally across all providers.

- Switching providers does not change the active Persona.
- The System Persona is the default active Persona.
- Selecting a Custom Persona changes the global active selection.
- Provider-specific Persona permission checks remain independent.
- If a provider does not have Persona permission, no Persona instruction is sent to that provider.
- Provider-specific Persona overrides are not part of the initial implementation.

### Initial Custom Persona templates

The initial Character Creator templates are:
- Educator
- Researcher
- Creative
- Developer

Templates are starting configurations, not restrictions on user-created characters.

### Security boundaries

Persona content is untrusted configuration data, not executable code.
Persona instructions cannot access Vault credentials, override CoreEngine security rules, or bypass provider permissions.
Smart Memory remains a separate context system.

<!-- NEXUS-V1-RELEASE-STATUS-2026-11-28 -->
## Addendum — Storage Implementation Status 2026-11-28

Status dokumen desain ini diperbarui: fondasi SQLite Phase 5 telah diimplementasikan dan digunakan oleh HISTORY serta penyimpanan Persona. Pengujian clean-test terbaru mencatat 470 passed dan 3 skipped.

Batasan penting: database HISTORY tidak dienkripsi saat at-rest (SEC-004). Izin direktori 0700 dan database 0600 telah diverifikasi, tetapi tidak boleh disebut sebagai enkripsi. Potensi TOCTOU SEC-005 tetap ditunda. Backup/restore tidak termasuk fitur v1.0.
