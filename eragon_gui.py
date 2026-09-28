#!/usr/bin/env python3
"""
Eragon (2006) Asset Extractor - GUI.

Features:
  * "Вся игра" - pick the game root folder, pick an output folder, export
    every resource while mirroring the in-game directory tree.
  * "Выбрать файлы" - mass-select .wad/.pcw/.seg/.bnk/... files & folders.
  * Drag & drop files/folders onto the window.
  * "Выходная папка" - choose the Output directory (default ./Output).
  * Live log panel (progress, current file, queue, final summary).

Output layout preserves the game's folder names:
    Output/<game-root-folder>/<in-game sub-path>/<resource subfolders>
"""

import os
import queue
import sys
import threading

import numpy as np  # noqa: F401 (imported by processor)


class GuiApp:
    def __init__(self, processor):
        self.proc = processor
        self.out_dir = os.path.abspath(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Output'))
        self.game_root = None
        self.png_preview = True
        self._busy = False
        self._msg_q = queue.Queue()

        self._build_ui()

        # start periodic queue polling
        self.root.after(100, self._poll_queue)

    # ------------------------------------------------------------- UI build
    def _build_ui(self):
        try:
            from tkinterdnd2 import DND_FILES, TkinterDnD
            self.root = TkinterDnD.Tk()
            self._dnd = True
        except Exception:
            import tkinter as tk
            self.root = tk.Tk()
            self._dnd = False
        self.root.title("Eragon (2006) Asset Extractor")
        self.root.geometry("780x560")

        import tkinter as tk
        from tkinter import filedialog, scrolledtext, ttk

        self.tk = tk
        top = tk.Frame(self.root, padx=10, pady=10)
        top.pack(fill='x')

        btn_frame = tk.Frame(top)
        btn_frame.pack(fill='x')

        self.btn_whole = tk.Button(
            btn_frame, text="Вся игра", command=self._on_whole_game,
            padx=12, pady=6, font=("Segoe UI", 10, "bold"))
        self.btn_whole.pack(side='left')

        self.btn_files = tk.Button(
            btn_frame, text="Выбрать файлы", command=self._on_pick_files,
            padx=12, pady=6)
        self.btn_files.pack(side='left', padx=(8, 0))

        self.btn_clear = tk.Button(
            btn_frame, text="Очистить журнал", command=self._on_clear,
            padx=8, pady=6)
        self.btn_clear.pack(side='left', padx=(8, 0))

        self.btn_cancel = tk.Button(
            btn_frame, text="Отмена", command=self._on_cancel,
            padx=8, pady=6, state='disabled')
        self.btn_cancel.pack(side='right')

        out_frame = tk.Frame(top)
        out_frame.pack(fill='x', pady=(10, 0))

        tk.Label(out_frame, text="Выходная папка:").pack(side='left')
        self.out_var = tk.StringVar(value=self.out_dir)
        self.out_entry = tk.Entry(
            out_frame, textvariable=self.out_var, state='readonly')
        self.out_entry.pack(side='left', fill='x', expand=True, padx=6)
        self.btn_out = tk.Button(
            out_frame, text="…", command=self._on_out_dir, width=3)
        self.btn_out.pack(side='left')

        opt_frame = tk.Frame(top)
        opt_frame.pack(fill='x', pady=(8, 0))
        self.png_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opt_frame, text="Создавать PNG-превью текстур",
            variable=self.png_var).pack(side='left')

        # drop / file list area
        self.file_list_var = tk.StringVar(value="Перетащите файлы сюда "
                                                "или нажмите «Выбрать файлы»")
        self.drop_box = tk.Label(
            self.root, textvariable=self.file_list_var, relief='groove',
            bd=2, height=4, anchor='nw', justify='left', padx=8, pady=8,
            bg="#f4f7fa", fg="#333333")
        self.drop_box.pack(fill='x', padx=10, pady=(0, 10))
        if self._dnd:
            self.drop_box.drop_target_register(DND_FILES)
            self.drop_box.dnd_bind('<<Drop>>', self._on_drop)

        # progress + log
        self.progress = ttk.Progressbar(self.root, mode='determinate')
        self.progress.pack(fill='x', padx=10)
        self.status_var = tk.StringVar(value="Готово.")
        tk.Label(self.root, textvariable=self.status_var,
                 anchor='w', padx=10).pack(fill='x')
        self.log = scrolledtext.ScrolledText(
            self.root, state='disabled', height=14, wrap='word',
            font=("Consolas", 9))
        self.log.pack(fill='both', expand=True, padx=10, pady=8)

    def _log(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', text + "\n")
        self.log.see('end')
        self.log.configure(state='disabled')

    # ------------------------------------------------------------ handlers
    def _on_out_dir(self):
        d = self.tk.filedialog.askdirectory(initialdir=self.out_dir,
                                            title="Выберите выходную папку")
        if d:
            self.out_var.set(os.path.abspath(d))
            self._log(f"Выходная папка: {d}")

    def _on_clear(self):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')

    def _on_cancel(self):
        self._cancel_flag = True
        self._log("Запрошена отмена...")

    def _on_whole_game(self):
        if self._busy:
            return
        d = self.tk.filedialog.askdirectory(title="Выберите папку игры "
                                                  "(где лежат wad, worlds, audio...)")
        if not d:
            return
        self.out_dir = self.tk.filedialog.askdirectory(
            initialdir=self.out_dir,
            title="Выберите выходную папку (Output)")
        if not self.out_dir:
            return
        self.out_var.set(os.path.abspath(self.out_dir))
        files = self.proc.build_game_file_list(d)
        self._log(f"Найдено файлов для экспорта: {len(files)}")
        self._run(files, game_root=d)

    def _on_pick_files(self):
        if self._busy:
            return
        files = self.tk.filedialog.askopenfilenames(
            title="Выберите файлы игры",
            filetypes=[("Ресурсы Eragon",
                        "*.wad *.pcw *.seg *.bnk *.brx *.bsx *.bsh *.ply "
                        "*.bik *.bmp *.png *.ico")])
        if not files:
            return
        self._log(f"Выбрано файлов: {len(files)}")
        self._run(files)

    def _on_drop(self, event):
        if self._busy:
            return
        paths = self.root.tk.splitlist(event.data)
        files = []
        for p in paths:
            if os.path.isdir(p):
                files.extend(self.proc.build_game_file_list(p))
            elif os.path.isfile(p):
                files.append(p)
        self._log(f"Добавлено файлов: {len(files)}")
        self._run(files)

    # --------------------------------------------------------------- runner
    def _run(self, files, game_root=None):
        if not files:
            self._log("Нет файлов для обработки.")
            return
        self._busy = True
        self._cancel_flag = False
        self.game_root = game_root
        self.btn_whole.configure(state='disabled')
        self.btn_files.configure(state='disabled')
        self.btn_cancel.configure(state='normal')
        self.progress.configure(maximum=len(files), value=0)
        self.file_list_var.set(f"{len(files)} файл(ов) в очереди")
        worker = threading.Thread(target=self._worker, args=(list(files),),
                                  daemon=True)
        worker.start()

    def _worker(self, files):
        n = len(files)
        self._msg_q.put(("queue_len", n))
        done = 0
        glog = lambda m: self._msg_q.put(("log", m))
        for i, fp in enumerate(files):
            if getattr(self, '_cancel_flag', False):
                self._msg_q.put(("log", "  *** Отменено пользователем ***"))
                break
            self._msg_q.put(("status",
                             f"[{i + 1}/{n}] {os.path.basename(fp)}"))
            self.proc.process_file(
                fp, self.out_dir, game_root=self.game_root,
                png=self.png_var.get(), log=glog)
            done = i + 1
            self._msg_q.put(("progress", done))
        self._msg_q.put(("log", f"  Готово: обработано {done}/{n} файл(ов)."))
        self._msg_q.put(("finished", done))

    # ------------------------------------------------------------- UI pump
    def _poll_queue(self):
        try:
            while True:
                msg = self._msg_q.get_nowait()
                kind = msg[0]
                if kind == "queue_len":
                    self._log(f"В очереди: {msg[1]} файл(ов)")
                elif kind == "status":
                    self.status_var.set(msg[1])
                elif kind == "log":
                    self._log(msg[1])
                elif kind == "progress":
                    self.progress.configure(value=msg[1])
                elif kind == "finished":
                    done = msg[1]
                    self.progress.configure(value=done)
                    self.status_var.set(f"Завершено. Обработано {done} файл(ов).")
                    self._log("=== ФИНАЛ: экспорт завершён ===")
                    self._finish_busy()
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _finish_busy(self):
        self._busy = False
        self.btn_whole.configure(state='normal')
        self.btn_files.configure(state='normal')
        self.btn_cancel.configure(state='disabled')
        self.file_list_var.set("Перетащите файлы сюда или нажмите "
                               "«Выбрать файлы»")

    def run(self):
        self.root.mainloop()


def main():
    import eragon_processor as proc
    app = GuiApp(proc)
    app.run()


if __name__ == "__main__":
    main()
