"""Jena starter demo: demonstration graphs, SHACL publication and task lookup.

Separate from the UGV mission-planning graphs. Bootstrap REPLACES the demo
schema/staging/accepted/inferred graphs; use a disposable dataset.
"""
import re
from pathlib import Path

import requests
from rdflib import Graph, Namespace

from kg.client import BASE, put_graph, query, update

HERE = Path(__file__).resolve().parent
NS = "https://example.org/local-ai/"
SCHEMA = NS + "graph/schema"
ACCEPTED = NS + "graph/accepted"
INFERRED = NS + "graph/inferred"
STAGING = NS + "graph/staging"
SH = Namespace("http://www.w3.org/ns/shacl#")


def validate_graph(iri):
    response = requests.post(
        BASE + "/shacl", params={"graph": iri},
        data=(HERE / "shapes.ttl").read_bytes(),
        headers={"Content-Type": "text/turtle", "Accept": "text/turtle"},
        timeout=(3, 10)
    )
    response.raise_for_status()
    report = Graph().parse(data=response.text, format="turtle")
    values = [v.toPython() for v in report.objects(None, SH.conforms)]
    if values != [True]:
        raise ValueError("SHACL rejected the graph:\n" + response.text)
    return True


def classify_update():
    # Restricted subclass closure, NOT a complete RDFS or OWL reasoner.
    # One update request publishes accepted data and refreshed classifications.
    return f"""PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
COPY GRAPH <{STAGING}> TO GRAPH <{ACCEPTED}>;
CLEAR SILENT GRAPH <{INFERRED}>;
INSERT {{ GRAPH <{INFERRED}> {{ ?item a ?parent }} }}
WHERE {{
  GRAPH <{ACCEPTED}> {{ ?item a ?child }}
  GRAPH <{SCHEMA}> {{ ?child rdfs:subClassOf+ ?parent }}
  FILTER NOT EXISTS {{ GRAPH <{ACCEPTED}> {{ ?item a ?parent }} }}
}}
"""


def load_demo():
    # This bootstrap REPLACES schema/staging/accepted/inferred demo graphs.
    # Single trusted writer; see guide for multi-writer transaction requirements.
    put_graph(SCHEMA, (HERE / "ontology.ttl").read_text())
    put_graph(STAGING, (HERE / "facts.ttl").read_text())
    validate_graph(STAGING)
    update(classify_update())


def lookup_task(task_id):
    if not isinstance(task_id, str) or not re.fullmatch(r"task[0-9]{1,8}", task_id):
        raise ValueError("task_id must be task followed by 1–8 digits")
    # Only the validated identifier is interpolated; no free-form SPARQL input.
    return query(f"""
PREFIX ex: <{NS}>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT DISTINCT ?type ?label ?status ?evidence
WHERE {{
  VALUES ?typeGraph {{ <{ACCEPTED}> <{INFERRED}> }}
  GRAPH ?typeGraph {{ ex:{task_id} a ?type }}
  GRAPH <{ACCEPTED}> {{
    ex:{task_id} rdfs:label ?label ; ex:status ?status ; ex:supportedBy ?evidence .
  }}
}} ORDER BY ?type LIMIT 20
""")


if __name__ == "__main__":
    import json
    load_demo()
    print(json.dumps(lookup_task("task1"), indent=2))
