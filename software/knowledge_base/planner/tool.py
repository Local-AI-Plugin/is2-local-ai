"""Qwen entry point for Scenario 1 inspection candidate generation."""

import json

import json5
from qwen_agent.tools.base import BaseTool, register_tool

from planner.inspection import InspectionPlanner


@register_tool("generate_coa_candidate")
class GenerateCOACandidate(BaseTool):
    description = ("Generate and validate an inspection mission candidate (move and observe "
                   "steps) for a mission brief revision and a vehicle state snapshot.")
    parameters = {
        "type": "object",
        "properties": {
            "brief_revision_id": {"type": "string", "description": "Exact mission brief revision IRI."},
            "planning_snapshot_id": {"type": "string",
                                     "description": "Exact vehicle state snapshot IRI."},
        },
        "required": ["brief_revision_id", "planning_snapshot_id"],
    }

    def call(self, params: str, **kwargs) -> str:
        try:
            args = json5.loads(params)
            if not isinstance(args, dict) or set(args) != {"brief_revision_id", "planning_snapshot_id"}:
                raise ValueError("Supply the brief revision and planning snapshot IRIs")
            result = InspectionPlanner().generate(**args)
        except Exception as exc:
            result = {"status": "error", "error": str(exc)[:500]}
        return json.dumps(result, ensure_ascii=False)
