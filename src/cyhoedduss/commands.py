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
        "search": None,
        "status": None,
        "providers": None,
        "exit": None,
        "provider": {
            "list": 0,
            "select": 1,
            "auth": 1,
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
        },
        "history": {
            "list": 0,
            "show": 1,
            "continue": 1,
            "delete": 1,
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
    }

    MAX_INPUT_LENGTH = 4096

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

        args = tuple(parts[1:])
        specification = self.COMMANDS[name]

        if name == 'search':
            if len(args) > 1 or (
                args and args[0] not in ('status', 'off')
            ):
                raise ValidationError(
                    'Gunakan /search, /search status, atau /search off.'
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
