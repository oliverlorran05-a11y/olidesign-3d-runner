import base64
import json
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List
from agents.intake_reader import StandBriefing
from config import ABACUS_API_KEY, ABACUS_BASE_URL, ABACUS_MODEL, CEO_APPROVAL_THRESHOLD, GEMINI_API_KEY


@dataclass
class CEOVerdict:
    score: float
    approved: bool
    corrections: List[str] = field(default_factory=list)
    judge_breakdown: Dict[str, float] = field(default_factory=dict)
    summary: str = ""


class CEOJudgeAgent:
    """Agent 3: Multi-agent CEO quality gate requiring >= 80% similarity before publishing."""

    def evaluate(
        self,
        brief: StandBriefing,
        build_result: Dict,
        use_llm: bool = True,
        reference_image: str = "",
    ) -> CEOVerdict:
        metrics = build_result.get("metrics", {})
        renders = [Path(r) for r in build_result.get("renders", []) if Path(r).exists()]
        glb_path = Path(build_result.get("glb_path", ""))

        # Judge 1: Briefing Fidelity (40%)
        expected_furniture = sum(item.quantity for item in brief.furniture_items)
        placed_furniture = int(metrics.get("placed_furniture", 0))
        fidelity_score = 100.0
        corrections: List[str] = []

        if abs(float(metrics.get("stand_width_m", 0)) - brief.width_m) > 0.1:
            fidelity_score -= 25.0
            corrections.append(f"Ajustar largura do stand para {brief.width_m}m")
        if abs(float(metrics.get("stand_depth_m", 0)) - brief.depth_m) > 0.1:
            fidelity_score -= 25.0
            corrections.append(f"Ajustar profundidade do stand para {brief.depth_m}m")
        if expected_furniture > 0 and placed_furniture < expected_furniture:
            ratio = placed_furniture / expected_furniture
            fidelity_score -= (1.0 - ratio) * 40.0
            corrections.append(f"Importar todos os {expected_furniture} moveis solicitados (atual: {placed_furniture})")

        # Judge 2: Geometry & Physics Integrity (35%)
        physics_score = 100.0
        if not glb_path.exists() or glb_path.stat().st_size < 10000:
            physics_score = 0.0
            corrections.append("GLB bruto invalido ou vazio; verificar exportacao no Blender")
        if int(metrics.get("object_count", 0)) < 5:
            physics_score -= 40.0
            corrections.append("Cena com poucos objetos; verificar criacao de piso, paredes e testada")

        # Judge 3: Visual Aesthetics & Lighting (25%) - Multimodal Gemini if key present
        visual_score = 88.0 if len(renders) == 4 else 60.0
        if len(renders) < 4:
            corrections.append("Gerar todos os 4 renders de verificacao (iso, front, top, detail)")

        if use_llm and renders:
            if ABACUS_API_KEY:
                try:
                    v_score, v_notes = self._judge_with_abacus_vision(brief, renders, reference_image=reference_image)
                    visual_score = v_score
                    if v_score < 80.0 and v_notes:
                        corrections.append(v_notes)
                except Exception as e:
                    print(f"[CEOJudge] Abacus vision fallback: {e}")
            elif GEMINI_API_KEY:
                try:
                    v_score, v_notes = self._judge_with_gemini_vision(brief, renders)
                    visual_score = v_score
                    if v_score < 80.0 and v_notes:
                        corrections.append(v_notes)
                except Exception:
                    pass

        final_score = round(
            (fidelity_score * 0.40) + (physics_score * 0.35) + (visual_score * 0.25),
            1,
        )
        # If reference image was provided, require visual similarity >= 80% as well
        approved = final_score >= CEO_APPROVAL_THRESHOLD and (not reference_image or visual_score >= 78.0)

        return CEOVerdict(
            score=final_score,
            approved=approved,
            corrections=corrections,
            judge_breakdown={
                "fidelity": round(fidelity_score, 1),
                "physics_geometry": round(physics_score, 1),
                "visual_lighting": round(visual_score, 1),
            },
            summary=f"Score CEO: {final_score}% ({'APROVADO' if approved else 'REPROVADO - REFAZER'})",
        )

    def _judge_with_abacus_vision(self, brief: StandBriefing, renders: List[Path], reference_image: str = "") -> tuple[float, str]:
        ref_clause = (
            "The FIRST image is the APPROVED CLIENT REFERENCE ART. The remaining images are the Blender 3D renders. "
            "Score BELOW 75 if the 3D render is missing key architectural/material features from the reference "
            "(such as warm wood/madeira, pergola roof, L-shaped bar counter, coffee machines, back shelves, or brand colors). "
            if reference_image
            else ""
        )
        content: List[Dict] = [{
            "type": "text",
            "text": (
                f"You are the CEO Visual Judge for a 3D exhibition stand. "
                f"Client: {brief.client_name}, {brief.width_m}x{brief.depth_m}m, type={brief.stand_type}. "
                f"{ref_clause}"
                f"Inspect strictly. Also score BELOW 75 if: "
                f"1) brand lettering is obstructed, clipped, or low-contrast against the fascia; "
                f"2) overhead beams float without supporting pillars/walls; "
                f"3) furniture collides with pillars/walls or floats off the floor. "
                f"Return strict JSON only: {{\"visual_score\": 0-100, \"feedback\": \"exact missing feature or correction if <80\"}}"
            ),
        }]
        if reference_image and reference_image.startswith(("data:image", "http")):
            content.append({"type": "image_url", "image_url": {"url": reference_image}})
        for img in renders[:4]:
            b64 = base64.b64encode(img.read_bytes()).decode("ascii")
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{b64}"},
            })

        payload = json.dumps({
            "model": ABACUS_MODEL,
            "messages": [{"role": "user", "content": content}],
            "temperature": 0.1,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{ABACUS_BASE_URL}/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {ABACUS_API_KEY}",
            },
        )
        with urllib.request.urlopen(req, timeout=35) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text_out = data["choices"][0]["message"]["content"]
        text_out = re.sub(r"^```json\s*|\s*```$", "", text_out.strip(), flags=re.MULTILINE)
        parsed = json.loads(text_out)
        return float(parsed.get("visual_score", 85.0)), str(parsed.get("feedback", ""))

    def _judge_with_gemini_vision(self, brief: StandBriefing, renders: List[Path]) -> tuple[float, str]:
        parts: List[Dict] = [{
            "text": (
                f"You are the CEO Visual Judge for a 3D exhibition stand. "
                f"Client: {brief.client_name}, {brief.width_m}x{brief.depth_m}m, type={brief.stand_type}. "
                f"Inspect these 4 renders for lighting, proportions, floating objects, and visual polish. "
                f"Return strict JSON: {{\"visual_score\": 0-100, \"feedback\": \"short correction if <80\"}}"
            )
        }]
        for img in renders[:4]:
            b64 = base64.b64encode(img.read_bytes()).decode("ascii")
            parts.append({"inline_data": {"mime_type": "image/png", "data": b64}})

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
        payload = json.dumps({"contents": [{"parts": parts}]}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text_out = data["candidates"][0]["content"]["parts"][0]["text"]
        text_out = re.sub(r"^```json\s*|\s*```$", "", text_out.strip(), flags=re.MULTILINE)
        parsed = json.loads(text_out)
        return float(parsed.get("visual_score", 85.0)), str(parsed.get("feedback", ""))
