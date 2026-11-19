"""Deterministic Markdown rendering, with raw source excerpts preserved."""
import json
import re
from urllib.parse import quote
from patent_agent.report_types import ResearchReport


def _escape(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()<>#+.!|~-])", r"\\\1", text)


def render_markdown(report: ResearchReport) -> str:
    config = report["configuration"]
    lines = ["# Public Patent Candidate Research Report", "", "## Research query", "",
             _escape(report["query"]), "", "## Scope and method", "",
             "Dataset: " + _escape(config["dataset"]), "",
             f"Retrieval: {report['retrieval_method']}; verification mode: {report['verification_mode']}.", "",
             f"Patent candidates: {len(report['patent_candidates'])} (limit {config['candidate_k']}); "
             f"ranked body passages: {config['chunk_count']}; selected passages: "
             f"{len(report['candidate_passages'])} (limit {config['top_k']}).", "",
             "Scores indicate ranking only, never legal or technical relevance probability. "
             "Matched query terms explain lexical overlap only, not confirmed relevance.", "",
             "Search is limited to the local dataset; no external patent databases, web or paper search.", "",
             "Status: " + report["report_status"], ""]
    if report["verification_mode"] == "lexical":
        lines += ["Experimental heuristic: true. lexical-facets-v1 results have not been verified "
                  "by a human patent professional; direct/partial are lexical diagnostics only.", ""]
    lines += ["## Candidate patents", ""]
    for item in report["patent_candidates"]:
        lines += [f"- {_escape(item['title'])} — {_escape(item['patent_id'])}; "
                  f"patent-stage rank {item['patent_stage_rank']}, score {item['patent_stage_score']:.8g}; "
                  f"[Public source](<{quote(item['source_url'], safe=':/?=&%#@+;,')}>)"]
    lines += ["", "## Candidate passages", ""]
    for item in report["candidate_passages"]:
        lines += [f"### {item['rank']}. {_escape(item['title'])}", "",
                  f"Patent: {_escape(item['patent_id'])} | Section: {item['section']}", "",
                  f"[Public source](<{quote(item['source_url'], safe=':/?=&%#@+;,')}>)", "",
                  f"Chunk: `{item['chunk_id']}` | Source span: [{item['source_start']}, {item['source_end']}) "
                  "(Unicode code points in source section)", "",
                  f"Patent stage: rank {item['patent_stage_rank']}, score {item['patent_stage_score']:.8g}; "
                  f"passage stage: rank {item['passage_stage_rank']}, score {item['passage_stage_score']:.8g}", "",
                  f"verification_status: {item['verification_status']} | "
                  f"verification_method: {item['verification_method']}", "",
                  _escape(item['match_explanation']), ""]
        if item.get("experimental_heuristic"):
            lines += ["experimental_heuristic: true; no professional verification.", ""]
        # Dynamic fences preserve raw excerpts (including Markdown) verbatim.
        fence = '`' * max(3, 1 + max((len(m) for m in re.findall(r'`+', item['excerpt'])), default=0))
        lines += [fence + "text", item["excerpt"], fence, ""]
    if not report["candidate_passages"]:
        lines += [report["report_status"] + ": No candidate passages selected within this search scope.", ""]
    lines += ["## Search limitations", ""] + ["- " + text for text in report["limitations"]]
    lines += ["", "## Run configuration", "", "```json",
              json.dumps({"configuration": config, "run_metadata": report["run_metadata"]},
                         indent=2, ensure_ascii=False), "```", ""]
    return "\n".join(lines)
