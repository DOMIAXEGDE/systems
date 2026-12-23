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

Run:
  python delimited_text_editor_samurai.py
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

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
        self.root.minsize(980, 600)
        self.root.configure(bg=INK)

        self.filepath = None
        self._programmatic_change = False
        self._debounce_job = None

        # ====== TTK styling ======
        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass

        self.style.configure(".", font=FONT_UI, background=IRON, foreground=BONE)
        self.style.configure("TFrame", background=INK)
        self.style.configure("TLabel", background=INK, foreground=BONE)
        self.style.configure("Header.TLabel", background="", foreground=BONE, font=FONT_HEAD)
        self.style.configure("Muted.TLabel", background="", foreground=MUTED)

        self.style.configure("TButton", padding=(10, 6), background=IRON, foreground=BONE, borderwidth=1)
        self.style.map("TButton",
                       background=[("active", STEEL), ("pressed", STEEL)],
                       foreground=[("active", BONE)])

        self.style.configure("Accent.TButton", padding=(10, 6), background=CRIMSON, foreground=BONE, borderwidth=1)
        self.style.map("Accent.TButton",
                       background=[("active", "#991b1b"), ("pressed", "#7f1d1d")])

        self.style.configure("TCheckbutton", background=INK, foreground=BONE)
        self.style.map("TCheckbutton", foreground=[("active", BONE)])

        self.style.configure("TEntry", fieldbackground=IRON, foreground=BONE)
        self.style.configure("TPanedwindow", background=INK)
        self.style.configure("TScrollbar", background=IRON, troughcolor=STEEL, arrowcolor=BONE)

        # ====== Header Banner (Canvas pattern + overlay controls) ======
        self.header = tk.Canvas(root, height=96, bg=IRON, highlightthickness=0)
        self.header.pack(fill="x", side="top")
        self.header.bind("<Configure>", self._redraw_header)

        # Controls sit on top of header canvas
        self.controls = ttk.Frame(root, padding=(12, 10, 12, 6))
        # Use place to overlay on the banner
        self.controls.place(x=0, y=0, relwidth=1.0, height=96)

        # ===== Top controls =====
        self.delim_mode = tk.BooleanVar(value=True)
        self.auto_remove = tk.BooleanVar(value=True)
        self.strip_items = tk.BooleanVar(value=True)
        self.case_insensitive = tk.BooleanVar(value=False)

        left_controls = ttk.Frame(self.controls)
        left_controls.pack(side="left", fill="x", expand=True)

        title = ttk.Label(left_controls, text="侍  Unique Delimited Editor", style="Header.TLabel")
        title.grid(row=0, column=0, sticky="w")

        subtitle = ttk.Label(left_controls, text="— delimiter discipline, no duplicates, forged like a blade", style="Muted.TLabel")
        subtitle.grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Switch row
        row = ttk.Frame(self.controls)
        row.pack(side="right", fill="x")

        ttk.Checkbutton(row, text="Delimiter mode", variable=self.delim_mode, command=self.on_mode_change).grid(row=0, column=0, padx=(0, 10), sticky="w")

        ttk.Label(row, text="Delimiter:", style="Muted.TLabel").grid(row=0, column=1, padx=(0, 6))
        self.delim_var = tk.StringVar(value=DEFAULT_DELIMITER)
        self.delim_entry = ttk.Entry(row, textvariable=self.delim_var, width=18)
        self.delim_entry.grid(row=0, column=2, padx=(0, 10))

        ttk.Checkbutton(row, text="Trim", variable=self.strip_items, command=self.refresh_stats).grid(row=0, column=3, padx=(0, 10))
        ttk.Checkbutton(row, text="Case-insensitive", variable=self.case_insensitive, command=self.refresh_stats).grid(row=0, column=4, padx=(0, 10))
        ttk.Checkbutton(row, text="Auto-remove", variable=self.auto_remove, command=self.refresh_stats).grid(row=0, column=5, padx=(0, 10))

        # Buttons
        ttk.Button(row, text="New", command=self.new_file).grid(row=1, column=0, pady=(8, 0), sticky="we")
        ttk.Button(row, text="Open", command=self.open_file).grid(row=1, column=1, pady=(8, 0), sticky="we")
        ttk.Button(row, text="Normalize ⚔", style="Accent.TButton", command=self.normalize).grid(row=1, column=2, pady=(8, 0), sticky="we")
        ttk.Button(row, text="Save", command=self.save).grid(row=1, column=3, pady=(8, 0), sticky="we")

        # Expand columns a bit
        for c in range(6):
            row.grid_columnconfigure(c, weight=0)
        for c in range(0, 4):
            row.grid_columnconfigure(c, weight=1)

        # ===== Main body =====
        body = ttk.Frame(root, padding=(12, 10, 12, 10))
        body.pack(fill="both", expand=True)

        # Katana separator under header
        sep = tk.Canvas(body, height=10, bg=INK, highlightthickness=0)
        sep.pack(fill="x", side="top")
        self._draw_body_sep(sep)
        sep.bind("<Configure>", lambda e: self._draw_body_sep(sep))

        main = ttk.PanedWindow(body, orient="horizontal")
        main.pack(fill="both", expand=True)

        # Left: editor with a subtle framed look
        left = ttk.Frame(main)
        main.add(left, weight=4)

        editor_frame = tk.Frame(left, bg=EDGE, bd=0, highlightthickness=0)
        editor_frame.pack(fill="both", expand=True)

        inner = tk.Frame(editor_frame, bg=IRON, padx=2, pady=2)
        inner.pack(fill="both", expand=True)

        self.text = tk.Text(
            inner,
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

        # Right: stats + duplicates panel with patterned cap
        right = ttk.Frame(main)
        main.add(right, weight=1)

        cap = tk.Canvas(right, height=56, bg=IRON, highlightthickness=0)
        cap.pack(fill="x", side="top")
        cap.bind("<Configure>", self._redraw_right_cap)

        panel = tk.Frame(right, bg=EDGE, bd=0)
        panel.pack(fill="both", expand=True)

        panel_inner = tk.Frame(panel, bg=IRON, padx=10, pady=10)
        panel_inner.pack(fill="both", expand=True)

        hdr = tk.Label(panel_inner, text="Entries / Duplicates", bg=IRON, fg=GOLD, font=FONT_HEAD)
        hdr.pack(anchor="w", pady=(0, 8))

        self.stats_lbl = tk.Label(panel_inner, text="", bg=IRON, fg=BONE, justify="left", font=FONT_UI)
        self.stats_lbl.pack(anchor="w", fill="x", pady=(0, 10))

        tk.Label(panel_inner, text="Duplicate entries (by index):", bg=IRON, fg=MUTED, font=FONT_UI).pack(anchor="w")

        self.dup_list = tk.Listbox(
            panel_inner,
            height=12,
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

        ttk.Button(panel_inner, text="Copy unique (newline)", command=self.copy_unique_newlines).pack(fill="x")
        ttk.Button(panel_inner, text="Sort unique (A→Z)", command=self.sort_unique).pack(fill="x", pady=(6, 0))

        # ===== Status bar =====
        self.status_canvas = tk.Canvas(root, height=34, bg=IRON, highlightthickness=0)
        self.status_canvas.pack(fill="x", side="bottom")
        self.status_canvas.bind("<Configure>", self._redraw_status)

        self.status = tk.Label(root, text="Ready", bg=IRON, fg=BONE, anchor="w", padx=12, font=FONT_UI)
        self.status.place(x=0, rely=1.0, y=-34, relwidth=1.0, height=34)

        # Bind events
        self.text.bind("<<Modified>>", self.on_text_modified)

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

    # ---------------- Header / decorative drawing ----------------

    def _redraw_header(self, evt=None):
        w = self.header.winfo_width()
        h = self.header.winfo_height()
        self.header.delete("all")

        # Pattern base
        draw_asanoha(self.header, w, h, cell=40, line_color="#1f2a44", accent="#2b3b5f")

        # Katana edge under banner
        self.header.delete("edge")
        draw_katana_edge(self.header, w, h - 10, thickness=3)

        # Crimson corner lacquer blocks
        self.header.create_rectangle(0, 0, 10, h, fill=CRIMSON, width=0)
        self.header.create_rectangle(w - 10, 0, w, h, fill=CRIMSON, width=0)

        # Crest mon at left
        self.header.delete("crest")
        draw_mon_crest(self.header, x=46, y=h // 2, r=18)

        # Small gold ticks (like armor lacing)
        for x in range(90, min(w, 520), 22):
            self.header.create_line(x, h - 18, x + 10, h - 18, fill=GOLD, width=2)

        # Subtle vignette corners
        self.header.create_rectangle(0, 0, w, h, outline=EDGE, width=1)

    def _draw_body_sep(self, canvas: tk.Canvas):
        w = canvas.winfo_width()
        canvas.delete("all")
        draw_katana_edge(canvas, w, 3, thickness=2)

    def _redraw_right_cap(self, evt=None):
        w = evt.width if evt else self.root.winfo_width()
        h = 56
        c = evt.widget if evt else None
        if not c:
            return
        c.delete("all")
        # A small pattern strip + red lacquer band
        draw_asanoha(c, w, h, cell=28, line_color="#1f2a44", accent="#2b3b5f")
        c.create_rectangle(0, h - 10, w, h, fill=CRIMSON, width=0)
        c.create_line(0, h - 10, w, h - 10, fill=GOLD, width=1)
        c.create_text(12, 12, text="⚑", fill=GOLD, anchor="nw", font=("Segoe UI Symbol", 12))

    def _redraw_status(self, evt=None):
        w = self.status_canvas.winfo_width()
        h = self.status_canvas.winfo_height()
        self.status_canvas.delete("all")
        # Subtle pattern behind status
        draw_asanoha(self.status_canvas, w, h, cell=28, line_color="#1a243a", accent="#22304a")
        self.status_canvas.create_line(0, 0, w, 0, fill=EDGE, width=1)
        self.status_canvas.create_line(0, h - 1, w, h - 1, fill=GOLD, width=1)
        # left crimson notch
        self.status_canvas.create_rectangle(0, 0, 8, h, fill=CRIMSON, width=0)

    # ---------------- File ops ----------------

    def new_file(self):
        if not self.confirm_discard_changes():
            return
        self.filepath = None
        self.set_text("")
        self.set_status("New scroll forged.")

    def open_file(self):
        if not self.confirm_discard_changes():
            return
        path = filedialog.askopenfilename(
            title="Open",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = f.read()
            self.filepath = path
            self.set_text(data)
            self.set_status(f"Opened: {path}")
        except Exception as e:
            messagebox.showerror("Open failed", str(e))

    def save(self):
        if self.delim_mode.get():
            entries, dup_idxs = self.get_entries_and_dups()
            if dup_idxs and not self.auto_remove.get():
                messagebox.showwarning(
                    "Duplicates detected",
                    "Duplicate entries exist.\n\n"
                    "Use 'Normalize ⚔' or enable 'Auto-remove' before saving."
                )
                return
            if dup_idxs and self.auto_remove.get():
                self.normalize()

        if self.filepath is None:
            path = filedialog.asksaveasfilename(
                title="Save As",
                defaultextension=".txt",
                filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
            )
            if not path:
                return
            self.filepath = path

        try:
            data = self.text.get("1.0", "end-1c")
            with open(self.filepath, "w", encoding="utf-8") as f:
                f.write(data)
            self.text.edit_modified(False)
            self.set_status(f"Saved: {self.filepath}")
        except Exception as e:
            messagebox.showerror("Save failed", str(e))

    def confirm_discard_changes(self):
        if self.text.edit_modified():
            return messagebox.askyesno("Unsaved changes", "Discard unsaved changes?")
        return True

    # ---------------- Mode / parsing ----------------

    def on_mode_change(self):
        self.refresh_stats()
        if self.delim_mode.get() and self.auto_remove.get():
            self.normalize()

    def get_entries_and_dups(self):
        raw = self.text.get("1.0", "end-1c")
        delimiter = self.delim_var.get()
        entries = parse_entries(raw, delimiter, strip_items=self.strip_items.get())
        dup_idxs = find_duplicates(entries, case_insensitive=self.case_insensitive.get())
        return entries, dup_idxs

    def normalize(self):
        if not self.delim_mode.get():
            self.set_status("Normalize: enable Delimiter mode first.")
            return

        delimiter = self.delim_var.get()
        raw = self.text.get("1.0", "end-1c")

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
            self.set_status("Sort: enable Delimiter mode first.")
            return
        delimiter = self.delim_var.get()
        raw = self.text.get("1.0", "end-1c")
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
        raw = self.text.get("1.0", "end-1c")
        entries = parse_entries(raw, delimiter, strip_items=self.strip_items.get())
        unique, _ = dedupe_preserve_order(entries, case_insensitive=self.case_insensitive.get())
        data = "\n".join(unique)

        self.root.clipboard_clear()
        self.root.clipboard_append(data)
        self.set_status(f"Copied {len(unique)} unique entries (newline-separated).")

    # ---------------- Text changed handling ----------------

    def on_text_modified(self, _evt=None):
        if self._programmatic_change:
            self.text.edit_modified(False)
            return

        self.text.edit_modified(False)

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

    def set_text(self, s: str):
        self._programmatic_change = True
        try:
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", s)
            self.text.edit_modified(True)
        finally:
            self._programmatic_change = False

    def set_status(self, msg: str):
        self.status.config(text=msg)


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
