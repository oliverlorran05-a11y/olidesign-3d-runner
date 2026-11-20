import json
import subprocess
from pathlib import Path
from typing import Dict, List, Optional
from agents.intake_reader import StandBriefing
from agents.tripo_hook import TripoHook
from catalog import FurnitureCatalog
from config import BLENDER_EXE


def _hex_to_rgba(hex_str: str) -> List[float]:
    h = hex_str.lstrip("#")
    if len(h) != 6:
        return [0.15, 0.2, 0.28, 1.0]
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    return [round(r, 4), round(g, 4), round(b, 4), 1.0]


class SceneBuilderAgent:
    """Agent 2: Generates parametric stand architecture + places real library GLBs in Blender Headless."""

    def __init__(self, catalog: Optional[FurnitureCatalog] = None):
        self.catalog = catalog or FurnitureCatalog()
        self.tripo = TripoHook()

    def build(
        self,
        brief: StandBriefing,
        work_dir: Path,
        corrections: Optional[List[str]] = None,
        render_views: bool = True,
        arch_plan: Optional[Dict] = None,
    ) -> Dict:
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)

        # Resolve furniture placements cleanly without overlap
        placed_furniture = self._compute_layout(brief)

        # Resolve optional TripoAI custom items
        custom_models = []
        for idx, item in enumerate(brief.custom_tripo_items):
            tripo_path = work_dir / f"tripo_{idx}.glb"
            generated = self.tripo.generate_product_glb(item.name, item.prompt, tripo_path)
            custom_models.append({
                "name": item.name,
                "glb_path": str(generated) if generated else "",
                "placement": item.placement,
            })

        spec_payload = {
            "client_name": brief.client_name,
            "width_m": brief.width_m,
            "depth_m": brief.depth_m,
            "height_m": brief.height_m,
            "stand_type": brief.stand_type,
            "primary_rgba": _hex_to_rgba(brief.primary_color),
            "accent_rgba": _hex_to_rgba(brief.accent_color),
            "arch_plan": arch_plan or {
                "led_floor": True,
                "led_fascia": True,
                "slat_wall": True,
                "display_tv": True,
                "carpet_zone": True,
                "bevel_text": 0.008,
                "floor_roughness": 0.25,
                "accent_metallic": 0.12,
                "led_rgba": _hex_to_rgba(brief.primary_color),
                "slat_count": 11,
            },
            "furniture": placed_furniture,
            "custom_models": custom_models,
            "corrections": corrections or [],
            "render_views": render_views,
            "out_glb": str(work_dir / "raw_scene.glb"),
            "out_metrics": str(work_dir / "scene_metrics.json"),
            "out_dir": str(work_dir),
        }
        spec_file = work_dir / "build_spec.json"
        spec_file.write_text(json.dumps(spec_payload, indent=2), encoding="utf-8")

        bpy_script = work_dir / "build_scene.py"
        bpy_script.write_text(self._generate_bpy_script(spec_file), encoding="utf-8")

        proc = subprocess.run(
            [BLENDER_EXE, "--background", "--python-exit-code", "1", "--python", str(bpy_script)],
            capture_output=True,
            text=True,
            errors="ignore",
            timeout=180,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Blender falhou (code {proc.returncode}):\n{proc.stdout[-400:]}\n{proc.stderr[-800:]}")

        metrics_path = work_dir / "scene_metrics.json"
        metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.exists() else {}
        return {
            "glb_path": str(work_dir / "raw_scene.glb"),
            "renders": [
                str(work_dir / "iso.png"),
                str(work_dir / "front.png"),
                str(work_dir / "top.png"),
                str(work_dir / "detail.png"),
            ] if render_views else [],
            "metrics": metrics,
        }

    def _compute_layout(self, brief: StandBriefing) -> List[Dict]:
        w, d = brief.width_m, brief.depth_m
        placed: List[Dict] = []
        # Track 2D occupied boxes (cx, cy, half_w, half_d) including architectural obstacles
        obstacles: List[tuple] = []
        if brief.stand_type == "ilha":
            obstacles.append((-w * 0.42, d * 0.18, 0.20, 0.22))
            obstacles.append((w * 0.42, d * 0.18, 0.20, 0.22))
            obstacles.append((0.0, d * 0.24, min(1.6, w * 0.35) / 2 + 0.10, 0.15))

        zone_y = {
            "entrada": -d * 0.28,
            "atendimento": -d * 0.04,
            "lounge": d * 0.16,
            "exposicao": d * 0.16,
        }
        zone_cursor_x = {
            "entrada": -w * 0.28,
            "atendimento": -w * 0.28,
            "lounge": -w * 0.28,
            "exposicao": -w * 0.28,
        }

        def _collides(cx: float, cy: float, hw: float, hd: float, margin: float = 0.18) -> bool:
            for ox, oy, ohw, ohd in obstacles:
                if abs(cx - ox) < (hw + ohw + margin) and abs(cy - oy) < (hd + ohd + margin):
                    return True
            return False

        for req in brief.furniture_items:
            item = self.catalog.get_by_id(req.catalog_id)
            if not item or not item.exists():
                continue
            zone = req.zone if req.zone in zone_y else "atendimento"
            hw = max(0.22, item.width / 2.0)
            hd = max(0.22, item.depth / 2.0)
            max_x = w * 0.42 - hw
            min_x = -w * 0.42 + hw

            for _ in range(req.quantity):
                base_y = zone_y[zone]
                cand_x = max(min_x, zone_cursor_x[zone] + hw)
                cand_y = base_y
                placed_ok = False

                # Search along X, then try small Y shifts if row is full
                for dy in (0.0, -0.65, 0.65, -1.25):
                    test_y = max(-d * 0.40 + hd, min(d * 0.36 - hd, base_y + dy))
                    test_x = cand_x if dy == 0.0 else min_x
                    while test_x <= max_x + 1e-4:
                        if not _collides(test_x, test_y, hw, hd):
                            cand_x, cand_y = test_x, test_y
                            placed_ok = True
                            break
                        test_x += 0.25
                    if placed_ok:
                        break

                zone_cursor_x[zone] = cand_x + hw + 0.22
                obstacles.append((cand_x, cand_y, hw, hd))
                placed.append({
                    "id": item.id,
                    "nome": item.nome,
                    "glb_path": str(item.glb_path),
                    "x": round(cand_x, 3),
                    "y": round(cand_y, 3),
                    "z": 0.08,
                    "rot_z": 0.0,
                    "width": item.width,
                    "depth": item.depth,
                    "height": item.height,
                })
        return placed

    def _generate_bpy_script(self, spec_file: Path) -> str:
        spec_str = str(spec_file).replace("\\", "/")
        return f'''import json
import math
import os
import numpy as np
if not hasattr(np, "bool"):
    np.bool = np.bool_
import bpy
from mathutils import Vector

with open("{spec_str}", "r", encoding="utf-8") as f:
    SPEC = json.load(f)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def make_mat(name, rgba, metallic=0.1, roughness=0.45, emission_rgba=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = tuple(rgba)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        if emission_rgba and emission_strength > 0:
            if "Emission" in bsdf.inputs:
                bsdf.inputs["Emission"].default_value = tuple(emission_rgba)
            elif "Emission Color" in bsdf.inputs:
                bsdf.inputs["Emission Color"].default_value = tuple(emission_rgba)
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat

AP = SPEC.get("arch_plan", {{}})
led_rgba = AP.get("led_rgba", SPEC["primary_rgba"])
wood_rgba = AP.get("wood_rgba", [0.58, 0.37, 0.21, 1.0])

mat_primary = make_mat("PrimaryBrand", SPEC["primary_rgba"], metallic=0.08, roughness=0.42)
mat_accent = make_mat("AccentBrand", SPEC["accent_rgba"], metallic=float(AP.get("accent_metallic", 0.15)), roughness=0.25)
mat_wood = make_mat("WarmWood", wood_rgba, metallic=0.02, roughness=0.55)
mat_stainless = make_mat("BrushedSteel", [0.72, 0.75, 0.78, 1.0], metallic=0.90, roughness=0.24)
mat_floor = make_mat("RaisedFloor", [0.22, 0.24, 0.27, 1.0], metallic=0.08, roughness=float(AP.get("floor_roughness", 0.25)))
mat_carpet = make_mat("CarpetZone", [0.13, 0.15, 0.18, 1.0], metallic=0.0, roughness=0.88)
mat_white = make_mat("CleanWhite", [0.96, 0.96, 0.96, 1.0], metallic=0.02, roughness=0.28)
mat_dark_metal = make_mat("DarkMetal", [0.08, 0.09, 0.11, 1.0], metallic=0.85, roughness=0.28)
mat_led = make_mat("BrandLED", led_rgba, metallic=0.0, roughness=0.2, emission_rgba=led_rgba, emission_strength=4.5)
mat_screen = make_mat("ScreenGlow", [0.06, 0.16, 0.13, 1.0], metallic=0.1, roughness=0.15, emission_rgba=led_rgba, emission_strength=1.4)
mat_struct = mat_wood if AP.get("wood_tone") else mat_primary

W = float(SPEC["width_m"])
D = float(SPEC["depth_m"])
H = float(SPEC["height_m"])
STYPE = SPEC["stand_type"]
WALL_T = 0.14
FLOOR_H = 0.08

def add_box(name, loc, scale, mat):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.data.materials.append(mat)
    return obj

# 1. Raised Floor + Perimeter LED + Center Carpet Zone
add_box("Piso_Elevado", (0, 0, FLOOR_H / 2), (W, D, FLOOR_H), mat_floor)
add_box("Piso_Trim", (0, 0, FLOOR_H * 0.85), (W + 0.03, D + 0.03, 0.02), mat_dark_metal)
if AP.get("led_floor", True):
    add_box("Piso_LED_Perimetral", (0, 0, 0.015), (W + 0.015, D + 0.015, 0.022), mat_led)
if AP.get("carpet_zone", True):
    add_box("Tapete_Central", (0, -D * 0.06, FLOOR_H + 0.006), (W * 0.72, D * 0.56, 0.012), mat_carpet)

# 2. Architectural Walls / Portico based on stand_type
if STYPE in ("esquina", "box", "ponta_ilha"):
    add_box("Parede_Fundo", (0, D / 2 - WALL_T / 2, FLOOR_H + H / 2), (W, WALL_T, H), mat_primary)
if STYPE in ("esquina", "box"):
    add_box("Parede_Esquerda", (-W / 2 + WALL_T / 2, 0, FLOOR_H + H / 2), (WALL_T, D, H), mat_primary)
if STYPE == "box":
    add_box("Parede_Direita", (W / 2 - WALL_T / 2, 0, FLOOR_H + H / 2), (WALL_T, D, H), mat_primary)
if STYPE == "ilha":
    # Architectural 2-pillar portico + recessed central display panel + slat wall + optional pergola/bar
    pillar_w = 0.34
    pillar_x = W * 0.42
    pillar_h = max(1.0, H - 0.50)
    add_box("Pilar_Esquerdo", (-pillar_x, D * 0.18, FLOOR_H + pillar_h / 2), (pillar_w, 0.36, pillar_h), mat_struct)
    add_box("Pilar_Direito", (pillar_x, D * 0.18, FLOOR_H + pillar_h / 2), (pillar_w, 0.36, pillar_h), mat_struct)
    add_box("Pilar_Esq_Sapata", (-pillar_x, D * 0.18, FLOOR_H + 0.04), (pillar_w + 0.04, 0.40, 0.08), mat_dark_metal)
    add_box("Pilar_Dir_Sapata", (pillar_x, D * 0.18, FLOOR_H + 0.04), (pillar_w + 0.04, 0.40, 0.08), mat_dark_metal)

    panel_w = min(2.4, W * 0.44)
    panel_h = H * 0.80
    panel_y = D * 0.24
    add_box("Painel_Central", (0, panel_y, FLOOR_H + panel_h / 2), (panel_w, 0.18, panel_h), mat_struct)
    add_box("Painel_Moldura", (0, panel_y, FLOOR_H + panel_h / 2), (panel_w + 0.04, 0.15, panel_h + 0.04), mat_dark_metal)

    if AP.get("slat_wall", True):
        slat_n = int(AP.get("slat_count", 11))
        slat_mat = mat_wood if AP.get("wood_tone") else mat_white
        for si in range(slat_n):
            sx = -panel_w * 0.44 + (panel_w * 0.88) * (si / max(1, slat_n - 1))
            add_box(f"Ripado_{{si}}", (sx, panel_y - 0.095, FLOOR_H + panel_h / 2), (0.04, 0.03, panel_h - 0.12), slat_mat)

    if AP.get("back_bar_shelf"):
        for sh_i, sh_z in enumerate((FLOOR_H + 1.05, FLOOR_H + 1.50, FLOOR_H + 1.95)):
            add_box(f"Estante_Prateleira_{{sh_i}}", (0, panel_y - 0.22, sh_z), (panel_w * 0.82, 0.24, 0.04), mat_wood)

    if AP.get("display_tv", True):
        tv_w, tv_h = min(1.25, panel_w * 0.72), 0.72
        tv_z = FLOOR_H + 1.58
        add_box("TV_Moldura", (0, panel_y - 0.12, tv_z), (tv_w + 0.06, 0.04, tv_h + 0.06), mat_dark_metal)
        add_box("TV_Tela", (0, panel_y - 0.145, tv_z), (tv_w, 0.015, tv_h), mat_screen)

if AP.get("pergola"):
    perg_n = max(5, int(W * 1.4))
    perg_y_span = max(1.4, D * 0.48)
    perg_y_center = -D * 0.02
    for pi in range(perg_n):
        px = -W * 0.40 + (W * 0.80) * (pi / max(1, perg_n - 1))
        add_box(f"Pergola_{{pi}}", (px, perg_y_center, FLOOR_H + H - 0.10), (0.06, perg_y_span, 0.12), mat_wood)
    add_box("Pergola_Viga_Frente", (0, perg_y_center - perg_y_span / 2, FLOOR_H + H - 0.10), (W * 0.84, 0.10, 0.14), mat_wood)

if AP.get("l_bar_counter"):
    bar_w = min(2.8, W * 0.45)
    bar_y = -D * 0.16
    add_box("Bar_Frente", (-W * 0.06, bar_y, FLOOR_H + 0.50), (bar_w, 0.62, 1.00), mat_accent)
    add_box("Bar_Tampo_Madeira", (-W * 0.06, bar_y, FLOOR_H + 1.02), (bar_w + 0.08, 0.70, 0.06), mat_wood)
    add_box("Bar_Lateral", (-W * 0.06 - bar_w / 2 + 0.30, bar_y + 0.65, FLOOR_H + 0.50), (0.60, 1.30, 1.00), mat_accent)
    add_box("Bar_Lateral_Tampo", (-W * 0.06 - bar_w / 2 + 0.30, bar_y + 0.65, FLOOR_H + 1.02), (0.68, 1.38, 0.06), mat_wood)
    if AP.get("coffee_machines"):
        for cm_i, cm_x in enumerate((-W * 0.16, W * 0.04)):
            add_box(f"Cafeteira_{{cm_i}}", (cm_x, bar_y + 0.04, FLOOR_H + 1.28), (0.48, 0.42, 0.46), mat_stainless)

# 3. Top Fascia / Testada + LED Strip + Beveled 3D Brand Title
fascia_y = D / 2 - 0.25 if STYPE != "ilha" else D * 0.18
fascia_w = W * 0.9 if STYPE != "ilha" else (W * 0.84 + 0.34)
add_box("Testada_Superior", (0, fascia_y, FLOOR_H + H - 0.25), (fascia_w, 0.42, 0.50), mat_accent)
add_box("Testada_Topo_Friso", (0, fascia_y, FLOOR_H + H + 0.015), (fascia_w + 0.02, 0.44, 0.03), mat_dark_metal)
if AP.get("led_fascia", True):
    add_box("Testada_LED_Inferior", (0, fascia_y - 0.16, FLOOR_H + H - 0.505), (fascia_w - 0.10, 0.04, 0.025), mat_led)

# Choose high-contrast text material against Testada accent color
acc_luma = 0.299 * SPEC["accent_rgba"][0] + 0.587 * SPEC["accent_rgba"][1] + 0.114 * SPEC["accent_rgba"][2]
mat_text = mat_primary if acc_luma > 0.65 else mat_white

bpy.ops.object.text_add(location=(0, fascia_y - 0.23, FLOOR_H + H - 0.34), rotation=(math.pi / 2, 0, 0))
txt = bpy.context.active_object
txt.name = "Marca_3D"
txt.data.body = SPEC["client_name"][:22].upper()
txt.data.align_x = 'CENTER'
txt.data.size = min(0.32, W * 0.072)
txt.data.extrude = 0.038
txt.data.bevel_depth = float(AP.get("bevel_text", 0.008))
txt.data.bevel_resolution = 2
txt.data.materials.append(mat_text)

# Ceiling spots under the fascia pointing down to furniture
for sp_i, sp_x in enumerate((-W * 0.25, 0.0, W * 0.25)):
    add_box(f"Spot_Teto_{{sp_i}}", (sp_x, fascia_y - 0.24, FLOOR_H + H - 0.54), (0.07, 0.07, 0.09), mat_dark_metal)

# 4. Import Real Library Furniture GLBs
placed_count = 0
for idx, f_item in enumerate(SPEC["furniture"]):
    glb = f_item["glb_path"]
    if not os.path.exists(glb):
        continue
    before_objs = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=glb)
    imported = [o for o in bpy.data.objects if o not in before_objs]
    if not imported:
        continue
    root = bpy.data.objects.new(f"Mobiliario_{{idx}}_{{f_item['id']}}", None)
    scene.collection.objects.link(root)
    for o in imported:
        if o.parent is None:
            o.parent = root
    bpy.context.view_layer.update()
    # Ground object cleanly at z = FLOOR_H
    min_z = min((o.matrix_world @ Vector(c)).z for o in imported if o.type == 'MESH' for c in o.bound_box) if any(o.type == 'MESH' for o in imported) else 0.0
    root.location = (f_item["x"], f_item["y"], FLOOR_H - min_z)
    root.rotation_euler = (0, 0, f_item["rot_z"])
    placed_count += 1

# 5. Custom TripoAI Hero Product or Pedestal (placed cleanly on right-front zone)
for idx, cm in enumerate(SPEC["custom_models"]):
    px, py = (W * 0.26, -D * 0.18 + idx * 0.9)
    add_box(f"Pedestal_Produto_{{idx}}", (px, py, FLOOR_H + 0.45), (0.65, 0.65, 0.90), mat_white)
    if cm.get("glb_path") and os.path.exists(cm["glb_path"]):
        before_objs = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=cm["glb_path"])
        imported = [o for o in bpy.data.objects if o not in before_objs]
        for o in imported:
            if o.parent is None:
                o.location = (px, py, FLOOR_H + 0.92)
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.22, location=(px, py, FLOOR_H + 1.12))
        hero = bpy.context.active_object
        hero.name = f"Produto_Custom_{{idx}}"
        hero.data.materials.append(mat_accent)

# 6. Studio Lighting
bpy.ops.object.light_add(type='SUN', location=(5, -5, 8))
sun = bpy.context.active_object
sun.data.energy = 3.0
sun.rotation_euler = (math.radians(45), 0, math.radians(35))

bpy.ops.object.light_add(type='AREA', location=(0, -D * 0.4, H + 1.5))
area = bpy.context.active_object
area.data.energy = 180.0
area.data.size = max(W, D)

# Export raw GLB
bpy.ops.export_scene.gltf(
    filepath=SPEC["out_glb"],
    export_format='GLB',
    export_apply=True,
)

metrics = {{
    "placed_furniture": placed_count,
    "stand_width_m": W,
    "stand_depth_m": D,
    "stand_height_m": H,
    "stand_type": STYPE,
    "object_count": len(bpy.data.objects),
}}
with open(SPEC["out_metrics"], "w", encoding="utf-8") as f:
    json.dump(metrics, f, indent=2)

# 7. Render 4 Verification Views (CYCLES works 100% headless on Linux without X11/OpenGL)
if SPEC.get("render_views", True):
    import platform as _plat
    if _plat.system() == "Linux":
        scene.render.engine = 'CYCLES'
        scene.cycles.samples = 12
        scene.cycles.use_denoising = False
    else:
        for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'CYCLES'):
            try:
                scene.render.engine = eng
                break
            except Exception:
                continue
    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
    scene.render.image_settings.file_format = 'PNG'

    cam_data = bpy.data.cameras.new("VerifyCam")
    cam_obj = bpy.data.objects.new("VerifyCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    def look_at(obj, target):
        direction = Vector(target) - obj.location
        rot_quat = direction.to_track_quat('-Z', 'Y')
        obj.rotation_euler = rot_quat.to_euler()

    views = {{
        "iso.png": ((W * 1.45, -D * 1.75, H * 1.25), (0, 0, H * 0.42)),
        "front.png": ((0, -D * 1.9, H * 0.60), (0, 0, H * 0.48)),
        "top.png": ((0, -0.01, max(W, D) * 2.0), (0, 0, 0)),
        "detail.png": ((-W * 0.55, -D * 1.05, 1.55), (0, 0, 0.9)),
    }}
    for fname, (loc, tgt) in views.items():
        cam_obj.location = loc
        look_at(cam_obj, tgt)
        scene.render.filepath = os.path.join(SPEC["out_dir"], fname)
        bpy.ops.render.render(write_still=True)
'''
