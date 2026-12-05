"""Small trusted HTTP client. Do not expose update() as an agent tool."""
import os
import re
from pathlib import Path

import requests
from rdflib import Graph, Namespace

BASE = os.environ.get("FUSEKI_URL", "http://127.0.0.1:3030/kg").rstrip("/")
ROOT = Path(__file__).resolve().parent
NS = "https://example.org/local-ai/"
SCHEMA = NS + "graph/schema"
ACCEPTED = NS + "graph/accepted"
INFERRED = NS + "graph/inferred"
STAGING = NS + "graph/staging"
SH = Namespace("http://www.w3.org/ns/shacl#")

# UGV mission-planning graphs. The default graph is not used.
# - schema: the ontology, read alongside any graph that needs class definitions.
# - staging:<name>: one self-contained submission (brief, mission, tasks, areas,
#   vehicle profile, snapshot) plus its intake reports.
# - each draft COA version is its own graph, named by the version IRI.
# - drafts: an index of draft versions, their staging graph, and review status.
# - active: approved data only, copied in when a draft is approved.
KG_GRAPH = "urn:is2:graph:"
SCHEMA_GRAPH = KG_GRAPH + "schema"
STAGING_PREFIX = KG_GRAPH + "staging:"
SCENARIO_1_STAGING = STAGING_PREFIX + "scenario-1"
DRAFT_INDEX_GRAPH = KG_GRAPH + "drafts"
ACTIVE_GRAPH = KG_GRAPH + "active"


def query(sparql, default_graphs=None):
    """Run a SELECT/ASK query. `default_graphs` merges those graphs as the query's
    default graph (SPARQL protocol default-graph-uri), so saved queries need no FROM."""
    data = {"query": sparql}
    if default_graphs:
        data["default-graph-uri"] = list(default_graphs)
    response = requests.post(
        BASE + "/sparql", data=data,
        headers={"Accept": "application/sparql-results+json"}, timeout=(3, 10)
    )
    response.raise_for_status()
    return response.json()


def update(sparql):
    response = requests.post(
        BASE + "/update", data=sparql.encode(),
        headers={"Content-Type": "application/sparql-update"}, timeout=(3, 10)
    )
    response.raise_for_status()


def _send_graph(method, iri, data, content_type):
    # iri=None targets the dataset's default graph (Graph Store Protocol ?default).
    params = {"default": ""} if iri is None else {"graph": iri}
    if isinstance(data, str):
        data = data.encode()
    response = requests.request(
        method, BASE + "/data", params=params, data=data,
        headers={"Content-Type": content_type}, timeout=(3, 30)
    )
    response.raise_for_status()


def put_graph(iri, data, content_type="text/turtle"):
    """Replace a graph's contents."""
    _send_graph("PUT", iri, data, content_type)


def get_graph(iri=None):
    """Read one graph in a single Graph Store request (None reads the default graph)."""
    params = {"default": ""} if iri is None else {"graph": iri}
    response = requests.get(BASE + "/data", params=params,
                            headers={"Accept": "text/turtle"}, timeout=(3, 30))
    response.raise_for_status()
    return Graph().parse(data=response.text, format="turtle")


def post_graph(iri, data, content_type="text/turtle"):
    """Add triples to a graph, keeping what is already there."""
    _send_graph("POST", iri, data, content_type)


def validate_graph(iri):
    response = requests.post(
        BASE + "/shacl", params={"graph": iri},
        data=(ROOT / "shapes.ttl").read_bytes(),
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
    put_graph(SCHEMA, (ROOT / "ontology.ttl").read_text())
    put_graph(STAGING, (ROOT / "facts.ttl").read_text())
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
