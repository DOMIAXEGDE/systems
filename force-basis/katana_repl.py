"""Command dispatch and Python plugin registration for the Katana editor.

A plugin exports register(api). Call api.add_command(name, handler, help_text)
inside that function. Each handler receives the editor and a list of parsed
arguments and may return a string to print. Packages can advertise register
as an entry point in the katana_learn.plugins group for startup discovery.
"""

import importlib
import re
import shlex
from importlib import metadata


PLUGIN_GROUP = "katana_learn.plugins"


class _CommandAPI:
    def __init__(self):
        self._commands = {}

    def add_command(self, name, handler, help_text):
        """Register one command. Help text may begin with its usage signature."""
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_.-]*", name):
            raise ValueError(f"Invalid command name {name!r}. Use lowercase letters, digits, '.', '-' or '_', starting with a letter.")
        if name in self._commands:
            raise ValueError(f"Command {name!r} is already registered.")
        if not callable(handler):
            raise ValueError(f"Command {name!r} requires a callable handler.")
        if not isinstance(help_text, str) or not help_text.strip():
            raise ValueError(f"Command {name!r} requires help text.")
        help_text = help_text.strip()
        if help_text.split(maxsplit=1)[0] != name:
            help_text = f"{name}  {help_text}"
        self._commands[name] = handler, help_text


class CommandRegistry(_CommandAPI):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self._plugins = {}
        self.add_command("help", self._help, "help [command]  Show available commands or help for one command.")
        self.add_command("plugins", self._list_plugins, "plugins  List loaded plugins and their commands.")
        self.add_command("plugin", self._plugin, "plugin load MODULE  Load an importable Python module that exports register(api).")

    def names(self):
        return sorted(self._commands)

    def execute(self, line):
        try:
            words = shlex.split(line)
        except ValueError as exc:
            raise ValueError(f"Could not parse command: {exc}") from exc
        if not words:
            return None
        name, *args = words
        if name not in self._commands:
            raise ValueError(f"Unknown command {name!r}. Type help for a list of commands.")
        handler, _ = self._commands[name]
        try:
            result = handler(self.editor, args)
        except ValueError:
            raise
        except (Exception, SystemExit) as exc:
            raise ValueError(f"{name} failed: {exc}") from exc
        if result is not None and not isinstance(result, str):
            raise ValueError(f"Command {name!r} must return text or None.")
        return result

    def _help(self, editor, args):
        if not args:
            return "\n".join(self._commands[name][1] for name in self.names())
        if len(args) != 1:
            raise ValueError("Usage: help [command]")
        name = args[0]
        if name not in self._commands:
            raise ValueError(f"Unknown command {name!r}. Type help for a list of commands.")
        return self._commands[name][1]

    def _list_plugins(self, editor, args):
        if args:
            raise ValueError("Usage: plugins")
        if not self._plugins:
            return "No plugins loaded."
        return "\n".join(
            f"{name}: {', '.join(self._plugins[name][1]) or '(no commands)'}"
            for name in sorted(self._plugins)
        )

    def _plugin(self, editor, args):
        if len(args) != 2 or args[0] != "load":
            raise ValueError("Usage: plugin load MODULE")
        module_name = args[1]
        if not all(part.isidentifier() for part in module_name.split(".")):
            raise ValueError(f"Invalid Python module name {module_name!r}.")
        importlib.invalidate_caches()
        module = importlib.import_module(module_name)
        register = getattr(module, "register", None)
        return self._register_plugin(module_name, register)

    def _register_plugin(self, name, register):
        if not callable(register):
            raise ValueError(f"Plugin {name!r} needs a register(api) function.")
        if name in self._plugins and self._plugins[name][0] is not register:
            raise ValueError(f"A different plugin named {name!r} is already loaded.")
        for loaded_name, (hook, _) in self._plugins.items():
            if hook is register:
                return f"Plugin {loaded_name!r} is already loaded."

        # Publish the complete batch only after the hook succeeds.
        staged = _CommandAPI()
        register(staged)
        collisions = sorted(self._commands.keys() & staged._commands.keys())
        if collisions:
            raise ValueError(f"Commands already registered: {', '.join(collisions)}.")
        names = sorted(staged._commands)
        self._commands.update(staged._commands)
        self._plugins[name] = register, names
        return f"Loaded plugin {name!r} ({len(names)} commands)."

    def load_installed_plugins(self):
        messages = []
        try:
            entries = metadata.entry_points(group=PLUGIN_GROUP)
        except Exception as exc:
            return [f"Could not discover plugins: {exc}"]
        for entry in sorted(entries, key=lambda ep: (ep.name, ep.value)):
            try:
                messages.append(self._register_plugin(entry.name, entry.load()))
            except (Exception, SystemExit) as exc:
                messages.append(f"Could not load plugin {entry.name!r}: {exc}")
        return messages
