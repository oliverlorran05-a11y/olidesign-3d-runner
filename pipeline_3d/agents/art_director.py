import json
import re
import urllib.request
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from agents.intake_reader import StandBriefing
from config import ABACUS_API_KEY, ABACUS_BASE_URL, ABACUS_MODEL


@dataclass
class ArchitecturalPlan:
    led_floor: bool = True
    led_fascia: bool = True
    slat_wall: bool = True
    display_tv: bool = True
    carpet_zone: bool = True
    wood_tone: bool = False
    pergola: bool = False
    l_bar_counter: bool = False
    coffee_machines: bool = False
    back_bar_shelf: bool = False
    bevel_text: float = 0.008
    floor_roughness: float = 0.28
    accent_metallic: float = 0.15
    led_rgba: List[float] = field(default_factory=lambda: [0.0, 0.95, 0.45, 1.0])
    wood_rgba: List[float] = field(default_factory=lambda: [0.58, 0.37, 0.21, 1.0])
    slat_count: int = 11
    furniture_style: str = "ilha_atendimento"
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "led_floor": self.led_floor,
            "led_fascia": self.led_fascia,
            "slat_wall": self.slat_wall,
            "display_tv": self.display_tv,
            "carpet_zone": self.carpet_zone,
            "wood_tone": self.wood_tone,
            "pergola": self.pergola,
            "l_bar_counter": self.l_bar_counter,
            "coffee_machines": self.coffee_machines,
            "back_bar_shelf": self.back_bar_shelf,
            "bevel_text": self.bevel_text,
            "floor_roughness": self.floor_roughness,
            "accent_metallic": self.accent_metallic,
            "led_rgba": self.led_rgba,
            "wood_rgba": self.wood_rgba,
            "slat_count": self.slat_count,
            "furniture_style": self.furniture_style,
            "notes": self.notes,
        }


class ArtDirectorAgent:
    """Agent 2: Inspects briefing + approved reference image to build high-fidelity architectural specs."""

    def plan(
        self,
        brief: StandBriefing,
        corrections: Optional[List[str]] = None,
        raw_text: str = "",
        reference_image: str = "",
    ) -> ArchitecturalPlan:
        h = brief.primary_color.lstrip("#")
        if len(h) == 6:
            r = min(1.0, int(h[0:2], 16) / 255.0 * 1.15 + 0.08)
            g = min(1.0, int(h[2:4], 16) / 255.0 * 1.15 + 0.08)
            b = min(1.0, int(h[4:6], 16) / 255.0 * 1.15 + 0.08)
            led_rgba = [round(r, 3), round(g, 3), round(b, 3), 1.0]
        else:
            led_rgba = [0.2, 0.9, 0.6, 1.0]

        joined_txt = f"{brief.client_name} {raw_text} {' '.join(corrections or [])}".lower()
        is_cafe = any(k in joined_txt for k in ("cafe", "café", "cafeteria", "bar", "cafeteira", "expresso", "sicoob"))
        has_wood = any(k in joined_txt for k in ("madeira", "ripado", "nogueira", "carvalho", "cafe", "café"))

        plan = ArchitecturalPlan(
            led_floor=True,
            led_fascia=True,
            slat_wall=True,
            display_tv=not is_cafe,
            carpet_zone=brief.width_m >= 3.5 and brief.depth_m >= 3.0,
            wood_tone=has_wood,
            pergola=has_wood or is_cafe,
            l_bar_counter=is_cafe,
            coffee_machines=is_cafe,
            back_bar_shelf=is_cafe,
            bevel_text=0.008,
            floor_roughness=0.25,
            accent_metallic=0.12,
            led_rgba=led_rgba,
            slat_count=max(9, min(17, int(brief.width_m * 2.2))),
            furniture_style="cafeteria_bar" if is_cafe else ("ilha_atendimento" if brief.stand_type == "ilha" else "atendimento_frontal"),
            notes=[
                "Piso elevado com friso LED perimetral",
                "Pergolado e ripado em madeira quente" if has_wood else "Painel central ripado com moldura metálica",
                "Balcão bar em L com cafeteiras e estante traseira" if is_cafe else "Atendimento padrão",
            ],
        )

        # Multimodal inspection of the approved reference image if available
        if reference_image and ABACUS_API_KEY and reference_image.startswith(("data:image", "http")):
            try:
                vis = self._inspect_reference_with_abacus(reference_image, joined_txt)
                for key in ("wood_tone", "pergola", "l_bar_counter", "coffee_machines", "back_bar_shelf", "display_tv", "slat_wall"):
                    if key in vis and isinstance(vis[key], bool):
                        setattr(plan, key, vis[key])
            except Exception as e:
                print(f"[ArtDirector] Reference vision fallback: {e}")

        if corrections:
            corr = " ".join(corrections).lower()
            if "madeira" in corr or "wood" in corr:
                plan.wood_tone = True
            if "pergolado" in corr or "pergola" in corr or "teto" in corr:
                plan.pergola = True
            if "balcao" in corr or "balcão" in corr or "bar" in corr:
                plan.l_bar_counter = True
            if "cafeteira" in corr or "coffee" in corr:
                plan.coffee_machines = True
            if "estante" in corr or "fundo" in corr or "prateleira" in corr:
                plan.back_bar_shelf = True

        return plan

    def _inspect_reference_with_abacus(self, reference_image: str, context: str) -> Dict:
        payload = json.dumps({
            "model": ABACUS_MODEL,
            "temperature": 0.1,
            "messages": [{
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            f"Analyze this approved exhibition stand reference image ({context}). "
                            "Return strict JSON booleans only: "
                            "{\"wood_tone\": bool, \"pergola\": bool, \"l_bar_counter\": bool, "
                            "\"coffee_machines\": bool, \"back_bar_shelf\": bool, \"display_tv\": bool, \"slat_wall\": bool}"
                        ),
                    },
                    {"type": "image_url", "image_url": {"url": reference_image}},
                ],
            }],
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{ABACUS_BASE_URL}/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {ABACUS_API_KEY}"},
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        txt = re.sub(r"^```json\s*|\s*```$", "", data["choices"][0]["message"]["content"].strip(), flags=re.MULTILINE)
        return json.loads(txt)
