# Katana command terminal

Run `python katana_learn.py` from the editor directory. Type `help` in the terminal and press Enter to see the available commands. Use `help save` for help with one command.

To review duplicates in a file with one entry per line, enter these commands one at a time. The right panel shows the duplicate entries so you can review them before running `normalize`.

```text
auto-remove off
mode delimiter
delimiter ''
open "notes with spaces.txt"
status
```

`normalize` keeps the first occurrence of each entry. Use `save` to write the result, or `save "clean notes.txt"` to save a copy. For the original spaced-dot separator, enter `delimiter " . "`.

## Load a Python module

Save the following as `katana_words.py` beside `katana_learn.py`.

```python
def count_words(editor, args):
    if args:
        raise ValueError("Usage: words.count")
    count = len(editor.get_text().split())
    return f"{count} words"


def register(api):
    api.add_command("words.count", count_words, "words.count  Count words in the editor.")
```

Enter `plugin load katana_words`, then `help words.count` or `words.count`. This loads an importable module for the current session. Enter `plugins` to see the loaded modules and their commands.

A handler receives the editor and a list of arguments with quoting already processed. Call `editor.get_text()` to read the input panel or `editor.set_text(value)` to replace its contents. Return a string for the terminal to display, or return `None` for no output.

## Install a plugin for automatic loading

Put `katana_words.py` in a directory named `katana-words` alongside the following `pyproject.toml`.

```toml
[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"

[project]
name = "katana-words"
version = "0.1.0"

[project.entry-points."katana_learn.plugins"]
words = "katana_words:register"

[tool.setuptools]
py-modules = ["katana_words"]
```

From the parent directory, run `python -m pip install ./katana-words` with the same Python interpreter you use to launch Katana. Restart the editor and enter `plugins` to see `words` and its `words.count` command. Katana calls the registered entry point at startup. Install plugins from authors you trust because their Python code runs with the editor's permissions.
