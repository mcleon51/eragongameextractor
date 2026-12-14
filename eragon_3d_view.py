"""Fast software 3D renderer using NumPy for transforms and Pillow for polygons."""
import math
import numpy as np
from PIL import Image, ImageDraw


class SoftwareRenderer:
    def __init__(self, width=720, height=520):
        self.width, self.height = width, height
        self.yaw, self.pitch, self.roll = 0.0, -math.pi / 2, 0.0
        self.zoom = 1.0
        self.pan_x = self.pan_y = 0.0
        self.textured = True
        self.wireframe = False
        self.show_skeleton = False
        self.face_budget = 12000

    def resize(self, width, height):
        self.width, self.height = max(64, width), max(64, height)

    def _rotation(self):
        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        cr, sr = math.cos(self.roll), math.sin(self.roll)
        return np.array([[cy * cr + sy * sp * sr, -cy * sr + sy * sp * cr, sy * cp],
                         [cp * sr, cp * cr, -sp],
                         [-sy * cr + cy * sp * sr, sy * sr + cy * sp * cr, cy * cp]])

    def render(self, model, frame=-1):
        image = Image.new("RGB", (self.width, self.height), (25, 29, 36))
        if not model or not model.meshes:
            ImageDraw.Draw(image).text((20, 20), "Нет геометрии", fill="white")
            return image
        rotation = self._rotation()
        all_positions = np.concatenate([mesh.positions for mesh in model.meshes])
        center = (all_positions.min(axis=0) + all_positions.max(axis=0)) / 2
        extent = float(np.max(all_positions.max(axis=0) - all_positions.min(axis=0)))
        scale = min(self.width, self.height) * 0.78 * self.zoom / max(extent, 1e-6)
        texture = np.asarray(model.texture.convert("RGB"), dtype=np.uint8) if model.texture and self.textured else None
        secondary = np.asarray(model.secondary_texture.convert("RGB"), dtype=np.uint8) if model.secondary_texture and self.textured else None
        batches = []
        total_faces = sum(len(mesh.triangles) for mesh in model.meshes)
        budget = self.face_budget // 3 if frame >= 0 else self.face_budget
        face_step = max(1, (total_faces + budget - 1) // budget)

        for mesh_index, mesh in enumerate(model.meshes):
            if not mesh.visible:
                continue
            positions = mesh.positions
            if frame >= 0 and mesh_index == len(model.meshes) - 1 and model.frames:
                positions = model.frames[frame % len(model.frames)]
            projected = (positions - center) @ rotation.T
            screen = np.empty((len(positions), 2), dtype=np.float64)
            screen[:, 0] = projected[:, 0] * scale + self.width / 2 + self.pan_x
            screen[:, 1] = -projected[:, 1] * scale + self.height / 2 + self.pan_y
            normals = mesh.normals @ rotation.T
            triangles = mesh.triangles[::face_step]
            if not len(triangles):
                continue
            light = 0.30 + 0.70 * np.clip(np.abs(normals[triangles, 2]).mean(axis=1), 0, 1)
            colors = np.empty((len(triangles), 3), dtype=np.float64)
            active_texture = secondary if secondary is not None and mesh_index >= model.secondary_from else texture
            if active_texture is not None:
                uv = mesh.uv[triangles].mean(axis=1)
                th, tw = active_texture.shape[:2]
                tx = np.mod((uv[:, 0] * (tw - 1)).astype(np.int64), tw)
                ty = np.mod((uv[:, 1] * (th - 1)).astype(np.int64), th)
                colors[:] = active_texture[ty, tx]
            else:
                colors[:] = (143, 173, 199)
            colors = np.clip(colors * light[:, None], 0, 255).astype(np.uint8)
            depths = projected[triangles, 2].mean(axis=1)
            batches.append((screen[triangles], depths, colors))

        if batches:
            screens = np.concatenate([batch[0] for batch in batches])
            depths = np.concatenate([batch[1] for batch in batches])
            colors = np.concatenate([batch[2] for batch in batches])
            order = np.argsort(depths)[::-1]
            visible = ~((screens[:, :, 0].max(axis=1) < 0) |
                        (screens[:, :, 0].min(axis=1) >= self.width) |
                        (screens[:, :, 1].max(axis=1) < 0) |
                        (screens[:, :, 1].min(axis=1) >= self.height))
            order = order[visible[order]]
            draw = ImageDraw.Draw(image)
            for index in order:
                points = screens[index]
                color = tuple(int(value) for value in colors[index])
                polygon = [(float(point[0]), float(point[1])) for point in points]
                if self.wireframe:
                    draw.line((*polygon, polygon[0]), fill=(150, 220, 240), width=1)
                else:
                    draw.polygon(polygon, fill=color)

        if self.show_skeleton and model.bones:
            from eragon_resource_formats import skeleton_segments
            draw = ImageDraw.Draw(image)
            for a, b in skeleton_segments(model.bones):
                a2, b2 = (np.asarray(a) - center) @ rotation.T, (np.asarray(b) - center) @ rotation.T
                draw.line((a2[0] * scale + self.width / 2 + self.pan_x,
                           -a2[1] * scale + self.height / 2 + self.pan_y,
                           b2[0] * scale + self.width / 2 + self.pan_x,
                           -b2[1] * scale + self.height / 2 + self.pan_y), fill=(255, 80, 80), width=2)
        return image
