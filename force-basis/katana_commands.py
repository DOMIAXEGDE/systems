"""Built-in editor commands for the Katana terminal."""

from os.path import expanduser


# Command name, editor BooleanVar, and help text.
_SWITCHES = (
    ("trim", "strip_items", "Trim whitespace around entries when parsing."),
    ("case-insensitive", "case_insensitive", "Ignore letter case when comparing entries."),
    ("auto-remove", "auto_remove", "Remove duplicates automatically after edits and on save."),
)


def _on_off(value):
    return "on" if value else "off"


def _delimiter_label(value):
    return repr(value) if value else "newline (empty delimiter)"


def _mode_label(editor):
    return "delimiter" if editor.delim_mode.get() else "normal"


def _editor_action(command, method_name, accepts_path=False):
    def run(editor, args):
        if accepts_path:
            if len(args) > 1 or (args and not args[0]):
                raise ValueError(f"Usage: {command} [path] (quote paths containing spaces)")
            if args:
                return getattr(editor, method_name)(expanduser(args[0]))
        elif args:
            raise ValueError(f"Usage: {command}")
        return getattr(editor, method_name)()

    return run


def _mode(editor, args):
    if args:
        if len(args) != 1 or args[0].lower() not in ("normal", "delimiter"):
            raise ValueError("Usage: mode [normal|delimiter]")
        enabled = args[0].lower() == "delimiter"
        if enabled != editor.delim_mode.get():
            editor.delim_mode.set(enabled)
            editor.on_mode_change()
    return f"Mode: {_mode_label(editor)}"


def _delimiter(editor, args):
    if len(args) > 1:
        raise ValueError("Usage: delimiter [value] (quote delimiters containing spaces)")
    if args:
        editor.delim_var.set(args[0])
        editor.refresh_stats()
    return f"Delimiter: {_delimiter_label(editor.delim_var.get())}"


def _switch(command, variable):
    def run(editor, args):
        setting = getattr(editor, variable)
        if args:
            if len(args) != 1 or args[0].lower() not in ("on", "off"):
                raise ValueError(f"Usage: {command} [on|off]")
            setting.set(args[0].lower() == "on")
            editor.refresh_stats()
        return f"{command}: {_on_off(setting.get())}"

    return run


def _status(editor, args):
    if args:
        raise ValueError("Usage: status")
    lines = [
        f"File: {editor.filepath or '(untitled)'}",
        f"Mode: {_mode_label(editor)}",
        f"Delimiter: {_delimiter_label(editor.delim_var.get())}",
    ]
    for command, variable, _ in _SWITCHES:
        lines.append(f"{command}: {_on_off(getattr(editor, variable).get())}")
    if editor.delim_mode.get():
        entries, duplicates = editor.get_entries_and_dups()
        lines.append(f"Entries: {len(entries)} total, {len(entries) - len(duplicates)} unique, "
                     f"{len(duplicates)} duplicates")
    return "\n".join(lines)


def register_editor_commands(registry):
    add = registry.add_command
    add("new", _editor_action("new", "new_file"), "new  Start a blank document.")
    add("open", _editor_action("open", "open_file", accepts_path=True),
        "open [path]  Open a UTF-8 file. Omit the path to choose a file.")
    add("save", _editor_action("save", "save", accepts_path=True),
        "save [path]  Save the document. Supply a path to save under another name.")
    add("normalize", _editor_action("normalize", "normalize"),
        "normalize  Remove duplicate entries, keeping their first occurrences.")
    add("sort", _editor_action("sort", "sort_unique"), "sort  Sort unique entries in the editor.")
    add("copy-unique", _editor_action("copy-unique", "copy_unique_newlines"),
        "copy-unique  Copy unique entries to the clipboard, one per line.")
    add("mode", _mode, "mode [normal|delimiter]  Show or set the editing mode.")
    add("delimiter", _delimiter,
        """delimiter [value]  Show or set the separator. Use " . " for a spaced dot or '' for newlines.""")
    for command, variable, description in _SWITCHES:
        add(command, _switch(command, variable), f"{command} [on|off]  {description}")
    add("status", _status, "status  Show the file, parsing settings, and entry counts.")
