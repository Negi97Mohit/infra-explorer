"""Build a versioned HEP benchmark dataset from live INSPIRE-HEP / scientific API records."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import structlog

from infrascape.config import Settings, get_settings
from infrascape.db import Database
from infrascape.models import Publication, SearchFilters
from infrascape.services.literature import LiteratureService

logger = structlog.get_logger(__name__)

DATASET_VERSION = "1.0.0"
DEFAULT_DATASETS_DIR = Path(__file__).resolve().parents[2] / "eval" / "datasets"


@dataclass(frozen=True)
class QueryBuildSpec:
    query_id: str
    nl_query: str
    inspire_query: str
    collaboration: str | None = None


QUERY_SPECS: list[QueryBuildSpec] = [
    QueryBuildSpec(
        query_id="q01",
        nl_query="discovery of a scalar boson around 125 GeV by ATLAS at the LHC",
        inspire_query="observation new particle higgs boson and cn ATLAS",
        collaboration="ATLAS",
    ),
    QueryBuildSpec(
        query_id="q02",
        nl_query="evidence for a 125 GeV Higgs boson in proton collisions measured by CMS",
        inspire_query="observation new boson mass 125 and cn CMS",
        collaboration="CMS",
    ),
    QueryBuildSpec(
        query_id="q03",
        nl_query="non-perturbative lattice QCD calculations of low-energy hadronic parameters and strong coupling",
        inspire_query="t FLAG and lattice",
    ),
    QueryBuildSpec(
        query_id="q04",
        nl_query="graph neural networks for charged particle track reconstruction in silicon detectors",
        inspire_query="graph neural network track reconstruction",
    ),
    QueryBuildSpec(
        query_id="q05",
        nl_query="deep learning and transformer architectures for jet tagging at hadron colliders",
        inspire_query="jet tagging transformer or attention",
    ),
    QueryBuildSpec(
        query_id="q06",
        nl_query="Monte Carlo toolkit for simulating particle interactions with detector geometry",
        inspire_query="t Geant4 simulation",
    ),
    QueryBuildSpec(
        query_id="q07",
        nl_query="direct search for weakly interacting massive particle dark matter scattering off xenon nuclei",
        inspire_query="dark matter xenon wimp and cn XENON",
    ),
    QueryBuildSpec(
        query_id="q08",
        nl_query="interferometric detection of gravitational waves from inspiraling binary black holes",
        inspire_query="t gravitational waves binary black hole and cn LIGO",
    ),
    QueryBuildSpec(
        query_id="q09",
        nl_query="global QCD determination of proton parton distribution functions using neural parameterization",
        inspire_query="parton distribution and NNPDF",
    ),
    QueryBuildSpec(
        query_id="q10",
        nl_query="long-baseline accelerator neutrino oscillation measurement probing CP violation phase",
        inspire_query="neutrino oscillation CP and cn T2K",
    ),
    QueryBuildSpec(
        query_id="q11",
        nl_query="measurement of top quark pair production cross section at 13 TeV center of mass energy",
        inspire_query="t top quark pair production cross section 13 TeV",
    ),
    QueryBuildSpec(
        query_id="q12",
        nl_query="Higgs decay to four leptons via Z boson pair at the Large Hadron Collider",
        inspire_query="higgs four leptons ZZ* 125",
    ),
]


async def build_benchmark_dataset(
    output_dir: Path = DEFAULT_DATASETS_DIR,
    *,
    settings: Settings | None = None,
) -> dict[str, object]:
    """Fetch real scientific publications from INSPIRE-HEP to build hep_corpus.jsonl & hep_queries.jsonl."""
    cfg = settings or get_settings()
    output_dir.mkdir(parents=True, exist_ok=True)
    db = Database("sqlite:///:memory:")
    db.initialize()
    lit = LiteratureService(db=db, settings=cfg)

    corpus_by_id: dict[str, Publication] = {}
    query_records: list[dict[str, object]] = []
    created_at = datetime.now(UTC).isoformat()

    try:
        for spec in QUERY_SPECS:
            raw_res = await lit.inspire.search_literature(
                SearchFilters(
                    q=spec.inspire_query,
                    sort="citations",
                    page=1,
                    page_size=6,
                ),
                page=1,
                page_size=6,
            )
            relevance: dict[str, int] = {}
            evidence_titles: dict[str, str] = {}
            for rank_idx, pub in enumerate(raw_res.items):
                if not pub.title.strip():
                    continue
                corpus_by_id.setdefault(pub.canonical_id, pub)
                grade = 2 if rank_idx < 2 else 1
                relevance[pub.canonical_id] = grade
                evidence_titles[pub.canonical_id] = pub.title

            query_records.append(
                {
                    "query_id": spec.query_id,
                    "query": spec.nl_query,
                    "dataset_version": DATASET_VERSION,
                    "provenance": {
                        "source": "inspire-hep",
                        "inspire_query": spec.inspire_query,
                        "sort": "citations",
                        "retrieved_at": created_at,
                        "judgment_method": (
                            "Pooled live INSPIRE-HEP literature query ordered by citation count; "
                            "top 2 returned topic records assigned grade=2, remaining pooled hits "
                            "from the same topic query assigned grade=1, non-matching topics=0."
                        ),
                    },
                    "relevance": relevance,
                    "relevant_titles": evidence_titles,
                }
            )
            logger.info(
                "eval.dataset_query_collected",
                query_id=spec.query_id,
                hits=len(relevance),
            )
    finally:
        await lit.aclose()
        db.close()

    corpus_path = output_dir / "hep_corpus.jsonl"
    queries_path = output_dir / "hep_queries.jsonl"
    manifest_path = output_dir / "manifest.json"

    with corpus_path.open("w", encoding="utf-8") as fh:
        for pub in corpus_by_id.values():
            fh.write(pub.model_dump_json() + "\n")

    with queries_path.open("w", encoding="utf-8") as fh:
        for qrec in query_records:
            fh.write(json.dumps(qrec, ensure_ascii=False) + "\n")

    manifest = {
        "dataset_name": "infrascape_hep_retrieval_v1",
        "dataset_version": DATASET_VERSION,
        "created_at": created_at,
        "primary_source": "INSPIRE-HEP API (https://inspirehep.net/api/literature)",
        "document_count": len(corpus_by_id),
        "query_count": len(query_records),
        "with_abstract_count": sum(
            1 for p in corpus_by_id.values() if p.abstract and p.abstract.strip()
        ),
        "total_positive_judgments": sum(len(q["relevance"]) for q in query_records),  # type: ignore[arg-type]
        "corpus_file": str(corpus_path.name),
        "queries_file": str(queries_path.name),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    manifest = asyncio.run(build_benchmark_dataset())
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
