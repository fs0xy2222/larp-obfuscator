import ast
import base64
import colorsys
import os
import random
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext
import warnings
import zlib

try:
  from PIL import Image, ImageTk
  HAS_PIL = True
except ImportError:
  HAS_PIL = False

ENCODE_MODES = [
    "Base64",
    "Base32",
    "Base85",
    "Hex",
    "XOR + Base64",
    "Zlib + Base64",
    "Zlib + XOR + Base64",
    "Concat + Base64",
]


class FunctionCollector(ast.NodeVisitor):

  def __init__(self, reserved_names):
    self.reserved_names = set(reserved_names)
    self.non_renameable = set()
    self.defined_functions = set()
    self.assigned_names = set()

  def visit_Import(self, node):
    for alias in node.names:
      bound_name = alias.asname if alias.asname else alias.name.split(".")[0]
      self.reserved_names.add(bound_name)

  def visit_ImportFrom(self, node):
    for alias in node.names:
      bound_name = alias.asname if alias.asname else alias.name
      self.reserved_names.add(bound_name)

  def visit_Global(self, node):
    self.non_renameable.update(node.names)

  def visit_Nonlocal(self, node):
    self.non_renameable.update(node.names)

  def visit_ClassDef(self, node):
    self.non_renameable.add(node.name)
    for item in node.body:
      if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
        self.non_renameable.add(item.name)
    self.generic_visit(node)

  def visit_FunctionDef(self, node):
    self.defined_functions.add(node.name)
    for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
      self.assigned_names.add(arg.arg)
    if node.args.vararg:
      self.assigned_names.add(node.args.vararg.arg)
    if node.args.kwarg:
      self.assigned_names.add(node.args.kwarg.arg)
    self.generic_visit(node)

  def visit_AsyncFunctionDef(self, node):
    self.visit_FunctionDef(node)

  def visit_Name(self, node):
    if isinstance(node.ctx, ast.Store):
      self.assigned_names.add(node.id)
    self.generic_visit(node)

  def visit_Attribute(self, node):
    self.non_renameable.add(node.attr)
    self.generic_visit(node)


class PythonObfuscator(ast.NodeTransformer):

  def __init__(
      self,
      rename_vars=True,
      encode_mode="Base64",
      non_renameable=None,
  ):
    self.rename_vars = rename_vars
    self.encode_mode = encode_mode if encode_mode in ENCODE_MODES else "None"
    self.in_joined_str = False
    self.name_map = {}
    self.non_renameable = set(non_renameable or ())
    self.reserved_names = set(dir(__builtins__)) | {
        "self",
        "cls",
        "__init__",
        "__name__",
        "__main__",
        "__file__",
        "__doc__",
        "__package__",
        "__spec__",
        "args",
        "kwargs",
    }

  def _generate_random_name(self, length=12):
    chars = ["O", "0", "I", "l", "_"]
    first_char = random.choice(["O", "I", "l", "_"])
    while True:
      name = first_char + "".join(random.choices(chars, k=length - 1))
      if (
          name not in self.name_map.values()
          and name not in self.reserved_names
          and name not in self.non_renameable
      ):
        return name

  def _get_mapped_name(self, original_name):
    if (
        original_name in self.reserved_names
        or original_name in self.non_renameable
        or original_name.startswith("__")
    ):
      return original_name
    if original_name not in self.name_map:
      self.name_map[original_name] = self._generate_random_name()
    return self.name_map[original_name]

  def _build_decode_expr(self, text: str):
    raw = text.encode("utf-8")
    mode = self.encode_mode

    if mode == "Base64":
      encoded = base64.b64encode(raw).decode("ascii")
      expr = f"__import__('base64').b64decode({encoded!r}).decode('utf-8')"

    elif mode == "Base32":
      encoded = base64.b32encode(raw).decode("ascii")
      expr = f"__import__('base64').b32decode({encoded!r}).decode('utf-8')"

    elif mode == "Base85":
      encoded = base64.b85encode(raw).decode("ascii")
      expr = f"__import__('base64').b85decode({encoded!r}).decode('utf-8')"

    elif mode == "Hex":
      encoded = raw.hex()
      expr = f"bytes.fromhex({encoded!r}).decode('utf-8')"

    elif mode == "XOR + Base64":
      key_len = random.randint(4, 10)
      key = [random.randint(1, 254) for _ in range(key_len)]
      xored = bytes(b ^ key[i % key_len] for i, b in enumerate(raw))
      encoded = base64.b64encode(xored).decode("ascii")
      expr = (
          f"bytes(b ^ {key!r}[i % {key_len}] for i, b in"
          f" enumerate(__import__('base64').b64decode({encoded!r}))).decode('utf-8')"
      )

    elif mode == "Zlib + Base64":
      compressed = zlib.compress(raw, level=9)
      encoded = base64.b64encode(compressed).decode("ascii")
      expr = (
          f"__import__('zlib').decompress(__import__('base64').b64decode({encoded!r})).decode('utf-8')"
      )

    elif mode == "Zlib + XOR + Base64":
      compressed = zlib.compress(raw, level=9)
      key_len = random.randint(4, 10)
      key = [random.randint(1, 254) for _ in range(key_len)]
      xored = bytes(b ^ key[i % key_len] for i, b in enumerate(compressed))
      encoded = base64.b64encode(xored).decode("ascii")
      expr = (
          f"__import__('zlib').decompress(bytes(b ^ {key!r}[i % {key_len}] for"
          f" i, b in"
          f" enumerate(__import__('base64').b64decode({encoded!r})))).decode('utf-8')"
      )

    elif mode == "Concat + Base64":
      if len(text) == 0:
        return None
      parts = []
      idx = 0
      n = len(text)
      while idx < n:
        step = random.randint(1, max(1, min(4, n - idx)))
        chunk_bytes = text[idx : idx + step].encode("utf-8")
        enc = base64.b64encode(chunk_bytes).decode("ascii")
        parts.append(f"__import__('base64').b64decode({enc!r}).decode('utf-8')")
        idx += step
      expr = " + ".join(parts)

    else:
      return None

    return ast.parse(expr, mode="eval").body

  def visit_FunctionDef(self, node):
    if self.rename_vars:
      node.name = self._get_mapped_name(node.name)
      for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
        arg.arg = self._get_mapped_name(arg.arg)
      if node.args.vararg:
        node.args.vararg.arg = self._get_mapped_name(node.args.vararg.arg)
      if node.args.kwarg:
        node.args.kwarg.arg = self._get_mapped_name(node.args.kwarg.arg)
    self.generic_visit(node)
    return node

  def visit_AsyncFunctionDef(self, node):
    return self.visit_FunctionDef(node)

  def visit_Name(self, node):
    if self.rename_vars and isinstance(node.ctx, (ast.Store, ast.Load, ast.Del)):
      if node.id in self.name_map or isinstance(node.ctx, ast.Store):
        node.id = self._get_mapped_name(node.id)
    return node

  def visit_JoinedStr(self, node):
    old_flag = self.in_joined_str
    self.in_joined_str = True
    self.generic_visit(node)
    self.in_joined_str = old_flag
    return node

  def visit_Constant(self, node):
    if (
        self.encode_mode != "None"
        and not self.in_joined_str
        and isinstance(node.value, str)
        and node.value != ""
    ):
      decoded = self._build_decode_expr(node.value)
      if decoded is not None:
        return decoded
    return node


def obfuscate_code(source_code, rename_vars=True, encode_mode="Base64"):
  try:
    with warnings.catch_warnings():
      warnings.simplefilter("ignore", SyntaxWarning)
      tree = ast.parse(source_code)

    base_reserved = set(dir(__builtins__)) | {
        "self",
        "cls",
        "__init__",
        "__name__",
        "__main__",
        "__file__",
        "__doc__",
        "__package__",
        "__spec__",
        "args",
        "kwargs",
    }
    collector = FunctionCollector(base_reserved)
    collector.visit(tree)

    obfuscator = PythonObfuscator(
        rename_vars=rename_vars,
        encode_mode=encode_mode,
        non_renameable=collector.non_renameable,
    )
    obfuscator.reserved_names |= collector.reserved_names

    if rename_vars:
      for fn_name in collector.defined_functions:
        obfuscator._get_mapped_name(fn_name)
      for var_name in collector.assigned_names:
        obfuscator._get_mapped_name(var_name)

    transformed_tree = obfuscator.visit(tree)
    ast.fix_missing_locations(transformed_tree)
    return ast.unparse(transformed_tree)
  except SyntaxError as e:
    raise ValueError(f"syntax error in input python code:\n{e}")
  except Exception as e:
    raise RuntimeError(f"error during processing:\n{e}")


class ObfuscatorApp:

  def __init__(self, root):
    self.root = root
    self.root.title("Larp Obfuscator")
    self.root.geometry("1080x660")

    self.bg_main = "#050408"
    self.bg_panel = "#0c0814"
    self.bg_editor = "#08050f"
    self.border_purple = "#4c1d95"
    self.purple_primary = "#9333ea"
    self.purple_hover = "#c084fc"
    self.purple_dark_btn = "#160d26"
    self.fg_main = "#f5f3ff"
    self.fg_muted = "#e9d5ff"
    self.fg_accent = "#c084fc"

    self._typing_job = None
    self._title_texts = ["LARP OBFUSCATOR","BEST OBFUSCATOR FOR LARPER","t.me/techlover2222"]
    self._text_idx = 0
    self._char_idx = 0
    self._phase = "typing"
    self._cursor_on = True
    self._hold_elapsed = 0

    self._rainbow_job = None
    self._rainbow_hue = 0.0

    self._tk_icon = None

    self.root.configure(bg=self.bg_main)
    self._setup_ui()
    self._setup_dropdown_border()
    self.load_static_icon("icon.png", size=46)
    self.start_title_writing_effect()
    self.start_header_rainbow(speed=0.01, delay=40)

  def _setup_dropdown_border(self):
    self._dropdown_border = tk.Toplevel(self.root)
    self._dropdown_border.withdraw()
    self._dropdown_border.overrideredirect(True)
    self._dropdown_frame = tk.Frame(self._dropdown_border, bg=self.fg_accent)
    self._dropdown_frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
    tk.Frame(self._dropdown_frame, bg=self.bg_panel).pack(
        fill=tk.BOTH, expand=True
    )

    menu = self.encode_menu["menu"]
    orig_post = menu.post
    orig_unpost = menu.unpost

    def _patched_post(x, y):
      orig_post(x, y)
      self._show_dropdown_border()

    def _patched_unpost():
      self._hide_dropdown_border()
      orig_unpost()

    menu.post = _patched_post
    menu.unpost = _patched_unpost

  def _show_dropdown_border(self, event=None):
    menu = self.encode_menu["menu"]
    menu.update_idletasks()
    x = menu.winfo_rootx() - 2
    y = menu.winfo_rooty() - 2
    w = menu.winfo_reqwidth() + 4
    h = menu.winfo_reqheight() + 4
    if w > 4 and h > 4:
      self._dropdown_border.geometry(f"{w}x{h}+{x}+{y}")
      self._dropdown_border.deiconify()
      self._dropdown_border.lift()

  def _hide_dropdown_border(self, event=None):
    if (
        hasattr(self, "_dropdown_border")
        and self._dropdown_border.winfo_exists()
    ):
      self._dropdown_border.withdraw()

  def _setup_ui(self):
    header_frame = tk.Frame(self.root, bg=self.bg_main)
    header_frame.pack(fill=tk.X, padx=16, pady=(12, 8))

    self.icon_label = tk.Label(header_frame, bg=self.bg_main)
    self.icon_label.pack(side=tk.LEFT, padx=(0, 8))

    self.header = tk.Label(
        header_frame,
        text="",
        font=("Segoe UI", 28, "bold"),
        bg=self.bg_main,
        fg=self.fg_accent,
    )
    self.header.pack(side=tk.LEFT)

    self.subtitle_label = tk.Label(
        header_frame,
        text="best obfuscator for larper",
        font=("Consolas", 9, "bold"),
        bg=self.bg_main,
        fg=self.fg_muted,
    )
    self.subtitle_label.pack(side=tk.RIGHT, pady=(6, 0))

    main_body = tk.Frame(self.root, bg=self.bg_main)
    main_body.pack(fill=tk.BOTH, expand=True, padx=16, pady=(2, 16))

    sidebar = tk.Frame(
        main_body,
        width=245,
        bg=self.bg_panel,
        highlightbackground=self.border_purple,
        highlightthickness=1,
        padx=14,
        pady=14,
    )
    sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 12))
    sidebar.pack_propagate(False)

    btn_style = {
        "font": ("Segoe UI", 10, "bold"),
        "bg": self.purple_primary,
        "fg": "#ffffff",
        "activebackground": self.purple_hover,
        "activeforeground": "#ffffff",
        "relief": tk.FLAT,
        "padx": 10,
        "pady": 8,
        "cursor": "hand2",
        "bd": 0,
    }

    self.rainbow_buttons = []
    button_specs = [
        ("open file(.py)", self.open_file),
        ("obfuscate", self.run_obfuscation),
        ("save output file", self.save_file),
    ]
    for btn_text, btn_cmd in button_specs:
      btn = tk.Button(
          sidebar,
          text=btn_text,
          command=btn_cmd,
          **btn_style,
      )
      btn.pack(fill=tk.X, pady=(0, 8))
      self.rainbow_buttons.append(btn)

    tk.Frame(sidebar, bg=self.border_purple, height=1).pack(
        fill=tk.X, pady=(6, 12)
    )

    self.var_rename = tk.BooleanVar(value=True)
    self.var_encode_mode = tk.StringVar(value="Base64")

    tk.Checkbutton(
        sidebar,
        text="rename vars/funcs",
        variable=self.var_rename,
        bg=self.bg_panel,
        fg=self.fg_main,
        selectcolor=self.bg_main,
        activebackground=self.bg_panel,
        activeforeground=self.fg_accent,
        font=("Segoe UI", 9),
    ).pack(anchor="w", pady=(0, 10))

    tk.Label(
        sidebar,
        text="encode mode:",
        font=("Segoe UI", 9, "bold"),
        bg=self.bg_panel,
        fg=self.fg_muted,
    ).pack(anchor="w", pady=(0, 4))

    self.encode_menu = tk.OptionMenu(sidebar, self.var_encode_mode, *ENCODE_MODES)
    self.encode_menu.config(
        font=("Consolas", 9, "bold"),
        bg=self.purple_dark_btn,
        fg=self.fg_main,
        activebackground="#2e1065",
        activeforeground=self.fg_accent,
        highlightbackground=self.border_purple,
        highlightcolor=self.border_purple,
        highlightthickness=2,
        relief=tk.FLAT,
        bd=0,
        cursor="hand2",
    )
    self.encode_menu["menu"].config(
        font=("Consolas", 9),
        bg=self.bg_panel,
        fg=self.fg_main,
        activebackground=self.purple_primary,
        activeforeground="#ffffff",
        bd=1,
        relief=tk.SOLID,
    )
    self.encode_menu.pack(fill=tk.X, pady=(0, 14))

    editor_frame = tk.Frame(main_body, bg=self.bg_main)
    editor_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    editor_frame.columnconfigure(0, weight=1)
    editor_frame.columnconfigure(1, weight=1)
    editor_frame.rowconfigure(1, weight=1)

    tk.Label(
        editor_frame,
        text="original source code:",
        font=("Segoe UI", 10, "bold"),
        bg=self.bg_main,
        fg=self.fg_muted,
    ).grid(row=0, column=0, sticky="w", pady=(0, 4))

    tk.Label(
        editor_frame,
        text="obfuscated code:",
        font=("Segoe UI", 10, "bold"),
        bg=self.bg_main,
        fg=self.fg_muted,
    ).grid(row=0, column=1, sticky="w", padx=(10, 0), pady=(0, 4))

    text_style = {
        "font": ("Consolas", 10),
        "bg": self.bg_editor,
        "fg": self.fg_main,
        "insertbackground": self.fg_accent,
        "selectbackground": "#6b21a8",
        "selectforeground": "#ffffff",
        "relief": tk.FLAT,
        "highlightbackground": self.border_purple,
        "highlightthickness": 1,
        "padx": 10,
        "pady": 10,
    }

    self.input_text = scrolledtext.ScrolledText(editor_frame, **text_style)
    self.input_text.grid(row=1, column=0, sticky="nsew", padx=(0, 5))

    self.output_text = scrolledtext.ScrolledText(editor_frame, **text_style)
    self.output_text.grid(row=1, column=1, sticky="nsew", padx=(5, 0))

    sample_code = (
        "import json\n"
        "import urllib.request\n\n"
        "def get_crypto_prices():\n"
        '    api_url = "https://api.coingecko.com/api/v3/simple/price?ids=monero,bitcoin,ethereum&vs_currencies=usd"\n'
        '    req = urllib.request.Request(api_url, headers={"User-Agent": "Mozilla/5.0"})\n'
        "    try:\n"
        "        with urllib.request.urlopen(req, timeout=8) as resp:\n"
        '            data = json.loads(resp.read().decode("utf-8"))\n'
        '            xmr = data["monero"]["usd"]\n'
        '            btc = data["bitcoin"]["usd"]\n'
        '            eth = data["ethereum"]["usd"]\n'
        '            print("Monero (XMR):", xmr, "USD")\n'
        '            print("Bitcoin (BTC):", btc, "USD")\n'
        '            print("Ethereum (ETH):", eth, "USD")\n'
        '            return {"xmr": xmr, "btc": btc, "eth": eth}\n'
        "    except Exception as err:\n"
        '        print("Failed to fetch prices:", err)\n'
        "        return None\n\n"
        'if __name__ == "__main__":\n'
        "    get_crypto_prices()\n"
    )
    self.input_text.insert(tk.END, sample_code)

  def load_static_icon(self, png_path="icon.png", size=46):
    if not HAS_PIL:
      return
    base_dir = os.path.dirname(os.path.abspath(__file__))
    full_path = (
        png_path if os.path.isabs(png_path) else os.path.join(base_dir, png_path)
    )
    if not os.path.exists(full_path):
      return

    try:
      img = Image.open(full_path).convert("RGBA")
      resized = img.resize((size, size), Image.Resampling.LANCZOS)
      self._tk_icon = ImageTk.PhotoImage(resized)
      self.icon_label.config(image=self._tk_icon)
    except Exception:
      pass

  def start_header_rainbow(self, speed=0.01, delay=40):
    if self._rainbow_job is not None:
      self.root.after_cancel(self._rainbow_job)
      self._rainbow_job = None

    self._rainbow_speed = speed
    self._rainbow_delay = delay
    self._tick_header_rainbow()

  def _tick_header_rainbow(self):
    if not self.root.winfo_exists():
      return
    r, g, b = colorsys.hsv_to_rgb(self._rainbow_hue, 0.85, 1.0)
    hex_color = f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"

    self.header.config(fg=hex_color)
    if hasattr(self, "subtitle_label") and self.subtitle_label.winfo_exists():
      sub_hue = (self._rainbow_hue + 0.25) % 1.0
      sr, sg, sb = colorsys.hsv_to_rgb(sub_hue, 0.8, 1.0)
      sub_hex = f"#{int(sr * 255):02x}{int(sg * 255):02x}{int(sb * 255):02x}"
      self.subtitle_label.config(fg=sub_hex)

    if hasattr(self, "encode_menu") and self.encode_menu.winfo_exists():
      self.encode_menu.config(
          highlightbackground=hex_color,
          highlightcolor=hex_color,
      )
    if hasattr(self, "_dropdown_frame") and self._dropdown_frame.winfo_exists():
      self._dropdown_frame.config(bg=hex_color)

    if hasattr(self, "xmr_box") and self.xmr_box.winfo_exists():
      xmr_hue = (self._rainbow_hue + 0.4) % 1.0
      xr, xg, xb = colorsys.hsv_to_rgb(xmr_hue, 0.85, 1.0)
      xmr_hex = f"#{int(xr * 255):02x}{int(xg * 255):02x}{int(xb * 255):02x}"
      self.xmr_box.config(
          highlightbackground=xmr_hex,
          highlightcolor=xmr_hex,
      )

    if hasattr(self, "rainbow_buttons"):
      for idx, btn in enumerate(self.rainbow_buttons):
        if btn.winfo_exists():
          btn_hue = (self._rainbow_hue + idx * 0.08) % 1.0
          br, bg, bb = colorsys.hsv_to_rgb(btn_hue, 0.72, 0.82)
          btn_hex = f"#{int(br * 255):02x}{int(bg * 255):02x}{int(bb * 255):02x}"
          btn.config(bg=btn_hex, activebackground=btn_hex)

    self._rainbow_hue = (self._rainbow_hue + self._rainbow_speed) % 1.0
    self._rainbow_job = self.root.after(
        self._rainbow_delay, self._tick_header_rainbow
    )

  def start_title_writing_effect(
      self, texts=None, type_delay=65, erase_delay=38, hold_time=5000
  ):
    if self._typing_job is not None:
      self.root.after_cancel(self._typing_job)
      self._typing_job = None

    self._title_texts = texts or ["LARP OBFUSCATOR","BEST OBFUSCATOR FOR LARPER","t.me/techlover2222"]
    self._text_idx = 0
    self._char_idx = 0
    self._type_delay = type_delay
    self._erase_delay = erase_delay
    self._hold_time = hold_time
    self._hold_elapsed = 0
    self._phase = "typing"
    self._cursor_on = True
    self.header.config(text="")

    self._tick_title_effect()

  def _tick_title_effect(self):
    current_target = self._title_texts[self._text_idx]
    cursor = "_" if self._cursor_on else " "

    if self._phase == "typing":
      self._char_idx += 1
      shown = current_target[: self._char_idx]
      self.header.config(text=f"{shown}_")

      if self._char_idx >= len(current_target):
        self._phase = "holding"
        self._hold_elapsed = 0
        self._typing_job = self.root.after(300, self._tick_title_effect)
      else:
        self._typing_job = self.root.after(
            self._type_delay, self._tick_title_effect
        )

    elif self._phase == "holding":
      step = 350
      self.header.config(text=f"{current_target}{cursor}")
      self._cursor_on = not self._cursor_on
      self._hold_elapsed += step

      if self._hold_elapsed >= self._hold_time:
        self._phase = "erasing"
        self._typing_job = self.root.after(
            self._erase_delay, self._tick_title_effect
        )
      else:
        self._typing_job = self.root.after(step, self._tick_title_effect)

    elif self._phase == "erasing":
      self._char_idx -= 1
      shown = current_target[: max(0, self._char_idx)]
      self.header.config(text=f"{shown}_")

      if self._char_idx <= 0:
        self._text_idx = (self._text_idx + 1) % len(self._title_texts)
        self._phase = "typing"
        self._typing_job = self.root.after(240, self._tick_title_effect)
      else:
        self._typing_job = self.root.after(
            self._erase_delay, self._tick_title_effect
        )

  def open_file(self):
    file_path = filedialog.askopenfilename(
        filetypes=[("Python Files", "*.py"), ("All Files", "*.*")]
    )
    if file_path:
      try:
        with open(file_path, "r", encoding="utf-8") as f:
          content = f.read()
        self.input_text.delete("1.0", tk.END)
        self.input_text.insert(tk.END, content)
      except Exception as e:
        messagebox.showerror("open error", f"unable to read file:\n{e}")

  def run_obfuscation(self):
    raw_code = self.input_text.get("1.0", tk.END).strip()
    if not raw_code:
      messagebox.showwarning(
          "error", "please enter code or open a .py file"
      )
      return

    try:
      result = obfuscate_code(
          raw_code,
          rename_vars=self.var_rename.get(),
          encode_mode=self.var_encode_mode.get(),
      )
      self.output_text.delete("1.0", tk.END)
      self.output_text.insert(tk.END, result)
    except Exception as e:
      messagebox.showerror("error", str(e))

  def save_file(self):
    obfuscated_code = self.output_text.get("1.0", tk.END).strip()
    if not obfuscated_code:
      messagebox.showwarning("error", "no obfuscated code found to save")
      return

    file_path = filedialog.asksaveasfilename(
        defaultextension=".py",
        filetypes=[("Python Files", "*.py")],
        initialfile="obfuscated_output.py",
    )
    if file_path:
      try:
        with open(file_path, "w", encoding="utf-8") as f:
          f.write(obfuscated_code)
        messagebox.showinfo("success", f"saved file to:\n{file_path}")
      except Exception as e:
        messagebox.showerror("save error", f"unable to save file:\n{e}")


if __name__ == "__main__":
  root = tk.Tk()
  app = ObfuscatorApp(root)
  root.mainloop()
