#!/usr/bin/env python3
"""Interactive viewer for Eragon WAD, PCW, SEG and common resource files."""
import os
import struct
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from eragon_3d_view import SoftwareRenderer
from eragon_resource_formats import (Model, bind_nm40_resources, dds_image,
                                     pcw_model, pcw_resources, wad_resources)


class ResourceViewer:
    def __init__(self, root):
        self.root = root
        self.root.title("Eragon Resource Viewer — 3D и анимации")
        self.root.geometry("1280x780")
        self.path = None
        self.data = b""
        self.resources = []
        self.models = {}
        self.current_model = None
        self.current_resource = None
        self.photo = None
        self.renderer = SoftwareRenderer()
        self.playing = False
        self.frame = -1
        self.drag = None
        self.render_generation = 0
        self.render_pending = False
        self._build_ui()
        if len(sys.argv) > 1:
            self.root.after(50, lambda: self.open_path(sys.argv[1]))

    def _build_ui(self):
        toolbar = ttk.Frame(self.root, padding=6)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Открыть ресурс…", command=self.choose_file).pack(side="left")
        ttk.Button(toolbar, text="Экспорт выбранного…", command=self.export_selected).pack(side="left", padx=6)
        self.file_var = tk.StringVar(value="Откройте WAD, PCW, SEG, DDS, изображение или текстовый ресурс")
        ttk.Label(toolbar, textvariable=self.file_var).pack(side="left", padx=12)

        panes = ttk.Panedwindow(self.root, orient="horizontal")
        panes.pack(fill="both", expand=True)
        left = ttk.Frame(panes, padding=(4, 0))
        right = ttk.Frame(panes)
        panes.add(left, weight=1)
        panes.add(right, weight=4)

        search_frame = ttk.Frame(left)
        search_frame.pack(fill="x", pady=4)
        ttk.Label(search_frame, text="Фильтр:").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.populate_tree())
        ttk.Entry(search_frame, textvariable=self.search_var).pack(side="left", fill="x", expand=True, padx=4)
        self.tree = ttk.Treeview(left, columns=("kind", "size"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Ресурс")
        self.tree.heading("kind", text="Тип")
        self.tree.heading("size", text="Размер")
        self.tree.column("#0", width=260)
        self.tree.column("kind", width=105)
        self.tree.column("size", width=85, anchor="e")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.nodes = {}

        self.notebook = ttk.Notebook(right)
        self.notebook.pack(fill="both", expand=True)
        self.view3d_tab = ttk.Frame(self.notebook)
        self.image_tab = ttk.Frame(self.notebook)
        self.text_tab = ttk.Frame(self.notebook)
        self.info_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.view3d_tab, text="3D / анимация")
        self.notebook.add(self.image_tab, text="Текстура")
        self.notebook.add(self.text_tab, text="Данные / hex")
        self.notebook.add(self.info_tab, text="Сведения")

        controls = ttk.Frame(self.view3d_tab, padding=4)
        controls.pack(fill="x")
        self.play_button = ttk.Button(controls, text="▶ Анимация", command=self.toggle_play, state="disabled")
        self.play_button.pack(side="left")
        ttk.Button(controls, text="Сбросить камеру", command=self.reset_camera).pack(side="left", padx=4)
        self.texture_var = tk.BooleanVar(value=True)
        self.wire_var = tk.BooleanVar(value=False)
        self.skeleton_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(controls, text="Текстуры", variable=self.texture_var,
                        command=self.render3d).pack(side="left", padx=4)
        ttk.Checkbutton(controls, text="Каркас", variable=self.wire_var,
                        command=self.render3d).pack(side="left", padx=4)
        ttk.Checkbutton(controls, text="Скелет", variable=self.skeleton_var,
                        command=self.render3d).pack(side="left", padx=4)
        self.frame_var = tk.IntVar(value=-1)
        self.frame_scale = ttk.Scale(controls, from_=-1, to=0, variable=self.frame_var,
                                     command=self.on_frame, length=170)
        self.frame_scale.pack(side="right", padx=6)
        self.frame_label = ttk.Label(controls, text="Исходная поза")
        self.frame_label.pack(side="right")
        self.canvas = tk.Canvas(self.view3d_tab, background="#191d24", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda event: (self.renderer.resize(event.width, event.height), self.render3d()))
        self.canvas.bind("<ButtonPress-1>", lambda event: setattr(self, "drag", (event.x, event.y)))
        self.canvas.bind("<B1-Motion>", self.rotate)
        self.canvas.bind("<MouseWheel>", self.zoom)
        self.canvas.bind("<Button-4>", lambda event: self.zoom(event, 120))
        self.canvas.bind("<Button-5>", lambda event: self.zoom(event, -120))
        self.model_info = tk.StringVar(value="ЛКМ — вращение, колесо — масштаб")
        ttk.Label(self.view3d_tab, textvariable=self.model_info, padding=4).pack(fill="x")

        self.image_label = ttk.Label(self.image_tab, anchor="center")
        self.image_label.pack(fill="both", expand=True)
        self.text = tk.Text(self.text_tab, wrap="none", font=("Consolas", 10), background="#11151a", foreground="#d6dde5")
        self.text.pack(fill="both", expand=True)
        self.info = tk.Text(self.info_tab, wrap="word", font=("Segoe UI", 11), state="disabled")
        self.info.pack(fill="both", expand=True)

        self.status = tk.StringVar(value="Готово")
        ttk.Label(self.root, textvariable=self.status, relief="sunken", anchor="w", padding=4).pack(fill="x")

    def choose_file(self):
        path = filedialog.askopenfilename(filetypes=[
            ("Ресурсы Eragon", "*.wad *.pcw *.seg *.bnk *.ply *.brx *.bsx *.bsh *.dds *.png *.bmp *.ico"),
            ("Все файлы", "*.*")])
        if path:
            self.open_path(path)

    def open_path(self, path):
        try:
            self.stop_animation()
            with open(path, "rb") as stream:
                self.data = stream.read()
            self.path = path
            extension = os.path.splitext(path)[1].lower()
            self.models.clear()
            if extension == ".wad":
                self.resources = wad_resources(self.data)
                for resource, model in bind_nm40_resources(self.resources):
                    self.models[id(resource)] = model
                    resource.kind = "model"
                    resource.name = model.name + " — 3D"
            elif extension == ".pcw":
                self.resources = pcw_resources(self.data)
                self.models[id(self.resources[0])] = pcw_model(self.data)
            else:
                from eragon_resource_formats import Resource
                kind = {".seg": "audio", ".bnk": "audio_bank", ".ply": "playlist",
                        ".dds": "texture", ".png": "texture", ".bmp": "texture", ".ico": "texture"}.get(extension, "binary")
                self.resources = [Resource(os.path.basename(path), kind, 0, len(self.data), self.data)]
            self.file_var.set(path)
            self.populate_tree()
            self.status.set(f"Ресурсов: {len(self.resources)}; 3D-моделей: {len(self.models)}")
            if self.models:
                first = next(resource for resource in self.resources if id(resource) in self.models)
                self.tree.selection_set(str(id(first)))
                self.notebook.select(self.view3d_tab)
        except Exception as error:
            messagebox.showerror("Не удалось открыть ресурс", str(error))
            self.status.set(f"Ошибка: {error}")

    def populate_tree(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        self.nodes.clear()
        query = self.search_var.get().lower()

        def matches(resource):
            return not query or query in resource.name.lower() or query in resource.kind.lower()

        def add(resource, parent=""):
            own_match = matches(resource)
            child_matches = any(matches(child) for child in resource.children)
            if not own_match and not child_matches:
                return
            node = self.tree.insert(parent, "end", iid=str(id(resource)), text=resource.name,
                                    values=(resource.kind, f"{resource.size:,}"))
            self.nodes[node] = resource
            if id(resource) in self.models:
                self.tree.item(node, tags=("model",))
            for child in resource.children:
                add(child, node)
            if query and child_matches:
                self.tree.item(node, open=True)

        for resource in self.resources:
            add(resource)
        self.tree.tag_configure("model", foreground="#087c45")
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])

    def on_select(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            return
        resource = self.nodes.get(selection[0])
        if not resource:
            return
        self.stop_animation()
        self.current_resource = resource
        self.show_info(resource)
        if id(resource) in self.models:
            self.current_model = self.models[id(resource)]
            self.frame = -1
            self.frame_var.set(-1)
            self.frame_scale.configure(to=max(0, len(self.current_model.frames) - 1))
            self.play_button.configure(state="normal" if self.current_model.frames else "disabled")
            self.reset_camera()
            self.notebook.select(self.view3d_tab)
        elif resource.kind == "animation_clip":
            self.show_clip(resource)
        elif resource.kind == "texture":
            self.show_texture(resource)
        elif resource.kind == "audio":
            self.show_audio(resource)
        else:
            self.show_hex(resource.data)

    def show_info(self, resource):
        lines = [f"Имя: {resource.name}", f"Тип: {resource.kind}",
                 f"Смещение: 0x{resource.offset:X}", f"Размер: {resource.size:,} байт"]
        if id(resource) in self.models:
            model = self.models[id(resource)]
            lines += ["", f"Частей модели: {len(model.meshes)}",
                      f"Вершин: {sum(len(m.positions) for m in model.meshes):,}",
                      f"Треугольников: {sum(len(m.triangles) for m in model.meshes):,}",
                      f"Костей: {len(model.bones)}", f"Клипов ANIZ: {len(model.clips)}",
                      f"Кадров вершинной анимации: {len(model.frames)}",
                      f"Текстура: {'привязана' if model.texture else 'не найдена'}"]
        if resource.kind == "animation_clip":
            lines += ["", f"Длительность: {resource.duration:.3f} с", f"Треков: {resource.tracks}"]
        self.info.configure(state="normal")
        self.info.delete("1.0", "end")
        self.info.insert("1.0", "\n".join(lines))
        self.info.configure(state="disabled")

    def show_clip(self, resource):
        self.show_hex(resource.data)
        self.text.insert("1.0", f"{resource.name}\nДлительность: {resource.duration:.3f} с; треков: {resource.tracks}\n\n")
        model = next((model for model in self.models.values()
                      if any(clip.offset == resource.offset and clip.name == resource.name for clip in model.clips)), None)
        if model:
            self.current_model = model
            self.frame = -1
            self.frame_scale.configure(to=max(0, len(model.frames) - 1))
            self.play_button.configure(state="normal" if model.frames else "disabled")
            self.reset_camera()
            self.notebook.select(self.view3d_tab)
            if model.frames:
                self.toggle_play()

    def show_texture(self, resource):
        try:
            image = dds_image(resource.data) if resource.data[:4] == b"DDS " else Image.open(self.path)
            self.display_image(image)
            self.notebook.select(self.image_tab)
        except Exception as error:
            self.show_hex(resource.data)
            self.status.set(f"Превью текстуры недоступно: {error}")

    def display_image(self, image):
        width = max(400, self.image_tab.winfo_width() - 20)
        height = max(300, self.image_tab.winfo_height() - 20)
        image = image.copy()
        image.thumbnail((width, height), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(image)
        self.image_label.configure(image=self.photo, text="")

    def show_audio(self, resource):
        from eragon_processor import decode_seg
        header, _pcm = decode_seg(resource.data)
        self.set_text(f"Аудио: {header['name']}\nКаналов: {header['channels']}\n"
                      f"Частота: {header['rate']} Гц\nДлительность: {header['frames'] / header['rate']:.3f} с\n\n"
                      "Воспроизведение доступно через «Экспорт выбранного» → WAV.")
        self.notebook.select(self.text_tab)

    def show_hex(self, data, limit=65536):
        shown = data[:limit]
        lines = []
        for offset in range(0, len(shown), 16):
            chunk = shown[offset:offset + 16]
            hexadecimal = " ".join(f"{value:02X}" for value in chunk)
            text = "".join(chr(value) if 32 <= value < 127 else "." for value in chunk)
            lines.append(f"{offset:08X}  {hexadecimal:<47}  {text}")
        if len(data) > limit:
            lines.append(f"\n… показаны первые {limit:,} из {len(data):,} байт")
        self.set_text("\n".join(lines))
        self.notebook.select(self.text_tab)

    def set_text(self, value):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value)

    def reset_camera(self):
        import math
        self.renderer.yaw, self.renderer.pitch, self.renderer.roll = 0.0, -math.pi / 2, 0.0
        self.renderer.zoom = 1.0
        self.renderer.pan_x = self.renderer.pan_y = 0
        self.render3d()

    def rotate(self, event):
        if self.drag:
            self.renderer.yaw += (event.x - self.drag[0]) * 0.01
            self.renderer.pitch += (event.y - self.drag[1]) * 0.01
            self.drag = event.x, event.y
            self.render3d()

    def zoom(self, event, delta=None):
        delta = delta if delta is not None else event.delta
        self.renderer.zoom *= 1.12 if delta > 0 else 1 / 1.12
        self.render3d()

    def render3d(self):
        if not self.current_model:
            return
        self.render_generation += 1
        generation = self.render_generation
        if self.render_pending:
            return
        self.render_pending = True
        model = self.current_model
        frame = self.frame
        self.renderer.textured = self.texture_var.get()
        self.renderer.wireframe = self.wire_var.get()
        self.renderer.show_skeleton = self.skeleton_var.get()
        self.model_info.set(f"{model.name}: {len(model.meshes)} частей, {len(model.bones)} костей, "
                            f"{len(model.frames)} кадров | ЛКМ — вращение, колесо — масштаб")

        def work():
            image = self.renderer.render(model, frame)
            try:
                self.root.after(0, finish, generation, image)
            except tk.TclError:
                pass

        def finish(completed, image):
            self.render_pending = False
            if completed == self.render_generation:
                self.photo = ImageTk.PhotoImage(image)
                self.canvas.delete("all")
                self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
            if completed != self.render_generation:
                self.render3d()

        threading.Thread(target=work, daemon=True).start()

    def on_frame(self, value):
        self.frame = int(float(value))
        self.frame_label.configure(text="Исходная поза" if self.frame < 0 else f"Кадр {self.frame + 1}")
        self.render3d()

    def toggle_play(self):
        if self.playing:
            self.stop_animation()
        elif self.current_model and self.current_model.frames:
            self.playing = True
            self.play_button.configure(text="⏸ Пауза")
            self.animate()

    def stop_animation(self):
        self.playing = False
        if hasattr(self, "play_button"):
            self.play_button.configure(text="▶ Анимация")

    def animate(self):
        if not self.playing or not self.current_model or not self.current_model.frames:
            return
        self.frame = (self.frame + 1) % len(self.current_model.frames)
        self.frame_var.set(self.frame)
        self.frame_label.configure(text=f"Кадр {self.frame + 1}/{len(self.current_model.frames)}")
        self.render3d()
        self.root.after(100, self.animate)

    def export_selected(self):
        resource = self.current_resource
        if not resource:
            messagebox.showinfo("Экспорт", "Сначала выберите ресурс")
            return
        path = filedialog.asksaveasfilename(initialfile=resource.name.replace(":", "_"),
                                            defaultextension=".bin",
                                            filetypes=[("Исходные данные", "*.bin"), ("WAV (для SEG)", "*.wav"),
                                                       ("PNG (для текстуры)", "*.png"), ("Все файлы", "*.*")])
        if not path:
            return
        try:
            if resource.kind == "audio" and path.lower().endswith(".wav"):
                from eragon_processor import decode_seg, _write_wav
                header, pcm = decode_seg(resource.data)
                _write_wav(path, header["rate"], header["channels"], pcm)
            elif resource.kind == "texture" and path.lower().endswith(".png"):
                dds_image(resource.data).save(path)
            else:
                with open(path, "wb") as stream:
                    stream.write(resource.data)
            self.status.set(f"Экспортировано: {path}")
        except Exception as error:
            messagebox.showerror("Экспорт", str(error))


def main():
    root = tk.Tk()
    app = ResourceViewer(root)
    root.mainloop()


if __name__ == "__main__":
    main()
