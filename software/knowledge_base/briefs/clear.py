"""Clear one brief revision so the same document can be uploaded again from scratch.

A development tool for the operator console: revisions are otherwise written once.
Clearing removes, for one staging graph:

- the staging graph (brief, assertions, operator review, intake reports);
- every draft COA version planned from it and its entry in the drafts index;
- its search index;
- and, if one of those drafts was approved, its records from the active graph. The
  active graph only ever receives approvals (InspectionPlanner.decide), so it is
  rebuilt from the approved drafts that remain, exactly as decide() wrote them.

A revision that a later revision supersedes is refused: clear the later one first.
Run logs and exports are the caller's (the console) to remove.
"""

import shutil

from rdflib import Graph, RDF, URIRef

from briefs import index as brief_index
from briefs.rdf import B
from kg.client import ACTIVE_GRAPH, DRAFT_INDEX_GRAPH, STAGING_PREFIX
from kg.namespaces import UGV
from planner.inspection import P, planning_input


class ClearRefused(ValueError):
    pass


def approved_records(store, index, version):
    """What decide() appended to the active graph for one approved version."""
    draft = store.load(version)
    mission = index.value(version, P.mission, any=False)
    pinned = planning_input(draft, mission, draft.value(version, P.briefRevision),
                            draft.value(version, UGV.planningBaseline))
    return store.load(index.value(version, P.stagingGraph, any=False)) + (draft - pinned)


def clear_revision(store, staging_graph, index_root=brief_index.INDEX_ROOT):
    """Remove one revision's graphs and index. Returns what was removed."""
    graph_name = str(staging_graph)
    if not graph_name.startswith(STAGING_PREFIX):
        raise ClearRefused(f"{graph_name} is not a staging graph")
    staged = store.load(graph_name)
    briefs = set(staged.subjects(RDF.type, UGV.MissionBrief))

    # A later revision's staging graph points back at this one.
    for other in store.graphs(STAGING_PREFIX):
        if other == graph_name:
            continue
        later = store.load(other)
        for brief in briefs:
            for newer in later.subjects(B.supersedes, brief):
                raise ClearRefused(f"{newer} supersedes this revision; clear it first")

    index = store.load(DRAFT_INDEX_GRAPH)
    versions = set(index.subjects(P.stagingGraph, URIRef(graph_name)))
    approved = {v for v in versions if str(index.value(v, P.reviewStatus)) == "approved"}
    for version in versions:
        store.drop(version)
        index.remove((version, None, None))
    store.save(DRAFT_INDEX_GRAPH, index)

    if approved:
        active = Graph()
        for version in index.subjects(P.reviewStatus, None):
            if str(index.value(version, P.reviewStatus)) == "approved":
                active += approved_records(store, index, version)
        store.save(ACTIVE_GRAPH, active)

    store.drop(graph_name)
    for brief in briefs:
        shutil.rmtree(brief_index.index_dir(brief, index_root), ignore_errors=True)
    return {"staging_graph": graph_name, "drafts": sorted(map(str, versions)),
            "approved_removed": sorted(map(str, approved))}
