"""T36. Resolve only within a server-authorized snapshot of the pilot curriculum."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from uuid import UUID

from sqlalchemy import Connection, text

from memora.modules.embeddings.client import (
    DEFAULT_MODEL_KEY,
    bound_fragment,
    content_hash,
    validate_vector,
)

# Versioned separately from extractor confidence. See the T36 evaluation report.
POLICY = "physics-retrieval-v2"
MIN_SIMILARITY = 0.35
MIN_MARGIN = 0.075


class Status(StrEnum):
    RESOLVED = "resolved"
    VERIFY = "requires_verification"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Match:
    concept_id: UUID
    version_id: UUID
    code: str
    objective_id: UUID
    exact: bool
    similarity: float | None
    edges: tuple[UUID, ...]

    @property
    def pair(self) -> tuple[UUID, UUID]:
        return self.concept_id, self.version_id


@dataclass(frozen=True)
class Resolution:
    status: Status
    reason: str
    ranked: tuple[Match, ...]
    model: str | None

    @property
    def winner(self) -> Match | None:
        return self.ranked[0] if self.status == Status.RESOLVED else None

    def evidence(self) -> dict:
        first = self.ranked[0] if self.ranked else None
        return {
            "policy": POLICY,
            "status": self.status.value,
            "reason": self.reason,
            "model": self.model,
            "semantic_available": self.model is not None,
            "similarity": first.similarity if first else None,
            "objective": str(first.objective_id) if first else None,
            "edges": [str(x) for x in first.edges[:3]] if first else [],
        }


def normalize(value: str) -> str:
    return " ".join(value.split()).casefold()


# One approved version per identity in this curriculum, with a deterministic
# objective locator. Never take a global nearest neighbour and filter afterwards.
_CATALOG = """
WITH eligible AS (
 SELECT DISTINCT ON (c.id) c.id AS concept_id, cv.id AS concept_version_id,
        c.stable_code, cv.title, cv.definition, lo.id AS objective_id
 FROM curriculum_versions cur
 JOIN subjects s ON s.id=cur.subject_id
 JOIN learning_objectives lo ON lo.curriculum_version_id=cur.id
 JOIN concept_objective_maps m ON m.learning_objective_id=lo.id
 JOIN concept_versions cv ON cv.id=m.concept_version_id
 JOIN concepts c ON c.id=cv.concept_id AND c.subject_id=cur.subject_id
 WHERE cur.id=:curriculum AND s.id=:subject
   AND cur.status='approved' AND s.status='approved' AND lo.status='approved'
   AND (cur.valid_from IS NULL OR cur.valid_from<=CURRENT_DATE)
   AND (cur.valid_to IS NULL OR cur.valid_to>=CURRENT_DATE)
   AND c.status='approved' AND cv.content_status='approved'
 ORDER BY c.id,cv.version_no DESC,m.coverage_weight DESC,lo.id
)
"""


@dataclass
class Catalog:
    aliases: list[dict]
    versions: dict[UUID, dict]
    edges: list[dict]

    @classmethod
    def load(cls, connection: Connection, update: dict):
        """Only called with the DB row from the owned update or its worker lease."""
        params = {"curriculum": update["curriculum_version_id"], "subject": update["subject_id"]}
        rows = (
            connection.execute(
                text(
                    _CATALOG
                    + """
            SELECT e.*, ca.alias_text,ca.is_preferred,ca.alias_type
            FROM eligible e LEFT JOIN concept_aliases ca
            ON ca.concept_version_id=e.concept_version_id
            ORDER BY ca.is_preferred DESC,e.stable_code,ca.id
        """
                ),
                params,
            )
            .mappings()
            .all()
        )
        versions = {r["concept_version_id"]: dict(r) for r in rows}
        aliases = [dict(r) for r in rows if r["alias_text"]]
        edges = connection.execute(
            text(
                _CATALOG
                + """
            SELECT g.id,g.from_concept_version_id AS src,g.to_concept_version_id AS dst,
                   g.edge_type AS kind
            FROM concept_edges g JOIN eligible a ON g.from_concept_version_id=a.concept_version_id
            JOIN eligible b ON g.to_concept_version_id=b.concept_version_id
            WHERE g.status='approved' AND g.valid_from <= now()
              AND (g.valid_to IS NULL OR g.valid_to>now())
            ORDER BY g.id
        """
            ),
            params,
        ).mappings()
        return cls(aliases, versions, [dict(edge) for edge in edges])

    def exact(self, phrase: str) -> set[UUID]:
        term = normalize(phrase)
        return {
            row["concept_version_id"]
            for row in self.aliases
            if normalize(row["alias_text"]) == term
        } | {vid for vid, row in self.versions.items() if normalize(row["title"]) == term}

    def valid_pair(self, concept, version) -> bool:
        try:
            row = self.versions.get(UUID(str(version)))
            return row is not None and row["concept_id"] == UUID(str(concept))
        except ValueError:
            return False

    def similarities(self, connection: Connection, vector: list[float]) -> dict[UUID, float]:
        values = validate_vector(vector)
        if not any(values) or not self.versions:
            return {}
        rows = connection.execute(
            text("""
            SELECT concept_version_id,content_hash,
              1-(embedding <=> CAST(:query AS vector)) AS score
            FROM concept_embeddings
            WHERE model_key=:model AND concept_version_id=ANY(CAST(:versions AS uuid[]))
        """),
            {"model": DEFAULT_MODEL_KEY, "versions": list(self.versions), "query": str(values)},
        )
        scores = {}
        for vid, digest, score in rows:
            row = self.versions[vid]
            body = f"{row['title']}: {row['definition']}".strip(": ")
            if content_hash(bound_fragment(body)) == digest and isfinite(score):
                scores[vid] = score
        return scores

    def conflicting_versions(self, versions: set[UUID]) -> set[UUID]:
        conflicts = set()
        for edge in self.edges:
            if (
                edge["kind"] in ("contradicts", "misconception_about")
                and edge["src"] in versions
                and edge["dst"] in versions
            ):
                conflicts.update((edge["src"], edge["dst"]))
        return conflicts

    def resolve(
        self,
        phrase: str,
        *,
        scores: dict[UUID, float] | None = None,
        context: frozenset[UUID] = frozenset(),
        proposed: tuple | None = None,
        uncertain: bool = False,
    ) -> Resolution:
        """Use direct active graph edges only. Context contains resolved version IDs."""
        if proposed is not None and not self.valid_pair(*proposed):
            return Resolution(Status.REJECTED, "invalid_pair", (), None)
        exact = self.exact(phrase)
        if proposed and UUID(str(proposed[1])) not in exact:
            return Resolution(Status.REJECTED, "mismatched_pair", (), None)
        scores = {
            vid: score
            for vid, score in (scores or {}).items()
            if vid in self.versions and isfinite(score) and -1.000001 <= score <= 1.000001
        }
        ids = (exact | scores.keys()) & self.versions.keys()
        support = {v: [] for v in ids}
        conflicts = set()
        for edge in self.edges:
            a, b = edge["src"], edge["dst"]
            for vid, other in ((a, b), (b, a)):
                if vid in ids and other in context and other in self.versions:
                    if edge["kind"] in ("contradicts", "misconception_about"):
                        conflicts.add(vid)
                    else:
                        support[vid].append(edge["id"])
        ranked = [
            Match(
                self.versions[v]["concept_id"],
                v,
                self.versions[v]["stable_code"],
                self.versions[v]["objective_id"],
                v in exact,
                scores.get(v),
                tuple(support[v]),
            )
            for v in ids
        ]
        ranked.sort(
            key=lambda m: (
                not m.exact,
                -(m.similarity if m.similarity is not None else -1),
                -len(m.edges),
                m.code,
                str(m.version_id),
            )
        )

        def result(status, reason):
            return Resolution(
                status, reason, tuple(ranked[:5]), DEFAULT_MODEL_KEY if scores else None
            )

        if not ranked or not normalize(phrase):
            return result(Status.VERIFY, "unsupported")
        first = ranked[0]
        if first.version_id in conflicts:
            return result(Status.VERIFY, "contradiction")
        if uncertain:
            return result(Status.VERIFY, "uncertain_source")
        if (
            len(exact) > 1
            and first.edges
            and not any(m.exact and m.edges for m in ranked[1:])
            and proposed is None
        ):
            return result(Status.RESOLVED, "graph_supported_alias")
        if len(exact) > 1 or len(normalize(phrase)) <= 1:
            return result(Status.VERIFY, "ambiguous")
        if first.exact:
            return result(Status.RESOLVED, "exact")
        if not self.versions.keys() <= scores.keys():
            return result(Status.VERIFY, "incomplete_index")
        if first.similarity is None or first.similarity < MIN_SIMILARITY:
            return result(Status.VERIFY, "insufficient_similarity")
        if len(ranked) < 2 or first.similarity - ranked[1].similarity < MIN_MARGIN:
            return result(Status.VERIFY, "ambiguous")
        return result(Status.RESOLVED, "semantic")
