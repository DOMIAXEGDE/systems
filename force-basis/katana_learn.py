#!/usr/bin/env python3
"""
Delimited Text Editor (Samurai Styling)

- Normal mode: acts like a simple text editor.
- Delimiter mode: treats the text as a list of entries separated by a custom delimiter.
  - Detects duplicates
  - Optionally auto-removes duplicates (preserving first occurrence)
  - Can block saving until duplicates are removed

Styling:
- Japanese warrior palette: iron/ink, indigo, crimson lacquer, antique gold
- Geometric Asanoha (hemp leaf) pattern banner + side accents
- Simple "mon" crest + katana edge separators

Run python katana_learn.py and type help in the command terminal.
See KATANA_REPL.md for the Python plugin interface.
"""

from os.path import basename, commonprefix, exists, samefile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from katana_commands import register_editor_commands
from katana_repl import CommandRegistry

APP_TITLE = "侍 Delimited Text Editor — Unique Entries"

DEFAULT_DELIMITER = " . "  # matches your example style nicely

# --- Samurai palette ---
INK = "#0b0f14"            # near-black ink
IRON = "#111827"           # dark panel
STEEL = "#0f172a"          # alternate panel
INDIGO = "#1e3a8a"         # samurai indigo
CRIMSON = "#b91c1c"        # lacquer red
GOLD = "#d4af37"           # antique gold
BONE = "#e5e7eb"           # light text
MUTED = "#9ca3af"          # muted text
EDGE = "#2a3444"           # borders / lines
SELECT = "#7f1d1d"         # selection / highlight
INSERT = "#fbbf24"         # caret accent (golden)

# Fonts (fallback-friendly)
FONT_UI = ("Segoe UI", 10)
FONT_HEAD = ("Yu Mincho", 11, "bold")  # Windows JP font often available; fallback if missing
FONT_MONO = ("Consolas", 11)


def parse_entries(raw: str, delimiter: str, strip_items: bool = True):
    if delimiter == "":
        parts = raw.splitlines()
    else:
        parts = raw.split(delimiter)

    entries = []
    for p in parts:
        item = p.strip() if strip_items else p
        if item != "":
            entries.append(item)
    return entries


def find_duplicates(entries, case_insensitive: bool):
    seen = {}
    dup_indices = []
    for i, e in enumerate(entries):
        key = e.casefold() if case_insensitive else e
        if key in seen:
            dup_indices.append(i)
        else:
            seen[key] = i
    return dup_indices


def dedupe_preserve_order(entries, case_insensitive: bool):
    seen = set()
    out = []
    removed = 0
    for e in entries:
        key = e.casefold() if case_insensitive else e
        if key in seen:
            removed += 1
            continue
        seen.add(key)
        out.append(e)
    return out, removed


def join_entries(entries, delimiter: str):
    if delimiter == "":
        return "\n".join(entries)
    return delimiter.join(entries)


# ------------------ Pattern drawing (Asanoha / crest / separators) ------------------

def draw_asanoha(canvas: tk.Canvas, w: int, h: int, cell: int = 36, line_color: str = "#22304a", accent: str = "#2b3b5f"):
    """
    Draw a repeating Asanoha-inspired pattern (hemp leaf geometry approximation).
    It's not a perfect traditional construction, but reads as the iconic star/triangular lattice.
    """
    canvas.delete("pattern")

    if w <= 2 or h <= 2:
        return

    # Background blocks to add depth (subtle banding)
    band = max(24, cell)
    y = 0
    toggle = False
    while y < h:
        canvas.create_rectangle(0, y, w, y + band, fill=(STEEL if toggle else IRON), width=0, tags="pattern")
        toggle = not toggle
        y += band

    # Pattern strokes
    # Each cell: draw a star-like hex/triangle arrangement
    for y0 in range(-cell, h + cell, cell):
        for x0 in range(-cell, w + cell, cell):
            cx = x0 + cell * 0.5
            cy = y0 + cell * 0.5
            r = cell * 0.45

            # 6-point radial spokes
            pts = []
            for k in range(6):
                ang = (k * 60) * 3.1415926535 / 180.0
                px = cx + r * (1.0 * tk.cos(ang) if hasattr(tk, "cos") else __import__("math").cos(ang))
                py = cy + r * (1.0 * tk.sin(ang) if hasattr(tk, "sin") else __import__("math").sin(ang))
                pts.append((px, py))

            # Outer hex
            for i in range(6):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % 6]
                canvas.create_line(x1, y1, x2, y2, fill=line_color, width=1, tags="pattern")

            # Inner triangles (every other vertex to center)
            for i in range(0, 6, 2):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 2) % 6]
                canvas.create_line(x1, y1, cx, cy, fill=accent, width=1, tags="pattern")
                canvas.create_line(x2, y2, cx, cy, fill=accent, width=1, tags="pattern")


def draw_katana_edge(canvas: tk.Canvas, w: int, y: int, thickness: int = 3):
    """A crisp separator reminiscent of a blade edge: dark line + gold glint."""
    canvas.create_line(0, y, w, y, fill=EDGE, width=thickness, tags="edge")
    canvas.create_line(0, y + thickness, w, y + thickness, fill=GOLD, width=1, tags="edge")


def draw_mon_crest(canvas: tk.Canvas, x: int, y: int, r: int = 18):
    """Simple crest-like mon: ring + three triangles (abstract samurai motif)."""
    canvas.create_oval(x - r, y - r, x + r, y + r, outline=GOLD, width=2, tags="crest")
    canvas.create_oval(x - r + 4, y - r + 4, x + r - 4, y + r - 4, outline=CRIMSON, width=2, tags="crest")

    # Triangles
    canvas.create_polygon(x, y - r + 6, x - 10, y + 6, x + 10, y + 6, outline=GOLD, fill="", width=2, tags="crest")
    canvas.create_polygon(x - 12, y + 4, x - r + 6, y + r - 6, x - 2, y + r - 10, outline=GOLD, fill="", width=2, tags="crest")
    canvas.create_polygon(x + 12, y + 4, x + r - 6, y + r - 6, x + 2, y + r - 10, outline=GOLD, fill="", width=2, tags="crest")


# ------------------ App ------------------

class EditorApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.minsize(740, 520)
        self.root.geometry("1000x660")
        self.root.configure(bg=INK)

        self.filepath = None
        self._dirty = False
        self._debounce_job = None
        self.history = []
        self.history_index = 0
        self.history_draft = ""

        # ====== TTK styling ======
        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass

        self.style.configure(".", font=FONT_UI, background=IRON, foreground=BONE)
        self.style.configure("TFrame", background=INK)
        self.style.configure("TLabel", background=INK, foreground=BONE)
        self.style.configure("Command.TEntry", fieldbackground=INK, foreground=BONE,
                             insertcolor=INSERT, padding=5)
        self.style.configure("TPanedwindow", background=INK)
        self.style.configure("TScrollbar", background=IRON, troughcolor=STEEL, arrowcolor=BONE)

        self.header = tk.Canvas(root, height=48, bg=IRON, highlightthickness=0)
        self.header.pack(fill="x", side="top")
        self.header.bind("<Configure>", self._redraw_header)

        self.delim_mode = tk.BooleanVar(value=True)
        self.auto_remove = tk.BooleanVar(value=True)
        self.strip_items = tk.BooleanVar(value=True)
        self.case_insensitive = tk.BooleanVar(value=False)
        self.delim_var = tk.StringVar(value=DEFAULT_DELIMITER)

        # ===== Main body =====
        body = ttk.Frame(root, padding=(12, 10, 12, 10))
        body.pack(fill="both", expand=True)

        workspace = ttk.Panedwindow(body, orient="vertical")
        workspace.pack(fill="both", expand=True)
        main = ttk.Panedwindow(workspace, orient="horizontal")
        workspace.add(main, weight=4)

        # Left: editor with a subtle framed look
        left = ttk.Frame(main)
        main.add(left, weight=4)
        self.document_label = tk.StringVar(value="Untitled")
        self._panel_heading(left, "Text input", textvariable=self.document_label)

        editor_frame = tk.Frame(left, bg=EDGE, bd=0, highlightthickness=0)
        editor_frame.pack(fill="both", expand=True)

        inner = tk.Frame(editor_frame, bg=IRON, padx=2, pady=2)
        inner.pack(fill="both", expand=True)

        self.text = tk.Text(
            inner,
            width=52,
            height=12,
            wrap="word",
            undo=True,
            bg=INK,
            fg=BONE,
            insertbackground=INSERT,
            selectbackground=SELECT,
            selectforeground=BONE,
            relief="flat",
            highlightthickness=1,
            highlightbackground=EDGE,
            highlightcolor=GOLD,
            font=FONT_MONO
        )
        self.text.pack(side="left", fill="both", expand=True)

        yscroll = ttk.Scrollbar(inner, orient="vertical", command=self.text.yview)
        yscroll.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=yscroll.set)

        # Right: live entries and duplicate indices
        right = ttk.Frame(main)
        main.add(right, weight=1)
        self._panel_heading(right, "Duplicate monitor")

        panel = tk.Frame(right, bg=EDGE, bd=0)
        panel.pack(fill="both", expand=True)

        panel_inner = tk.Frame(panel, bg=IRON, padx=10, pady=10)
        panel_inner.pack(fill="both", expand=True)

        self.stats_lbl = tk.Label(panel_inner, text="", bg=IRON, fg=BONE, anchor="w",
                                  justify="left", font=FONT_UI)
        self.stats_lbl.pack(anchor="w", fill="x", pady=(0, 10))

        tk.Label(panel_inner, text="Duplicate entries (by index):", bg=IRON, fg=MUTED, font=FONT_UI).pack(anchor="w")

        self.dup_list = tk.Listbox(
            panel_inner,
            height=5,
            bg=INK,
            fg=BONE,
            selectbackground=SELECT,
            selectforeground=BONE,
            highlightthickness=1,
            highlightbackground=EDGE,
            relief="flat",
            font=("Consolas", 10)
        )
        self.dup_list.pack(fill="both", expand=True, pady=(6, 10))

        self.registry = CommandRegistry(self)
        register_editor_commands(self.registry)
        self._build_terminal(workspace)
        self.write_terminal("Type help for commands, or help <command> for usage.")
        for message in self.registry.load_installed_plugins():
            self.write_terminal(message)

        # Bind events
        self.text.bind("<<Modified>>", self.on_text_modified)
        self.root.bind("<F6>", self.switch_focus)

        # Seed with your example (optional)
        example = (
            "instruction mask . grammar category . parser design . syntax tree . latent space configuration . semantic analysis . "
            "name resolution . input program .output program . compiler state of acceptance .implicit operation . instantiation of "
            "metaprogramming . complex programming languages . error detection . authoring runtime . compiler design* . machine code . "
            "intermediate representation . program execution on a machine . program behaviour . error layer . execution layer . "
            "machine code assembly . lexing theory . token . lazy parsing design . lowering layer . print . call . get . function . "
            "class . method . nesting layer . parsed code . incremental . pointers for edges . compilation . structure . theology . "
            "case . generalize . generate matrix . streaming . coupler . decoupler . orthogonality . break . carbon compile time . "
            "hardware . jump . heap . operate . system . software"
        )
        self.text.insert("1.0", example)
        self.text.edit_modified(False)
        self.refresh_stats()
        self.command_input.focus_set()

    @staticmethod
    def _panel_heading(parent, title, **detail):
        row = tk.Frame(parent, bg=STEEL, padx=10, pady=4)
        row.pack(fill="x")
        tk.Label(row, text=title, font=FONT_HEAD, fg=GOLD, bg=STEEL).pack(side="left")
        if detail:
            tk.Label(row, width=1, anchor="e", font=FONT_UI, fg=MUTED, bg=STEEL,
                     **detail).pack(side="right", fill="x", expand=True)

    def _redraw_header(self, evt=None):
        w = self.header.winfo_width()
        h = self.header.winfo_height()
        self.header.delete("all")

        # Pattern base
        draw_asanoha(self.header, w, h, cell=40, line_color="#1f2a44", accent="#2b3b5f")

        self.header.create_rectangle(0, 0, 270, h, fill=IRON, width=0)
        self.header.create_rectangle(0, 0, 10, h, fill=CRIMSON, width=0)
        draw_mon_crest(self.header, x=40, y=h // 2, r=16)
        self.header.create_text(70, h // 2, text="Unique Delimited Editor", anchor="w",
                                font=FONT_HEAD, fill=BONE)
        draw_katana_edge(self.header, w, h - 3, thickness=1)

    # ---------------- Command terminal ----------------

    def _build_terminal(self, workspace):
        panel = ttk.Frame(workspace)
        workspace.add(panel, weight=1)
        self._panel_heading(panel, "Command terminal",
                            text="↑ ↓  History     Tab  Complete     F6  Editor / terminal")

        output = tk.Frame(panel, bg=IRON)
        self.transcript = tk.Text(output, height=5, width=1, wrap="word", state="disabled",
                                  bg=IRON, fg=BONE, selectbackground=SELECT, font=FONT_MONO,
                                  relief="flat", highlightthickness=0, padx=9, pady=5, takefocus=False)
        scroll = ttk.Scrollbar(output, orient="vertical", command=self.transcript.yview)
        self.transcript.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.transcript.pack(side="left", fill="both", expand=True)
        self.transcript.tag_configure("command", foreground=GOLD)
        self.transcript.tag_configure("error", foreground="#fca5a5")

        prompt = tk.Frame(panel, bg=INK)
        prompt.pack(side="bottom", fill="x", pady=(2, 0))
        output.pack(fill="both", expand=True)
        tk.Label(prompt, text=">", bg=INK, fg=GOLD, font=FONT_MONO, padx=8).pack(side="left")
        self.command_input = ttk.Entry(prompt, font=FONT_MONO, style="Command.TEntry")
        self.command_input.pack(side="left", fill="x", expand=True)
        self.command_input.bind("<Return>", self.run_command)
        self.command_input.bind("<KP_Enter>", self.run_command)
        self.command_input.bind("<Up>", lambda event: self.recall_command(-1))
        self.command_input.bind("<Down>", lambda event: self.recall_command(1))
        self.command_input.bind("<Tab>", self.complete_command)

    def write_terminal(self, message, tag="output"):
        terminal = self.transcript
        terminal.configure(state="normal")
        terminal.insert("end", message.rstrip("\n") + "\n", tag)
        lines = int(terminal.index("end-1c").split(".")[0])
        if lines > 2000:
            terminal.delete("1.0", f"{lines - 1999}.0")
        terminal.configure(state="disabled")
        terminal.see("end")

    def run_command(self, event=None):
        line = self.command_input.get().strip()
        self.command_input.delete(0, "end")
        if line:
            if not self.history or self.history[-1] != line:
                self.history.append(line)
                self.history = self.history[-200:]
            self.write_terminal("> " + line, "command")
            try:
                result = self.registry.execute(line)
                if result:
                    self.write_terminal(result)
            except ValueError as exc:
                self.write_terminal(f"Error: {exc}", "error")
        self.history_index = len(self.history)
        self.history_draft = ""
        return "break"

    def _replace_command(self, value):
        self.command_input.delete(0, "end")
        self.command_input.insert(0, value)
        self.command_input.icursor("end")

    def recall_command(self, step):
        if self.history_index == len(self.history):
            self.history_draft = self.command_input.get()
        self.history_index = max(0, min(len(self.history), self.history_index + step))
        if self.history_index == len(self.history):
            self._replace_command(self.history_draft)
        else:
            self._replace_command(self.history[self.history_index])
        return "break"

    def complete_command(self, event=None):
        prefix = self.command_input.get()
        if not prefix or any(char.isspace() for char in prefix):
            return  # Normal Tab navigation outside a command name.
        matches = [name for name in self.registry.names() if name.startswith(prefix)]
        if len(matches) == 1:
            self._replace_command(matches[0] + " ")
        elif matches:
            self._replace_command(commonprefix(matches))
            self.write_terminal("  ".join(matches))
        else:
            self.command_input.bell()
        return "break"

    def switch_focus(self, event=None):
        target = self.text if self.root.focus_get() is self.command_input else self.command_input
        target.focus_set()
        return "break"

    # ---------------- File ops ----------------

    def new_file(self):
        if not self.confirm_discard_changes():
            self.set_status("New document cancelled.")
            return
        self.filepath = None
        self.set_text("", modified=False)
        self.text.edit_reset()
        self.set_status("New document.")

    def open_file(self, path=None):
        if path is None:
            path = filedialog.askopenfilename(
                title="Open", filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
            )
        if not path:
            self.set_status("Open cancelled.")
            return
        with open(path, "r", encoding="utf-8") as f:
            data = f.read()
        if not self.confirm_discard_changes():
            self.set_status("Open cancelled.")
            return
        self.filepath = path
        self.set_text(data, modified=False)
        self.text.edit_reset()
        self.set_status(f"Opened: {path}")

    def save(self, path=None):
        data = self.get_text()
        if self.delim_mode.get():
            entries, dup_idxs = self.get_entries_and_dups()
            if dup_idxs and not self.auto_remove.get():
                self.set_status("Save blocked by duplicates. Run normalize or auto-remove on.")
                return
            if dup_idxs:
                unique, _ = dedupe_preserve_order(entries, self.case_insensitive.get())
                data = join_entries(unique, self.delim_var.get())

        if path is not None and exists(path):
            current = self.filepath and exists(self.filepath) and samefile(path, self.filepath)
            if not current and not messagebox.askyesno("Save As", f"Replace {path}?"):
                self.set_status("Save cancelled.")
                return
        if path is None:
            path = self.filepath
        if path is None:
            path = filedialog.asksaveasfilename(
                title="Save As",
                defaultextension=".txt",
                filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
            )
            if not path:
                self.set_status("Save cancelled.")
                return

        with open(path, "w", encoding="utf-8") as f:
            f.write(data)
        self.filepath = path
        if data != self.get_text():
            self.set_text(data, modified=False)
        self.text.edit_modified(False)
        self._mark_dirty(False)
        self.set_status(f"Saved: {path}")

    def confirm_discard_changes(self):
        if self._dirty or self.text.edit_modified():
            return messagebox.askyesno("Unsaved changes", "Discard unsaved changes?")
        return True

    # ---------------- Mode / parsing ----------------

    def on_mode_change(self):
        self.refresh_stats()
        if self.delim_mode.get() and self.auto_remove.get():
            self.normalize()

    def get_entries_and_dups(self):
        raw = self.get_text()
        delimiter = self.delim_var.get()
        entries = parse_entries(raw, delimiter, strip_items=self.strip_items.get())
        dup_idxs = find_duplicates(entries, case_insensitive=self.case_insensitive.get())
        return entries, dup_idxs

    def normalize(self):
        if not self.delim_mode.get():
            self.set_status("Run mode delimiter before normalizing.")
            return

        delimiter = self.delim_var.get()
        raw = self.get_text()

        insert_index = self.text.index("insert")
        try:
            offset = int(self.text.count("1.0", insert_index, "chars")[0])
        except Exception:
            offset = None

        entries = parse_entries(raw, delimiter, strip_items=self.strip_items.get())
        unique, removed = dedupe_preserve_order(entries, case_insensitive=self.case_insensitive.get())
        new_raw = join_entries(unique, delimiter)

        if new_raw != raw:
            self.set_text(new_raw)
            if offset is not None:
                end_offset = len(new_raw)
                use = min(offset, end_offset)
                self.text.mark_set("insert", f"1.0+{use}c")

        self.set_status(f"⚔ Normalized: removed {removed} duplicates" if removed else "⚔ Normalized: no duplicates found")
        self.refresh_stats()

    def sort_unique(self):
        if not self.delim_mode.get():
            self.set_status("Run mode delimiter before sorting.")
            return
        delimiter = self.delim_var.get()
        raw = self.get_text()
        entries = parse_entries(raw, delimiter, strip_items=self.strip_items.get())
        unique, _ = dedupe_preserve_order(entries, case_insensitive=self.case_insensitive.get())

        if self.case_insensitive.get():
            unique_sorted = sorted(unique, key=lambda s: s.casefold())
        else:
            unique_sorted = sorted(unique)

        self.set_text(join_entries(unique_sorted, delimiter))
        self.set_status("Sorted unique entries.")
        self.refresh_stats()

    def copy_unique_newlines(self):
        delimiter = self.delim_var.get()
        raw = self.get_text()
        entries = parse_entries(raw, delimiter, strip_items=self.strip_items.get())
        unique, _ = dedupe_preserve_order(entries, case_insensitive=self.case_insensitive.get())
        data = "\n".join(unique)

        self.root.clipboard_clear()
        self.root.clipboard_append(data)
        self.set_status(f"Copied {len(unique)} unique entries (newline-separated).")

    # ---------------- Text changed handling ----------------

    def on_text_modified(self, _evt=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        self._mark_dirty(True)
        self._schedule_refresh()

    def _schedule_refresh(self):
        if self._debounce_job is not None:
            self.root.after_cancel(self._debounce_job)
        self._debounce_job = self.root.after(220, self.on_debounced_change)

    def on_debounced_change(self):
        self._debounce_job = None
        self.refresh_stats()

        if self.delim_mode.get() and self.auto_remove.get():
            _, dup_idxs = self.get_entries_and_dups()
            if dup_idxs:
                self.normalize()

    def refresh_stats(self):
        if not self.delim_mode.get():
            self.stats_lbl.config(text="Mode: Normal\n(Delimiter rules disabled)")
            self.dup_list.delete(0, tk.END)
            return

        entries, dup_idxs = self.get_entries_and_dups()
        total = len(entries)
        dups = len(dup_idxs)
        unique = total - dups

        self.stats_lbl.config(
            text=f"Mode: Delimiter\n"
                 f"Total entries: {total}\n"
                 f"Unique: {unique}\n"
                 f"Duplicates: {dups}"
        )

        self.dup_list.delete(0, tk.END)
        if dups == 0:
            self.dup_list.insert(tk.END, "(none)")
        else:
            for i in dup_idxs[:500]:
                self.dup_list.insert(tk.END, f"[{i}] {entries[i]}")

    # ---------------- Utilities ----------------

    def get_text(self):
        return self.text.get("1.0", "end-1c")

    def set_text(self, s: str, *, modified=True):
        self.text.delete("1.0", tk.END)
        self.text.insert("1.0", s)
        self.text.edit_modified(False)
        self._mark_dirty(modified)
        self.refresh_stats()
        self._schedule_refresh()

    def _mark_dirty(self, modified):
        self._dirty = modified
        name = basename(self.filepath) if self.filepath else "Untitled"
        self.document_label.set(f"{name} *" if modified else name)

    def set_status(self, msg: str):
        self.write_terminal(msg)


def main():
    root = tk.Tk()
    try:
        root.call("tk", "scaling", 1.1)
    except Exception:
        pass
    EditorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
