"""Small trusted HTTP client. Do not expose update() as an agent tool."""
import os
from pathlib import Path

import requests
from rdflib import Graph

BASE = os.environ.get("FUSEKI_URL", "http://127.0.0.1:3030/kg").rstrip("/")
# The knowledge_base directory; logs/, exports/ and data/ are under it.
ROOT = Path(__file__).resolve().parents[1]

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
