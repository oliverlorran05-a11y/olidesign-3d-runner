import json
import re
import unicodedata
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional
from catalog import FurnitureCatalog
from config import ABACUS_API_KEY, ABACUS_BASE_URL, ABACUS_MODEL, GEMINI_API_KEY


@dataclass
class FurnitureRequest:
    catalog_id: str
    quantity: int = 1
    zone: str = "atendimento"  # entrada, atendimento, lounge, exposicao


@dataclass
class CustomTripoItem:
    name: str
    prompt: str
    placement: str = "balcao"  # balcao, pedestal, chao


@dataclass
class StandBriefing:
    client_name: str
    slug: str
    width_m: float = 4.0
    depth_m: float = 3.0
    height_m: float = 3.0
    stand_type: str = "esquina"  # box, esquina, ponta_ilha, ilha
    primary_color: str = "#1E293B"
    accent_color: str = "#D4AF37"
    brand_tagline: str = ""
    furniture_items: List[FurnitureRequest] = field(default_factory=list)
    custom_tripo_items: List[CustomTripoItem] = field(default_factory=list)
    raw_demand: str = ""
    disclaimer: str = "Sugestão 3D conceitual gerada automaticamente para alinhamento visual."

    def to_dict(self) -> Dict:
        return asdict(self)


def _slugify(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "-", norm.lower()).strip("-")
    return s or "cliente-demo"


class IntakeReaderAgent:
    """Agent 1: Extracts structured 3D StandBriefing from unstructured text/email/chat."""

    def __init__(self, catalog: Optional[FurnitureCatalog] = None):
        self.catalog = catalog or FurnitureCatalog()

    def parse(self, raw_text: str, use_llm: bool = True) -> StandBriefing:
        if use_llm and ABACUS_API_KEY:
            try:
                return self._parse_with_abacus(raw_text)
            except Exception as e:
                print(f"[IntakeReader] Abacus fallback: {e}")
        if use_llm and GEMINI_API_KEY:
            try:
                return self._parse_with_gemini(raw_text)
            except Exception:
                pass
        return self._parse_deterministic(raw_text)

    def _parse_with_abacus(self, raw_text: str) -> StandBriefing:
        catalog_summary = self.catalog.summary_for_prompt(limit=50)
        prompt = f"""You are Agent 1 (Intake Reader) for an architectural 3D exhibition stand pipeline.
Convert the client demand below into strict JSON with these exact keys:
- client_name (string)
- width_m (float, default 4.0)
- depth_m (float, default 3.0)
- height_m (float, default 3.0)
- stand_type ("box" | "esquina" | "ponta_ilha" | "ilha")
- primary_color (hex color like "#3E2723")
- accent_color (hex color like "#D4AF37")
- brand_tagline (short slogan or company name)
- furniture_items (list of {{"catalog_id": "<exact id from catalog>", "quantity": int, "zone": "entrada|atendimento|lounge|exposicao"}})
- custom_tripo_items (list of {{"name": string, "prompt": string, "placement": "balcao|pedestal|chao"}} ONLY if client asks for a specific unique product not in catalog)

Available REAL furniture catalog (use ONLY these IDs):
{catalog_summary}

Client demand:
\"\"\"{raw_text}\"\"\"
Return ONLY valid JSON, no markdown."""

        payload = json.dumps({
            "model": ABACUS_MODEL,
            "messages": [{"role": "user", "content": prompt}],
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
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text_out = data["choices"][0]["message"]["content"]
        text_out = re.sub(r"^```json\s*|\s*```$", "", text_out.strip(), flags=re.MULTILINE)
        parsed = json.loads(text_out)

        furniture = [
            FurnitureRequest(
                catalog_id=item["catalog_id"],
                quantity=int(item.get("quantity", 1)),
                zone=item.get("zone", "atendimento"),
            )
            for item in parsed.get("furniture_items", [])
            if self.catalog.get_by_id(item.get("catalog_id", ""))
        ]
        tripo = [
            CustomTripoItem(
                name=t["name"],
                prompt=t.get("prompt", t["name"]),
                placement=t.get("placement", "balcao"),
            )
            for t in parsed.get("custom_tripo_items", [])
        ]
        client_name = parsed.get("client_name", "Cliente Demo")
        return StandBriefing(
            client_name=client_name,
            slug=_slugify(client_name),
            width_m=float(parsed.get("width_m", 4.0)),
            depth_m=float(parsed.get("depth_m", 3.0)),
            height_m=float(parsed.get("height_m", 3.0)),
            stand_type=parsed.get("stand_type", "esquina"),
            primary_color=parsed.get("primary_color", "#1E293B"),
            accent_color=parsed.get("accent_color", "#D4AF37"),
            brand_tagline=parsed.get("brand_tagline", client_name),
            furniture_items=furniture,
            custom_tripo_items=tripo,
            raw_demand=raw_text,
        )

    def _parse_with_gemini(self, raw_text: str) -> StandBriefing:
        catalog_summary = self.catalog.summary_for_prompt(limit=50)
        prompt = f"""You are Agent 1 (Intake Reader) for an architectural 3D exhibition stand pipeline.
Convert the client demand below into strict JSON with these exact keys:
- client_name (string)
- width_m (float, default 4.0)
- depth_m (float, default 3.0)
- height_m (float, default 3.0)
- stand_type ("box" | "esquina" | "ponta_ilha" | "ilha")
- primary_color (hex color like "#3E2723")
- accent_color (hex color like "#D4AF37")
- brand_tagline (short slogan or company name)
- furniture_items (list of {{"catalog_id": "<exact id from catalog>", "quantity": int, "zone": "entrada|atendimento|lounge|exposicao"}})
- custom_tripo_items (list of {{"name": string, "prompt": string, "placement": "balcao|pedestal|chao"}} ONLY if client asks for a specific unique product not in catalog)

Available REAL furniture catalog (use ONLY these IDs):
{catalog_summary}

Client demand:
\"\"\"{raw_text}\"\"\"
Return ONLY valid JSON, no markdown."""

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
        payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text_out = data["candidates"][0]["content"]["parts"][0]["text"]
        text_out = re.sub(r"^```json\s*|\s*```$", "", text_out.strip(), flags=re.MULTILINE)
        parsed = json.loads(text_out)

        furniture = [
            FurnitureRequest(
                catalog_id=item["catalog_id"],
                quantity=int(item.get("quantity", 1)),
                zone=item.get("zone", "atendimento"),
            )
            for item in parsed.get("furniture_items", [])
            if self.catalog.get_by_id(item.get("catalog_id", ""))
        ]
        tripo = [
            CustomTripoItem(
                name=t["name"],
                prompt=t.get("prompt", t["name"]),
                placement=t.get("placement", "balcao"),
            )
            for t in parsed.get("custom_tripo_items", [])
        ]
        client_name = parsed.get("client_name", "Cliente Demo")
        return StandBriefing(
            client_name=client_name,
            slug=_slugify(client_name),
            width_m=float(parsed.get("width_m", 4.0)),
            depth_m=float(parsed.get("depth_m", 3.0)),
            height_m=float(parsed.get("height_m", 3.0)),
            stand_type=parsed.get("stand_type", "esquina"),
            primary_color=parsed.get("primary_color", "#1E293B"),
            accent_color=parsed.get("accent_color", "#D4AF37"),
            brand_tagline=parsed.get("brand_tagline", client_name),
            furniture_items=furniture,
            custom_tripo_items=tripo,
            raw_demand=raw_text,
        )

    def _parse_deterministic(self, raw_text: str) -> StandBriefing:
        low = raw_text.lower()

        # Dimensions e.g. "4x3", "6 x 4m", "5x5 metros"
        dim_match = re.search(r"(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)", raw_text)
        width_m = float(dim_match.group(1).replace(",", ".")) if dim_match else 4.0
        depth_m = float(dim_match.group(2).replace(",", ".")) if dim_match else 3.0

        # Stand type
        stand_type = "esquina"
        if "ilha" in low and "ponta" in low:
            stand_type = "ponta_ilha"
        elif "ilha" in low:
            stand_type = "ilha"
        elif "box" in low or "corredor" in low:
            stand_type = "box"

        # Client name extraction
        name_match = re.search(r"(?:empresa|marca|cliente|para)\s+([A-ZÀ-Ú][\wÀ-ú\s&.-]{2,30})", raw_text)
        client_name = name_match.group(1).strip(" .,-") if name_match else "Cliente Demo"

        # Color mapping
        color_map = {
            "marrom": "#4E342E",
            "café": "#4E342E",
            "cafe": "#4E342E",
            "dourado": "#D4AF37",
            "ouro": "#D4AF37",
            "azul": "#1D4ED8",
            "verde": "#15803D",
            "vermelho": "#B91C1C",
            "preto": "#18181B",
            "branco": "#F8FAFC",
            "laranja": "#EA580C",
        }
        found_colors = [hex_c for word, hex_c in color_map.items() if word in low]
        primary_color = found_colors[0] if found_colors else "#1E293B"
        accent_color = found_colors[1] if len(found_colors) > 1 else "#D4AF37"

        # Map furniture keywords to real catalog IDs
        furniture: List[FurnitureRequest] = []
        if "vitrine" in low:
            items = self.catalog.search(query="vitrine", categoria="balcao")
            if items:
                furniture.append(FurnitureRequest(catalog_id=items[0].id, quantity=1, zone="entrada"))
        elif "balcao" in low or "balcão" in low or "recepção" in low or "recepcao" in low:
            items = self.catalog.search(categoria="balcao")
            if items:
                furniture.append(FurnitureRequest(catalog_id=items[0].id, quantity=1, zone="entrada"))

        if "banqueta" in low:
            qty_m = re.search(r"(\d+)\s+banqueta", low)
            qty = int(qty_m.group(1)) if qty_m else 2
            items = self.catalog.search(query="preta" if "preta" in low else "", categoria="banqueta")
            if not items:
                items = self.catalog.search(categoria="banqueta")
            if items:
                furniture.append(FurnitureRequest(catalog_id=items[0].id, quantity=qty, zone="atendimento"))

        if "mesa" in low or "reunião" in low or "reuniao" in low:
            items = self.catalog.search(categoria="mesa")
            if items:
                furniture.append(FurnitureRequest(catalog_id=items[0].id, quantity=1, zone="lounge"))

        if "cadeira" in low or "poltrona" in low:
            qty_m = re.search(r"(\d+)\s+(?:cadeira|poltrona)", low)
            qty = int(qty_m.group(1)) if qty_m else 2
            items = self.catalog.search(categoria="cadeira")
            if not items:
                items = self.catalog.search(categoria="poltrona")
            if items:
                furniture.append(FurnitureRequest(catalog_id=items[0].id, quantity=qty, zone="lounge"))

        # Ensure minimum functional stand furniture if none specified
        if not furniture:
            b = self.catalog.search(categoria="balcao")
            if b:
                furniture.append(FurnitureRequest(catalog_id=b[0].id, quantity=1, zone="entrada"))

        # Custom TripoAI / Hi3D product detection
        custom_tripo: List[CustomTripoItem] = []
        product_patterns = [
            r"(máquina de [a-zà-ú\s]+)",
            r"(maquina de [a-zà-ú\s]+)",
            r"(equipamento [a-zà-ú\s]+)",
            r"(produto exclusivo[:\s]+[a-zà-ú\s]+)",
            r"(garrafa [a-zà-ú\s]+)",
            r"(escultura [a-zà-ú\s]+)",
        ]
        for pat in product_patterns:
            m = re.search(pat, low)
            if m:
                prod_name = m.group(1).strip()
                custom_tripo.append(
                    CustomTripoItem(
                        name=prod_name,
                        prompt=f"High detail 3D studio product model of {prod_name}, clean topology, PBR materials",
                        placement="balcao",
                    )
                )

        return StandBriefing(
            client_name=client_name,
            slug=_slugify(client_name),
            width_m=width_m,
            depth_m=depth_m,
            height_m=3.0,
            stand_type=stand_type,
            primary_color=primary_color,
            accent_color=accent_color,
            brand_tagline=client_name,
            furniture_items=furniture,
            custom_tripo_items=custom_tripo,
            raw_demand=raw_text,
        )
