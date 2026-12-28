import shlex
from dataclasses import dataclass

from .errors import ValidationError


@dataclass(frozen=True)
class Command:
    name: str
    args: tuple[str, ...] = ()


class CommandProcessor:
    """Safely parse and validate NEXUS commands."""

    COMMANDS = {
        "help": None,
        "copy": None,
        "compact": None,
        "schedule": {
            "": 0,
            "list": 0,
            "tick": 0,
            "add": 1,
            "run": 1,
            "output": 1,
            "pause": 1,
            "resume": 1,
            "delete": 1,
        },
        "search": {"": 0, "status": 0, "off": 0, "engine": 0},
        "image": {"": 0, "list": 0, "last": 0, "open": 0, "status": 0, "clear": 0},
        "agent": {"": 0, "on": 0, "off": 0, "status": 0},
        "skill": {
            "": 0,
            "list": 0,
            "clear": 0,
            "pending": 0,
            "show": 1,
            "use": 1,
            "delete": 1,
            "approve": 1,
            "reject": 1,
            "create": 1,
            "nudge": 0,
        },
        "status": None,
        "logs": {"": 0, "clear": 0},
        "details": None,
        "providers": None,
        "exit": None,
        "ui": {"plain": 0, "curses": 0, "web": 0, "telegram": 0},
        "provider": {
            "list": 0,
            "select": 1,
            "auth": 1,
            "memory": {"status": 0, "on": 0, "off": 0},
        },
        "model": {
            "list": 0,
            "select": 1,
            "refresh": 0,
        },
        "persona": {
            "list": 0,
            "select": 1,
            "delete": 1,
            "address": 0,
        },
        "new": None,
        "project": {
            "": 0,
            "status": 0,
            "list": 0,
            "clear": 0,
            "select": 1,
            "delete": 1,
            "create": 1,
            "decide": 1,
            "task": 1,
            "done": 1,
            "ask": 1,
            "resolve": 1,
        },
        "history": {
            "list": 0,
            "show": 1,
            "continue": 1,
            "delete": 1,
            "rename": 2,
            "search": 1,
            "allow": 1,
        },
        "vault": {
            "status": 0,
            "init": 0,
            "unlock": 0,
            "lock": 0,
            "add": 1,
            "remove": 1,
            "list": 0,
        },
        "ingat": {"": 0, "daftar": 0, "edit": 2, "hapus": 1, "pulihkan": 1, "on": 0, "off": 0},
        "storage": {"": 0, "list": 0, "info": 0, "read": 1, "write": 1, "access": {"on": 0, "off": 0, "status": 0}},
        "brankas": {"": 0, "list": 0, "encrypt": 0, "decrypt": 0},
    }

    MAX_INPUT_LENGTH = 4096

    @classmethod
    def completion_commands(cls):
        """Return executable command paths from the command registry."""
        result = []

        def add_subcommands(prefix, specification):
            for subcommand, expected in specification.items():
                if not subcommand:
                    continue
                path = f"{prefix} {subcommand}"
                if isinstance(expected, dict):
                    add_subcommands(path, expected)
                else:
                    result.append(path)

        for name, specification in cls.COMMANDS.items():
            root_command = f"/{name}"
            if specification is None:
                result.append(root_command)
            elif isinstance(specification, dict):
                if "" in specification:
                    result.append(root_command)
                add_subcommands(root_command, specification)
            else:
                result.append(root_command)

        return tuple(result)

    def parse(self, text: str) -> Command:
        if not isinstance(text, str):
            raise ValidationError("Command must be text.")

        text = text.strip()

        if not text:
            raise ValidationError("Command cannot be empty.")

        if len(text) > self.MAX_INPUT_LENGTH:
            raise ValidationError("Command is too long.")

        try:
            parts = shlex.split(text)
        except ValueError:
            raise ValidationError("Invalid command syntax.") from None

        if not parts:
            raise ValidationError("Command cannot be empty.")

        command_token = parts[0]

        if not command_token.startswith("/"):
            raise ValidationError("Commands must start with '/'.")

        name = command_token[1:]

        if not name or name not in self.COMMANDS:
            raise ValidationError("Unknown command.")

        if name == "persona":
            raw = text[len(command_token):].strip()
            if raw:
                try:
                    parsed_persona = shlex.split(raw)
                except ValueError:
                    raise ValidationError(
                        "Invalid command syntax."
                    ) from None

                if (
                    parsed_persona
                    and parsed_persona[0].lower() == "address"
                ):
                    if len(parsed_persona) == 1:
                        return Command(name, ("address",))

                    remainder = raw.split(None, 1)[1].strip()

                    if remainder.lower() == "reset":
                        return Command(name, ("address", "reset"))

                    if remainder[0] in ("'", '"'):
                        try:
                            parsed_name = shlex.split(remainder)
                        except ValueError:
                            raise ValidationError(
                                "Invalid command syntax."
                            ) from None
                        if len(parsed_name) != 1:
                            raise ValidationError(
                                "Gunakan /persona address NAMA."
                            )
                        address = parsed_name[0]
                    else:
                        address = remainder

                    if not address.strip():
                        raise ValidationError(
                            "Nama panggilan tidak boleh kosong."
                        )

                    return Command(name, ("address", address))

        if name == "logs":
            rest = tuple(parts[1:])
            if len(rest) > 1:
                raise ValidationError("Gunakan /logs, /logs ID, atau /logs clear.")
            return Command(name, rest)

        if name == "history":
            raw = text[len(command_token):].strip()
            if not raw:
                raise ValidationError("Command '/history' requires a subcommand.")
            try:
                parsed = shlex.split(raw)
            except ValueError:
                raise ValidationError("Invalid command syntax.") from None
            if not parsed:
                raise ValidationError("Command '/history' requires a subcommand.")
            sub = parsed[0].lower()
            if sub == "rename":
                if len(parsed) < 3:
                    raise ValidationError("Gunakan /history rename NOMOR JUDUL_BARU.")
                ref = parsed[1]
                remainder = raw.split(None, 2)[2].strip()
                if remainder and remainder[0] in ("'", '"') and len(parsed) == 3:
                    remainder = parsed[2]
                if not remainder.strip():
                    raise ValidationError("Judul sesi baru tidak boleh kosong.")
                return Command(name, ("rename", ref, remainder.strip()))
            if sub == "delete":
                if len(parsed) < 2:
                    raise ValidationError("Gunakan /history delete NOMOR.")
                joined = ",".join(parsed[1:])
                return Command(name, ("delete", joined))
            if sub == "search":
                if len(parsed) < 2:
                    raise ValidationError("Gunakan /history search KATA_KUNCI.")
                remainder = raw.split(None, 1)[1].strip()
                if remainder and remainder[0] in ("'", '"') and len(parsed) == 2:
                    remainder = parsed[1]
                return Command(name, ("search", remainder.strip()))
            if sub == "allow":
                mode = parsed[1].lower() if len(parsed) >= 2 else "status"
                if mode not in ("on", "off", "status") or len(parsed) > 2:
                    raise ValidationError("Gunakan /history allow [on|off|status].")
                return Command(name, ("allow", mode))

        if name == "schedule":
            raw = text[len(command_token):].strip()
            if not raw:
                return Command(name, ("list",))
            try:
                parsed = shlex.split(raw)
            except ValueError:
                raise ValidationError("Invalid command syntax.") from None
            if not parsed:
                return Command(name, ("list",))
            sub = parsed[0].lower()
            if sub in ("list", "tick"):
                if len(parsed) != 1:
                    raise ValidationError(f"Gunakan /schedule {sub}.")
                return Command(name, (sub,))
            if sub in ("run", "output", "pause", "resume", "delete"):
                if len(parsed) != 2:
                    raise ValidationError(f"Gunakan /schedule {sub} NOMOR.")
                return Command(name, (sub, parsed[1]))
            if sub == "add":
                if len(parsed) < 2:
                    raise ValidationError("Gunakan /schedule add NAMA|JADWAL|PROMPT.")
                remainder = raw.split(None, 1)[1].strip()
                if remainder and remainder[0] in ("'", '"') and len(parsed) == 2:
                    remainder = parsed[1]
                return Command(name, ("add", remainder.strip()))
            raise ValidationError("Subperintah /schedule tidak dikenal.")

        if name == "skill":
            raw = text[len(command_token):].strip()
            if not raw:
                return Command(name, ("list",))
            try:
                parsed = shlex.split(raw)
            except ValueError:
                raise ValidationError("Invalid command syntax.") from None
            if not parsed:
                return Command(name, ("list",))
            sub = parsed[0].lower()
            if sub in ("list", "clear", "pending"):
                if len(parsed) != 1:
                    raise ValidationError(f"Gunakan /skill {sub}.")
                return Command(name, (sub,))
            if sub in ("show", "use", "delete", "approve", "reject"):
                if len(parsed) != 2:
                    raise ValidationError(f"Gunakan /skill {sub} NOMOR_ATAU_NAMA.")
                return Command(name, (sub, parsed[1]))
            if sub == "nudge":
                if len(parsed) == 1:
                    return Command(name, ("nudge", "status"))
                if len(parsed) == 2 and parsed[1].lower() in ("on", "off", "status"):
                    return Command(name, ("nudge", parsed[1].lower()))
                raise ValidationError("Gunakan /skill nudge [on|off|status].")
            if sub == "create":
                if len(parsed) < 2:
                    raise ValidationError("Gunakan /skill create NAMA|DESKRIPSI|ISI.")
                remainder = raw.split(None, 1)[1].strip()
                if remainder and remainder[0] in ("'", '"') and len(parsed) == 2:
                    remainder = parsed[1]
                return Command(name, ("create", remainder.strip()))
            raise ValidationError("Subperintah /skill tidak dikenal.")

        if name == "project":
            raw = text[len(command_token):].strip()
            if not raw:
                return Command(name, ("status",))
            try:
                parsed = shlex.split(raw)
            except ValueError:
                raise ValidationError("Invalid command syntax.") from None
            if not parsed:
                return Command(name, ("status",))
            sub = parsed[0].lower()
            if sub in ("status", "list", "clear"):
                if len(parsed) != 1:
                    raise ValidationError(f"Gunakan /project {sub}.")
                return Command(name, (sub,))
            if sub in ("select", "delete", "done", "resolve"):
                if len(parsed) != 2:
                    raise ValidationError(f"Gunakan /project {sub} NOMOR.")
                return Command(name, (sub, parsed[1]))
            if sub in ("create", "decide", "task", "ask"):
                if len(parsed) < 2:
                    raise ValidationError(f"Gunakan /project {sub} TEKS.")
                remainder = raw.split(None, 1)[1].strip()
                if remainder and remainder[0] in ("'", '"') and len(parsed) == 2:
                    remainder = parsed[1]
                if not remainder.strip():
                    raise ValidationError("Teks tidak boleh kosong.")
                return Command(name, (sub, remainder.strip()))
            raise ValidationError("Unknown subcommand.")

        if name == "ingat":
            raw = text[len(command_token):].strip()
            if not raw:
                return Command(name)

            try:
                parsed = shlex.split(raw)
            except ValueError:
                raise ValidationError("Invalid command syntax.") from None

            if not parsed:
                return Command(name)

            if raw[0] not in ("'", '"'):
                subcommand = parsed[0].lower()

                if subcommand == "daftar":
                    if len(parsed) != 1:
                        raise ValidationError("Gunakan /ingat daftar.")
                    return Command(name, ("daftar",))

                if subcommand in ("on", "off"):
                    if len(parsed) != 1:
                        raise ValidationError(f"Gunakan /ingat {subcommand}.")
                    return Command(name, (subcommand,))

                if subcommand == "edit":
                    if len(parsed) < 3:
                        raise ValidationError("Gunakan /ingat edit NOMOR TEKS_BARU.")
                    remainder = raw.split(None, 2)[2].strip()
                    if remainder and remainder[0] in ("'", '"') and len(parsed) == 3:
                        remainder = parsed[2]
                    if not remainder.strip():
                        raise ValidationError("Isi pembaruan memori tidak boleh kosong.")
                    return Command(name, ("edit", f"{parsed[1]}|{remainder.strip()}"))

                if subcommand == "hapus":
                    if len(parsed) == 2:
                        return Command(name, ("hapus", parsed[1]))
                    if len(parsed) == 3 and parsed[1].lower() == "semua" and parsed[2].lower() in ("ya", "confirm"):
                        return Command(name, ("hapus", "semua ya"))
                    raise ValidationError("Gunakan /ingat hapus NOMOR atau /ingat hapus semua.")

                if subcommand == "pulihkan":
                    if len(parsed) != 2:
                        raise ValidationError("Gunakan /ingat pulihkan NOMOR.")
                    return Command(name, ("pulihkan", parsed[1]))

            content = parsed[0] if raw[0] in ("'", '"') and len(parsed) == 1 else raw
            if not content.strip():
                raise ValidationError("Isi ingatan tidak boleh kosong.")
            return Command(name, ("buat", content))

        args = tuple(parts[1:])
        if name == "storage":
            raw = text[len(command_token):].strip()
            if not raw:
                return Command(name, ("list",))
            parsed = raw.split()
            sub = parsed[0].lower()
            if sub == "info":
                if len(parsed) != 1:
                    raise ValidationError("Gunakan /storage info.")
                return Command(name, (sub,))
            if sub == "list":
                target = raw[len(parsed[0]):].strip()
                if target:
                    return Command(name, ("list", target))
                return Command(name, ("list",))
            if sub == "read":
                target = raw[len(parsed[0]):].strip()
                if not target:
                    raise ValidationError("Gunakan /storage read NAMA_ATAU_NOMOR.")
                return Command(name, ("read", target))
            if sub == "write":
                payload = raw[len(parsed[0]):].strip()
                if "|" not in payload:
                    raise ValidationError("Gunakan /storage write NAMA_FILE|ISI_TEKS.")
                fname, content = payload.split("|", 1)
                if not fname.strip():
                    raise ValidationError("Nama file tidak boleh kosong.")
                return Command(name, ("write", fname.strip(), content))
            if sub == "access":
                if len(parsed) != 2 or parsed[1].lower() not in ("on", "off", "status"):
                    raise ValidationError("Gunakan /storage access on, off, atau status.")
                return Command(name, ("access", parsed[1].lower()))
            raise ValidationError("Subperintah /storage tidak dikenal. Gunakan list, info, read, write, atau access.")

        if name == "brankas":
            if not args:
                return Command(name, ("list",))
            sub = args[0].lower()
            if sub in ("list", "encrypt", "decrypt") and len(args) == 1:
                return Command(name, (sub,))
            raise ValidationError("Gunakan /brankas list, encrypt, atau decrypt.")

        if name == "provider" and args and args[0] == "memory":
            if len(args) != 2 or args[1] not in ("status", "on", "off"):
                raise ValidationError(
                    "Gunakan /provider memory status, on, atau off."
                )
            return Command(name, args)
        specification = self.COMMANDS[name]

        if name == 'search':
            if args and args[0] == 'engine':
                if len(args) > 2 or (
                    len(args) == 2
                    and args[1].lower() not in ('auto', 'duckduckgo', 'tavily', 'brave', 'serper')
                ):
                    raise ValidationError(
                        'Gunakan /search engine [auto|duckduckgo|tavily|brave|serper].'
                    )
            elif len(args) > 1 or (
                args and args[0] not in ('status', 'off')
            ):
                raise ValidationError(
                    'Gunakan /search, /search status, /search off, atau /search engine.'
                )
        elif name == 'image':
            return Command(name=name, args=args)
        elif name == 'agent':
            if len(args) > 1 or (
                args and args[0] not in ('on', 'off', 'status')
            ):
                raise ValidationError(
                    'Gunakan /agent on, /agent off, atau /agent status.'
                )
        elif specification is None:
            if args:
                raise ValidationError("This command takes no arguments.")

        elif isinstance(specification, dict):
            if not args:
                raise ValidationError(
                    f"Command '/{name}' requires a subcommand."
                )

            subcommand = args[0]

            if subcommand not in specification:
                raise ValidationError("Unknown subcommand.")

            expected = specification[subcommand]

            if len(args) - 1 != expected:
                raise ValidationError("Invalid number of arguments.")

        elif len(args) != specification:
            raise ValidationError("Invalid number of arguments.")

        if any(not arg.strip() for arg in args):
            raise ValidationError("Arguments cannot be empty.")

        return Command(name=name, args=args)
