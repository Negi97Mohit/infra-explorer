"""Shared realistic fixtures for scientific literature providers."""

INSPIRE_LITERATURE_HIT = {
    "id": "1124337",
    "metadata": {
        "control_number": 1124337,
        "titles": [{"title": "Observation of a new particle in the search for the Standard Model Higgs boson with the ATLAS detector at the LHC"}],
        "abstracts": [{"value": "A search for the Standard Model Higgs boson in proton-proton collisions with the ATLAS detector at the LHC is presented."}],
        "authors": [
            {
                "full_name": "Aad, Georges",
                "ids": [
                    {"schema": "INSPIRE BAI", "value": "G.Aad.1"},
                    {"schema": "ORCID", "value": "0000-0001-1234-5678"},
                ],
                "record": {"$ref": "https://inspirehep.net/api/authors/1010001"},
                "affiliations": [
                    {
                        "value": "CPPM, Aix-Marseille U.",
                        "record": {"$ref": "https://inspirehep.net/api/institutions/903001"},
                    }
                ],
            }
        ],
        "collaborations": [{"value": "ATLAS"}],
        "dois": [{"value": "10.1016/j.physletb.2012.08.020"}],
        "arxiv_eprints": [{"value": "1207.7214", "categories": ["hep-ex"]}],
        "publication_info": [
            {
                "journal_title": "Phys.Lett.B",
                "journal_volume": "716",
                "page_start": "1",
                "page_end": "29",
                "year": 2012,
            }
        ],
        "earliest_date": "2012-07-31",
        "document_type": ["article"],
        "citation_count": 15200,
        "citation_count_without_self_citations": 14800,
        "inspire_categories": [{"term": "Experiment-HEP"}],
        "keywords": [{"value": "Higgs particle"}, {"value": "ATLAS"}],
        "documents": [{"url": "https://arxiv.org/pdf/1207.7214", "fulltext": True}],
        "references": [
            {
                "record": {"$ref": "https://inspirehep.net/api/literature/451647"},
                "reference": {
                    "label": "1",
                    "title": {"title": "Broken Symmetries and the Masses of Gauge Bosons"},
                    "authors": [{"full_name": "Higgs, Peter W."}],
                    "dois": ["10.1103/PhysRevLett.13.508"],
                    "publication_info": {"year": 1964},
                },
            }
        ],
    },
}

ARXIV_ATOM_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"
      xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"
      xmlns:arxiv="http://arxiv.org/schemas/atom">
  <opensearch:totalResults>1</opensearch:totalResults>
  <entry>
    <id>http://arxiv.org/abs/1207.7214v2</id>
    <published>2012-07-31T14:00:00Z</published>
    <title>Observation of a new particle in the search for the Standard Model Higgs boson
      with the ATLAS detector at the LHC</title>
    <summary>A search for the Standard Model Higgs boson in proton-proton collisions with the ATLAS detector at the LHC is presented in detail.</summary>
    <author>
      <name>ATLAS Collaboration</name>
      <arxiv:affiliation>CERN</arxiv:affiliation>
    </author>
    <arxiv:doi>10.1016/j.physletb.2012.08.020</arxiv:doi>
    <arxiv:journal_ref>Phys. Lett. B 716 (2012) 1-29</arxiv:journal_ref>
    <arxiv:primary_category term="hep-ex" />
    <category term="hep-ex" />
    <link href="http://arxiv.org/abs/1207.7214v2" rel="alternate" type="text/html" />
    <link title="pdf" href="http://arxiv.org/pdf/1207.7214v2" rel="related" type="application/pdf" />
  </entry>
</feed>
"""

OPENALEX_WORK = {
    "id": "https://openalex.org/W2125849102",
    "doi": "https://doi.org/10.1016/j.physletb.2012.08.020",
    "display_name": "Observation of a new particle in the search for the Standard Model Higgs boson with the ATLAS detector at the LHC",
    "publication_year": 2012,
    "publication_date": "2012-09-01",
    "type": "article",
    "cited_by_count": 16120,
    "abstract_inverted_index": {
        "Observation": [0],
        "of": [1],
        "the": [2],
        "Higgs": [3],
        "boson": [4],
        "at": [5],
        "CERN.": [6],
    },
    "authorships": [
        {
            "author": {
                "id": "https://openalex.org/A5000001",
                "display_name": "Georges Aad",
                "orcid": "https://orcid.org/0000-0001-1234-5678",
            },
            "institutions": [
                {
                    "id": "https://openalex.org/I123456",
                    "display_name": "CERN",
                    "ror": "https://ror.org/01ggx4157",
                    "country_code": "CH",
                }
            ],
        }
    ],
    "primary_location": {
        "landing_page_url": "https://doi.org/10.1016/j.physletb.2012.08.020",
        "pdf_url": "https://arxiv.org/pdf/1207.7214",
        "source": {"display_name": "Physics Letters B"},
    },
    "open_access": {"is_oa": True, "oa_url": "https://arxiv.org/pdf/1207.7214"},
    "biblio": {"volume": "716", "first_page": "1", "last_page": "29"},
    "topics": [{"display_name": "Particle physics"}, {"display_name": "Higgs boson"}],
    "referenced_works": ["https://openalex.org/W2010000001"],
    "related_works": ["https://openalex.org/W2125849103"],
}

CROSSREF_WORK = {
    "DOI": "10.1016/j.physletb.2012.08.020",
    "title": ["Observation of a new particle in the search for the Standard Model Higgs boson with the ATLAS detector at the LHC"],
    "abstract": "<jats:p>A search for the <jats:italic>Standard Model</jats:italic> Higgs boson.</jats:p>",
    "author": [
        {
            "given": "Georges",
            "family": "Aad",
            "ORCID": "http://orcid.org/0000-0001-1234-5678",
            "affiliation": [{"name": "Aix-Marseille University"}],
        }
    ],
    "published-print": {"date-parts": [[2012, 9, 17]]},
    "container-title": ["Physics Letters B"],
    "volume": "716",
    "page": "1-29",
    "publisher": "Elsevier BV",
    "type": "journal-article",
    "is-referenced-by-count": 15980,
    "reference-count": 1,
    "reference": [
        {
            "DOI": "10.1103/PhysRevLett.13.508",
            "article-title": "Broken Symmetries and the Masses of Gauge Bosons",
            "author": "P. W. Higgs",
            "year": "1964",
        }
    ],
}

INSPIRE_AUTHOR_HIT = {
    "id": "1010001",
    "metadata": {
        "control_number": 1010001,
        "name": {"preferred_name": "Georges Aad", "value": "Aad, Georges"},
        "ids": [
            {"schema": "INSPIRE BAI", "value": "G.Aad.1"},
            {"schema": "ORCID", "value": "0000-0001-1234-5678"},
        ],
        "positions": [
            {
                "institution": "CPPM, Aix-Marseille U.",
                "record": {"$ref": "https://inspirehep.net/api/institutions/903001"},
            }
        ],
        "arxiv_categories": ["hep-ex"],
    },
}

INSPIRE_INSTITUTION_HIT = {
    "id": "902725",
    "metadata": {
        "control_number": 902725,
        "legacy_ICN": "CERN",
        "institution_hierarchy": [{"name": "CERN"}],
        "addresses": [{"country": "Switzerland", "country_code": "CH", "cities": ["Geneva"]}],
        "external_system_identifiers": [{"schema": "ROR", "value": "01ggx4157"}],
        "urls": [{"value": "https://home.cern"}],
    },
}

INSPIRE_EXPERIMENT_HIT = {
    "id": "1108541",
    "metadata": {
        "control_number": 1108541,
        "legacy_name": "CERN-LHC-ATLAS",
        "long_name": "{ATLAS}",
        "experiment": {"value": "ATLAS", "short_name": "ATLAS"},
        "description": "ATLAS is one of the four major experiments at the Large Hadron Collider (LHC) at CERN.",
        "accelerator": {"value": "LHC"},
        "urls": [{"value": "https://atlas.cern", "description": "home page"}],
    },
}
