"""Load the UGV mission-planning ontology and Scenario 1 individuals into Fuseki.

Both Protégé exports are RDF/XML and go in unchanged, each into its own named graph:

- the ontology REPLACES the schema graph (urn:is2:graph:schema)
- Scenario 1 REPLACES its staging graph (urn:is2:graph:staging:scenario-1)

A staging graph is one self-contained submission: briefs, missions, tasks, areas,
the vehicle profile and snapshot. The saved CQ queries read the schema and
Scenario 1 staging graphs merged (see kg_query.CQ_GRAPHS). Draft, index and
active graphs, and the demo graphs used by client.py/smoke.py, are not touched.

Pass --drop-default once to empty the default graph left by older versions of
this loader, which put both files there.
"""
import argparse
from pathlib import Path

from kg.client import ROOT, SCENARIO_1_STAGING, SCHEMA_GRAPH, put_graph, query, update

DOCS = ROOT.parents[1] / "docs" / "knowledge"
ONTOLOGY = DOCS / "UGV_Mission_Planning_Ontology.rdf"
SCENARIO = DOCS / "UGV_Scenario_1_Individuals.rdf"
RDF_XML = "application/rdf+xml"


def triple_count(graph=None):
    where = "{ ?s ?p ?o }" if graph is None else f"{{ GRAPH <{graph}> {{ ?s ?p ?o }} }}"
    rows = query(f"SELECT (COUNT(*) AS ?n) WHERE {where}")["results"]["bindings"]
    return int(rows[0]["n"]["value"])


def load(ontology=ONTOLOGY, scenario=SCENARIO, staging=SCENARIO_1_STAGING):
    """Replace the schema and staging graphs; return their triple counts."""
    put_graph(SCHEMA_GRAPH, Path(ontology).read_bytes(), RDF_XML)
    put_graph(staging, Path(scenario).read_bytes(), RDF_XML)
    return {SCHEMA_GRAPH: triple_count(SCHEMA_GRAPH), staging: triple_count(staging)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ontology", default=ONTOLOGY, type=Path)
    parser.add_argument("--scenario", default=SCENARIO, type=Path)
    parser.add_argument("--staging", default=SCENARIO_1_STAGING,
                        help="staging graph IRI for the scenario file")
    parser.add_argument("--drop-default", action="store_true",
                        help="also empty the default graph (one-time migration)")
    args = parser.parse_args()
    for graph, count in load(args.ontology, args.scenario, args.staging).items():
        print(f"Loaded {count} triples into {graph}")
    if args.drop_default:
        before = triple_count()
        update("DROP SILENT DEFAULT")
        print(f"Removed {before} triples from the default graph")


if __name__ == "__main__":
    main()
