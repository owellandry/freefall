"""Interactive launcher. Desktop tasks retain the normal terminal consent flow."""

from __future__ import annotations

import os
import queue
import threading

from .config import Config, ConfigError
from .providers.base import ProviderError
from .providers.opencode_text import DEFAULT_GO, ask

GO = "OpenCode Go · Texto"
PREVIEW = "Escritorio · Vista previa"
LIVE = "Escritorio · Control"


def desktop_args(mode, provider, text):
    from .cli import build_parser
    from .providers import spec_problem
    from .safety.egress import require_qualified_routes

    if mode not in (PREVIEW, LIVE) or not text.strip():
        raise ConfigError("Escribe una tarea.")
    require_qualified_routes(provider)
    if problem := spec_problem(provider):
        raise ConfigError(problem)
    return build_parser().parse_args(
        [
            "run",
            "--provider",
            provider,
            "--decider",
            "local",
            "--live" if mode == LIVE else "--dry-run",
            "--text=" + text,
        ]
    )


def launch(args):
    try:
        import tkinter as tk
        from tkinter import ttk
        from tkinter.scrolledtext import ScrolledText
    except ImportError:
        raise ConfigError("Instala Tcl/Tk desde el instalador de Python para abrir Freefall.") from None
    try:
        root = tk.Tk()
    except tk.TclError:
        raise ConfigError("Freefall necesita una sesión gráfica interactiva.") from None

    root.title("Freefall")
    root.geometry("690x560")
    root.minsize(540, 450)
    box = ttk.Frame(root, padding=22)
    box.pack(fill="both", expand=True)
    box.columnconfigure(0, weight=1)
    box.rowconfigure(4, weight=1)
    ttk.Label(box, text="Freefall", font=("Segoe UI", 21, "bold")).grid(row=0, sticky="w")
    mode = ttk.Combobox(box, values=(GO, PREVIEW, LIVE), state="readonly")
    mode.current(0)
    mode.grid(row=1, sticky="ew", pady=10)
    provider = ttk.Entry(box)
    provider.grid(row=2, sticky="ew")
    hint = ttk.Label(box, wraplength=480)
    hint.grid(row=3, sticky="w", pady=10)
    output = ScrolledText(box, wrap="word", height=6, state="disabled", font=("Segoe UI", 11))
    output.grid(row=4, sticky="nsew")
    prompt = tk.Text(box, height=4, wrap="word", font=("Segoe UI", 11))
    prompt.grid(row=5, sticky="ew", pady=12)
    results = queue.Queue()
    models = {True: DEFAULT_GO, False: ""}
    current_go = True

    def log(message):
        output.configure(state="normal")
        output.insert("end", message + "\n\n")
        output.configure(state="disabled")
        output.see("end")

    def select(event=None):
        nonlocal current_go
        if event:
            models[current_go] = provider.get()
        current_go = mode.get() == GO
        provider.delete(0, "end")
        provider.insert(0, models[current_go])
        if current_go:
            hint.configure(text="Cada consulta envía solo tu texto a Go y consume cuota. No controla el escritorio.")
            send.configure(text="Enviar a Go")
        else:
            hint.configure(
                text="Indica otro proveedor visual (proveedor:modelo). Puede recibir capturas. "
                "Confirma los permisos en PowerShell. OpenCode Go aún no admite este modo."
            )
            send.configure(text="Ejecutar en PowerShell" if mode.get() == LIVE else "Previsualizar en PowerShell")

    def question(spec, text):
        try:
            results.put(ask(spec, text, "go", Config()))
        except (ProviderError, ConfigError) as exc:
            results.put(str(exc))
        except Exception:
            results.put("No se pudo completar la consulta.")

    def poll():
        try:
            log(results.get_nowait())
        except queue.Empty:
            root.after(100, poll)
            return
        send.configure(state="normal")
        mode.configure(state="readonly")
        provider.configure(state="normal")

    def submit():
        text = prompt.get("1.0", "end").strip()
        spec = provider.get().strip()
        if not text:
            prompt.focus_set()
            return
        if current_go:
            if not spec.startswith("opencode-go:"):
                log("Usa opencode-go:<modelo>.")
                return
            if not os.getenv("OPENCODE_GO_API_KEY"):
                log("Configura OPENCODE_GO_API_KEY en .env y vuelve a abrir Freefall.")
                return
            log("Tú · " + text)
            prompt.delete("1.0", "end")
            for widget in (mode, provider, send):
                widget.configure(state="disabled")
            threading.Thread(target=question, args=(spec, text), daemon=True).start()
            root.after(100, poll)
            return
        try:
            run = desktop_args(mode.get(), spec, text)
            root.withdraw()
            root.update_idletasks()
            code = run.func(run)
            log("Tarea finalizada." if code == 0 else "Revisa el resultado en PowerShell.")
        except (ConfigError, ProviderError, ValueError) as exc:
            log(str(exc))
        finally:
            root.deiconify()

    send = ttk.Button(box, command=submit)
    send.grid(row=6, sticky="e")
    mode.bind("<<ComboboxSelected>>", select)
    select()
    prompt.focus_set()
    root.mainloop()
    return 0
