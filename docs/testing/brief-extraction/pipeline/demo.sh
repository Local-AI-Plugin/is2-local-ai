PY=python
export PYTHONIOENCODING=utf-8
run() { echo "### $*"; $PY brief_pipeline.py "$@" 2>&1 | grep -vE "Loading weights|Warning|_warn|tracemalloc"; echo "exit=$?"; }
sizes() { $PY - <<'PY'
from brief_rdf import FusekiBriefStore
from client import DRAFT_INDEX_GRAPH
s = FusekiBriefStore()
gs = s.graphs("urn:is2:graph:staging:demo3:")
print("SIZES", {g.rsplit(':',2)[-2]+':'+g.rsplit(':',1)[-1]: len(s.load(g)) for g in gs}, "drafts_index", len(s.load(DRAFT_INDEX_GRAPH)))
PY
}
run briefs/BriefA_R1.txt --brief-id BRIEF-Alpha --revision 1 --mission-id MissionAlpha --label BriefA_R1 --namespace demo3 --run-id demo3-BriefA_R1 --thread demo3-A-R1
run briefs/BriefAB_R1.txt --brief-id BRIEF-AlphaBravo --revision 1 --mission-id MissionAlphaBravo --label BriefAB_R1 --namespace demo3 --run-id demo3-BriefAB_R1 --thread demo3-AB-R1
run briefs/BriefAB_R2.txt --brief-id BRIEF-AlphaBravo --revision 2 --mission-id MissionAlphaBravo --label BriefAB_R2 --namespace demo3 --run-id demo3-BriefAB_R2 --thread demo3-AB-R2
run briefs/BriefAB_R3.txt --brief-id BRIEF-AlphaBravo --revision 3 --mission-id MissionAlphaBravo --label BriefAB_R3 --namespace demo3 --run-id demo3-BriefAB_R3 --thread demo3-AB-R3 --fail-at generate
sizes
run briefs/BriefAB_R3.txt --brief-id BRIEF-AlphaBravo --revision 3 --mission-id MissionAlphaBravo --label BriefAB_R3 --namespace demo3 --run-id demo3-BriefAB_R3 --thread demo3-AB-R3
sizes
run briefs/BriefA_R1.txt --brief-id BRIEF-Alpha --revision 1 --mission-id MissionAlpha --label BriefA_R1 --namespace demo3 --run-id demo3-BriefA_R1 --thread demo3-A-R1
run briefs/BriefA_R1.txt --brief-id BRIEF-Alpha --revision 1 --mission-id MissionAlpha --label BriefA_R1 --namespace demo3 --run-id demo3-BriefA_R1-rerun --thread demo3-A-R1-fresh
sizes
