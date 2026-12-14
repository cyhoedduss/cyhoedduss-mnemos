"""Lightweight plain terminal UI for CYHOEDDUSS conversations."""

import sys


GOLD = "\033[38;2;245;166;35m"
BRONZE = "\033[38;2;215;135;0m"
RESET = "\033[0m"


class PlainTerminalConversationUI:
    """Simple terminal interface with standard input and Tab completion."""

    def __init__(
        self,
        status="OFFLINE",
        title="CYHOEDDUSS-MNEMOS",
        suggestions=None,
        vault_status="TERKUNCI",
        memory_status="OFF",
        color=None,
        model_label="",
    ):
        self.status = str(status)
        self.title = title
        self.model_label = str(model_label or "")
        self.suggestions = tuple(suggestions or ())
        self.vault_status = str(vault_status)
        self.memory_status = str(memory_status)
        self.color = sys.stdout.isatty() if color is None else bool(color)

    def set_status(self, status):
        self.status = str(status)

    def set_vault_status(self, status):
        self.vault_status = str(status)

    def set_memory_status(self, status):
        self.memory_status = str(status)

    def set_model(self, provider=None, model=None):
        parts = [str(p).strip() for p in (provider, model) if p and str(p).strip()]
        self.model_label = " · ".join(parts)

    def render_header(self):
        import shutil

        width = max(
            20,
            min(shutil.get_terminal_size(fallback=(64, 24)).columns, 64),
        )
        title = self.title
        model_part = f"  ·  {self.model_label}" if self.model_label else ""
        if self.color:
            header_line = f"\033[1m{GOLD}{title}{RESET}{BRONZE}{model_part}{RESET}"
            divider = f"{BRONZE}{'─' * width}{RESET}"
        else:
            header_line = f"{title}{model_part}"
            divider = "─" * width
        self.write(header_line)
        self.write(divider, compact=True)

    def write(self, value="", compact=False):
        if value is not None and str(value):
            print(str(value), flush=True)

    def begin_stream(self, prefix=""):
        if prefix:
            sys.stdout.write(str(prefix))
            sys.stdout.flush()

    def write_stream(self, chunk):
        if chunk:
            sys.stdout.write(str(chunk))
            sys.stdout.flush()

    def finish_stream(self):
        sys.stdout.write("\n")
        sys.stdout.flush()

    def suspend_call(self, callback, *args, **kwargs):
        return callback(*args, **kwargs)

    def wait_for_enter(self, prompt="Tekan Enter untuk kembali ke percakapan..."):
        try:
            input(prompt)
        except (EOFError, KeyboardInterrupt):
            pass

    def _filtered_suggestions(self, value):
        if not value.startswith("/"):
            return []

        prefix = value.casefold()
        return [
            item for item in self.suggestions
            if item.casefold().startswith(prefix)
        ]

    def _input_with_completion(self, prompt):
        try:
            import readline
        except ImportError:
            return input(prompt)

        previous_completer = readline.get_completer()
        previous_delimiters = readline.get_completer_delims()

        def complete(text, state):
            matches = self._filtered_suggestions(text)
            if state < len(matches):
                return matches[state]
            return None

        try:
            # Perlakukan seluruh perintah, termasuk spasi, sebagai satu input.
            readline.set_completer_delims("\t\n")
            readline.set_completer(complete)
            readline.parse_and_bind("tab: complete")
            return input(prompt)
        finally:
            readline.set_completer(previous_completer)
            readline.set_completer_delims(previous_delimiters)

    def run(self, on_line, should_continue=lambda: True):
        prompt = f"\001{GOLD}\002❯ \001{RESET}\002" if self.color else "❯ "

        while should_continue():
            try:
                line = self._input_with_completion(prompt)
            except (EOFError, KeyboardInterrupt):
                break

            if line.strip().lower() in ("/back", "/menu"):
                break

            if line.strip():
                on_line(line)
