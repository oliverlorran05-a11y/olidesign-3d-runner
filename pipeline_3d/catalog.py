import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
from config import BIBLIOTECA_DIR, CATALOG_JSON


@dataclass
class FurnitureItem:
    id: str
    nome: str
    categoria: str
    width: float   # L (meters)
    depth: float   # P (meters)
    height: float  # A (meters)
    tris: int
    glb_path: Path

    def exists(self) -> bool:
        return self.glb_path.exists()


class FurnitureCatalog:
    """Indexes and queries OliDesign's real furniture GLB library."""

    def __init__(self, catalog_path: Path = CATALOG_JSON, lib_dir: Path = BIBLIOTECA_DIR):
        self.catalog_path = Path(catalog_path)
        self.lib_dir = Path(lib_dir)
        self.items: List[FurnitureItem] = []
        self._load()

    def _load(self) -> None:
        if not self.catalog_path.exists():
            raise FileNotFoundError(f"Catalogo nao encontrado: {self.catalog_path}")
        with open(self.catalog_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.items = [
            FurnitureItem(
                id=entry["id"],
                nome=entry["nome"],
                categoria=entry.get("categoria", "outros").lower(),
                width=float(entry.get("L", 0.5)),
                depth=float(entry.get("P", 0.5)),
                height=float(entry.get("A", 0.8)),
                tris=int(entry.get("tris", 0)),
                glb_path=self.lib_dir / entry["arquivo"],
            )
            for entry in raw
        ]

    def get_by_id(self, item_id: str) -> Optional[FurnitureItem]:
        for item in self.items:
            if item.id == item_id:
                return item
        return None

    def categories(self) -> List[str]:
        return sorted({item.categoria for item in self.items})

    def search(
        self,
        query: str = "",
        categoria: Optional[str] = None,
        max_width: Optional[float] = None,
        only_existing: bool = True,
    ) -> List[FurnitureItem]:
        q = query.lower().strip()
        results: List[FurnitureItem] = []
        for item in self.items:
            if only_existing and not item.exists():
                continue
            if categoria and item.categoria != categoria.lower():
                continue
            if max_width is not None and item.width > max_width:
                continue
            if q and q not in item.nome.lower() and q not in item.id.lower() and q not in item.categoria:
                continue
            results.append(item)
        return results

    def summary_for_prompt(self, limit: int = 40) -> str:
        lines = []
        for item in self.items[:limit]:
            lines.append(
                f"- {item.id} | cat={item.categoria} | {item.width:.2f}x{item.depth:.2f}x{item.height:.2f}m | {item.nome}"
            )
        return "\n".join(lines)
