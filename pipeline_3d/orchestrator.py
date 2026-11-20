import json
import sys
from pathlib import Path
from typing import Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents.art_director import ArtDirectorAgent
from agents.ceo_judge import CEOJudgeAgent
from agents.intake_reader import IntakeReaderAgent
from agents.publisher import PublisherAgent
from agents.scene_builder import SceneBuilderAgent
from config import EXPO_FILA_DIR, MAX_BUILD_ITERATIONS


class PipelineOrchestrator:
    """Coordinates 5 Agents: Intake -> ArtDirector -> SceneBuilder <-> CEOJudge (>= 80%) -> Publisher."""

    def __init__(self):
        self.intake = IntakeReaderAgent()
        self.art_director = ArtDirectorAgent()
        self.builder = SceneBuilderAgent(catalog=self.intake.catalog)
        self.ceo = CEOJudgeAgent()
        self.publisher = PublisherAgent()

    def process_demand(
        self,
        raw_text: str,
        use_llm: bool = True,
        render_views: bool = True,
        validate_url: Optional[str] = None,
        reference_image: str = "",
    ) -> Dict:
        brief = self.intake.parse(raw_text, use_llm=use_llm)

        job_dir = EXPO_FILA_DIR / "em_producao" / brief.slug
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / "briefing.json").write_text(
            json.dumps(brief.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        corrections = []
        build_result = {}
        verdict = None

        for attempt in range(1, MAX_BUILD_ITERATIONS + 1):
            attempt_dir = job_dir / f"v{attempt}"
            arch_plan = self.art_director.plan(
                brief,
                corrections=corrections,
                raw_text=raw_text,
                reference_image=reference_image,
            )
            build_result = self.builder.build(
                brief,
                attempt_dir,
                corrections=corrections,
                render_views=render_views,
                arch_plan=arch_plan.to_dict(),
            )
            verdict = self.ceo.evaluate(brief, build_result, use_llm=use_llm, reference_image=reference_image)
            print(f"[Attempt {attempt}/{MAX_BUILD_ITERATIONS}] {verdict.summary}")

            if verdict.approved:
                break
            corrections = verdict.corrections

        if not verdict or not verdict.approved:
            return {
                "status": "revisao_manual",
                "slug": brief.slug,
                "score": verdict.score if verdict else 0.0,
                "corrections": verdict.corrections if verdict else [],
                "job_dir": str(job_dir),
            }

        pub_result = self.publisher.publish(
            brief=brief,
            raw_glb_path=Path(build_result["glb_path"]),
            ceo_score=verdict.score,
            validate_url=validate_url,
            renders=build_result.get("renders", []),
        )

        prontos_dir = EXPO_FILA_DIR / "prontos" / brief.slug
        prontos_dir.mkdir(parents=True, exist_ok=True)
        (prontos_dir / "resultado.json").write_text(
            json.dumps({"briefing": brief.to_dict(), "verdict_score": verdict.score, "publish": pub_result}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        return {
            "status": "publicado",
            "slug": brief.slug,
            "score": verdict.score,
            "demo_url": pub_result["demo_url"],
            "presentation_url": pub_result.get("presentation_url", ""),
            "persisted_dataset": pub_result.get("persisted_dataset", False),
            "firestore_registered": pub_result.get("firestore_registered", False),
            "final_glb": pub_result["final_glb"],
            "size_kb": pub_result["size_kb"],
            "compressed": pub_result["compressed"],
        }


if __name__ == "__main__":
    sample = " ".join(sys.argv[1:]) or (
        "Stand de esquina 4x3m para a marca Café Imperial, cores marrom e dourado, "
        "com 1 balcão vitrine, 2 banquetas pretas e uma máquina de café expresso exclusiva."
    )
    orch = PipelineOrchestrator()
    res = orch.process_demand(sample, use_llm=False, render_views=True)
    print(json.dumps(res, indent=2, ensure_ascii=False))
