"""Run three fixed public queries offline; never read benchmark labels or overwrite reports."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from patent_agent.research import render_markdown, run_research

CASES = (
    ("battery", "battery thermal management during charging"),
    ("video", "detecting and tracking objects across video image frames"),
    ("security", "secure authentication and encrypted communication between network devices"),
)


def run_demos(*, data_dir: Path, output_prefix: Path) -> list[dict]:
    artifacts = (PROJECT_ROOT / "artifacts").resolve()
    paths = [(slug, query, Path(str(output_prefix) + f"_{slug}.json").resolve(),
              Path(str(output_prefix) + f"_{slug}.md").resolve()) for slug, query in CASES]
    for _, _, jp, mp in paths:
        for path in (jp, mp):
            if not path.is_relative_to(artifacts):
                raise ValueError("Demo outputs must be within project artifacts/")
            if path.exists():
                raise ValueError("Demo output already exists; choose a fresh --output-prefix")
    # Finish computation before creating reports; exclusive writes also protect against races.
    results = [(query, jp, mp, run_research(query=query, data_dir=data_dir,
                retriever="bm25", verification_mode="off", candidate_k=20, top_k=5))
               for _, query, jp, mp in paths]
    summary = []
    for query, jp, mp, report in results:
        for path, content in ((jp, json.dumps(report, ensure_ascii=False, indent=2) + "\n"),
                              (mp, render_markdown(report))):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as stream:
                stream.write(content)
        summary.append({"query": query, "patent_candidates": len(report["patent_candidates"]),
                        "candidate_passages": len(report["candidate_passages"]),
                        "json_output": str(jp), "markdown_output": str(mp), "verification_mode": "off"})
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=PROJECT_ROOT / "data/public_patents_v2/pilot")
    unique = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid4().hex[:8]
    parser.add_argument("--output-prefix", type=Path, default=PROJECT_ROOT / "artifacts" / ("demo_" + unique),
                        help="Path prefix within artifacts/; existing reports are refused")
    args = parser.parse_args()
    try:
        summary = run_demos(data_dir=args.data_dir, output_prefix=args.output_prefix)
    except (ValueError, OSError, RuntimeError):
        # Do not print dataset contents or service responses.
        parser.exit(1, "Demo failed: validate public dataset and choose unused output paths within artifacts/.\n")
    print(json.dumps({"query_count": len(summary), "retriever": "bm25", "verifier_used": False,
                      "cases": summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
