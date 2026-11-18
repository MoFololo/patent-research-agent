"""Conservative lexical evidence checks, independent of retrieval scores/labels.

These are auditable matching heuristics, not entailment or legal judgments.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Protocol

from patent_agent.bm25 import tokenize

METHOD = "lexical-facets-v1"
STOP = set("a an the and or of to in on at by with as is are be being been it its that this these those "
           "comprising comprises comprise wherein having has have includes include including provided "
           "method methods system systems apparatus device devices means configured based using use "
           "management control structure structures process processes for during within inside across between".split())
# Deliberately short, explicit equivalences, never learned from benchmark labels.
GROUPS = (
    "battery batteries", "thermal heat cooling cool temperature", "charge charging charged",
    "electrode electrodes", "electrolyte electrolytes", "cell cells", "sensor sensors sensing",
    "detect detecting detection detected", "track tracking tracked", "image images imaging",
    "object objects", "frame frames", "train trained training", "classify classifying classification",
    "encrypt encrypted encryption", "authenticate authentication authenticated",
    "network networks", "transmit transmitting transmitted transmission", "antenna antennas",
    "robot robotically robotic robotics", "grip gripping gripper", "force forces",
    "monitor monitoring monitored", "noninvasive noninvasively", "endoscope endoscopic",
    "allocate allocating allocation", "motion movement moving", "automate automated automation",
)
ALIASES = {word: group.split()[0] for group in GROUPS for word in group.split()}


def terms(text: str) -> list[str]:
    return list(dict.fromkeys(ALIASES.get(t, t) for t in tokenize(text) if t not in STOP and not t.isdigit()))


@dataclass(frozen=True)
class Verification:
    relevance_status: str
    mechanism_match: bool
    purpose_or_context_match: bool
    rejection_reason: str | None
    verification_method: str
    matched_terms: list[str]
    missing_terms: list[str]
    mechanism_terms: list[str]
    context_terms: list[str]
    facet_strategy: str


class EvidenceVerifier(Protocol):
    def verify(self, query: str, excerpt: str) -> Verification: ...


class LexicalVerifier:
    def verify(self, query: str, excerpt: str) -> Verification:
        requested = terms(query)
        # Split an explicit context clause. Without one, use first content term
        # as an entity/context anchor; this fallback is intentionally transparent.
        parts = re.split(r"\b(?:during|for|using|within|inside|across|between)\b", query, maxsplit=1, flags=re.I)
        if len(parts) == 2 and terms(parts[0]) and terms(parts[1]):
            mechanism, context = terms(parts[0]), terms(parts[1])
            strategy = "explicit_context_clause"
        else:
            context, mechanism = requested[:1], requested[1:]
            strategy = "first_content_term_anchor"
        present = set(terms(excerpt))
        matched = sorted(set(requested) & present)
        missing = sorted(set(requested) - present)
        mechanism_hits = len(set(mechanism) & present)
        mechanism_match = bool(mechanism) and mechanism_hits >= max(min(2, len(mechanism)), math.ceil(len(mechanism) / 2))
        context_match = bool(context) and len(set(context) & present) >= math.ceil(len(context) / 2)
        reason = None
        # No title or score enters this check; two independent informative terms
        # are required even for a one-word query (which therefore abstains).
        if len(requested) < 2:
            reason = "query_has_fewer_than_two_informative_terms"
        elif re.search(r"\b(no|not|without|never|excluding)\b", query + " " + excerpt, re.I):
            reason = "negation_requires_manual_review"
        elif not mechanism_match:
            reason = "insufficient_mechanism_terms"
        elif not context_match:
            reason = "insufficient_purpose_or_context_terms"
        elif len(matched) < 2:
            reason = "insufficient_distinct_terms"
        status = "rejected" if reason else ("partial" if missing else "direct")
        return Verification(status, mechanism_match, context_match, reason, METHOD,
                            matched, missing, mechanism, context, strategy)
