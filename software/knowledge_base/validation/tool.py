"""Qwen-Agent adapter for the local input validator."""

import json

import json5
from qwen_agent.tools.base import BaseTool, register_tool

from validation.shacl import FieldRule, validate_input


@register_tool("validate_kg_input")
class ValidateKGInput(BaseTool):
    description = "Inspect structural findings for one RDF brief revision or draft."
    parameters = {
        "type": "object",
        "properties": {
            "stage": {"type": "string", "enum": ["intake", "candidate"]},
            "record": {"type": "string", "description": "Exact revision or draft IRI."},
            "turtle": {"type": "string", "description": "Inline RDF Turtle for the input."},
            "profile": {
                "type": "array",
                "description": "Applicable intake rules supplied by the application or user.",
                "items": {
                    "type": "object",
                    "properties": {
                        key: {"type": "string"}
                        for key in ("requirement", "subject", "field", "category", "datatype")
                    } | {"source_required": {"type": "boolean"},
                         "single_valued": {"type": "boolean"}},
                    "required": ["requirement", "subject", "field", "category", "datatype"],
                },
            },
        },
        "required": ["stage", "record", "turtle"],
    }

    def call(self, params: str, **kwargs) -> str:
        try:
            args = json5.loads(params)
            if args["stage"] == "intake" and "profile" not in args:
                raise ValueError("Provide the intake profile to inspect intake findings")
            profile = tuple(FieldRule(**rule) for rule in args.get("profile", ()))
            result = validate_input(args["turtle"], args["stage"], args["record"], profile=profile)
        except (ValueError, TypeError, KeyError) as exc:
            result = {"status": "error", "findings": [], "error": str(exc)[:1000]}
        return json.dumps(result, ensure_ascii=False)
