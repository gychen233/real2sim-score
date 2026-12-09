"""Structured review validation and scoped coarse-shape rules from the 74 scorer."""

from copy import deepcopy

import jsonschema

from .appearance import PROTOCOL_VERSION, compose_appearance
from .object_scoring import grade_objects_unknown


def _object(properties):
    return {"type": "object", "additionalProperties": False, "properties": properties, "required": list(properties)}


def _v3_schema():
    string = {"type": "string"}
    number = {"type": "number"}
    item = _object({"expected_id": string, "reconstructed_ids": {"type": "array", "items": string},
                    "missing_or_obviously_wrong": {"type": "boolean"}, "coarse_score": number, "fine_score": number, "texture_score": number,
                    "coarse_reason": string, "fine_reason": string, "texture_reason": string,
                    "three_dimensional_evidence": string, "inferred_hidden_structure_assessment": string, "uncertainties": string})
    return _object({"objects": {"type": "array", "items": item}, "spurious_reconstructed_ids": {"type": "array", "items": string},
                    "catalog_concerns": string, "scene_consistency_reason": string})


def _v7_schema():
    schema = deepcopy(_v3_schema())
    item = schema["properties"]["objects"]["items"]
    item["properties"].update(
        correspondence_status={"type": "string", "enum": ["matched", "known_missing", "known_wrong", "unknown"]},
        unknown_stage_points=_object({stage: {"type": "number"} for stage in ("coarse", "fine", "texture")}),
        unknown_stage_reasons=_object({stage: {"type": "string"} for stage in ("coarse", "fine", "texture")}))
    item["required"] = list(item["properties"])
    schema["properties"]["unknown_unmatched_reconstructed_ids"] = {"type": "array", "items": {"type": "string"}}
    schema["required"] = list(schema["properties"])
    return schema


def review_schema():
    schema = deepcopy(_v7_schema())
    string = {"type": "string"}
    number = {"type": "number", "minimum": 0, "maximum": 10}
    strings = {"type": "array", "items": string}
    observation = _object({"ordinal": {"type": "integer", "minimum": 0},
        "raw_video_frame_index": {"type": "integer", "minimum": 0}, "reference_ids": strings,
        "observed_appearance": string, "lighting_pose_or_transmission_explanation": string})
    schema["properties"]["appearance"] = _object({
        "protocol_version": {"type": "string", "enum": [PROTOCOL_VERSION]},
        "known_score": number, "unknown_points": number,
        "source_frame_ordinals": {"type": "array", "items": {"type": "integer", "minimum": 0}, "uniqueItems": True},
        "source_observations": {"type": "array", "items": observation},
        "candidate_evidence_ids": strings, "intrinsic_appearance_reason": string,
        "lighting_variation_reason": string, "known_error_notes": strings, "secondary_unknowns": strings})
    schema["required"] = list(schema["properties"])
    return schema


COARSE_DEFECTS = (
    "wrong_instance", "overall_form_or_proportions", "major_structure", "own_initial_orientation_or_configuration",
)


def detailed_review_schema(*, scoped_coarse=True):
    schema = review_schema()
    fields = {
        "candidate_id": {"type": "string"},
        "reason": {"type": "string"},
        "source_frame_ordinals": {"type": "array", "items": {"type": "integer"}},
        "candidate_evidence_ids": {"type": "array", "items": {"type": "string"}},
    }
    schema["properties"]["unmatched_judgments"] = {
        "type": "array",
        "items": {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False},
    }
    schema["required"].append("unmatched_judgments")
    if scoped_coarse:
        obj = schema["properties"]["objects"]["items"]
        obj["properties"]["coarse_defects"] = {"type": "array", "items": {"type": "string", "enum": list(COARSE_DEFECTS)}}
        obj["required"].append("coarse_defects")
    return schema


def apply_coarse_scope(response):
    assessments = {}
    rows = []
    for original in response["objects"]:
        row = {key: value for key, value in original.items() if key != "coarse_defects"}
        defects = original["coarse_defects"]
        known = row["coarse_score"]
        unknown = row["unknown_stage_points"]["coarse"]
        adjusted = False
        if (row["correspondence_status"] == "matched" and row["reconstructed_ids"]
                and not row["missing_or_obviously_wrong"] and not defects and 0 <= known <= 10
                and 0 <= unknown <= 10 and known + unknown < 10):
            row["coarse_score"] = 10 - unknown
            row["coarse_reason"] = "实例对应，评审未确认整体形态、主要结构或物体自身初始状态有粗形缺陷。"
            adjusted = True
        assessments[row["expected_id"]] = {"defects": defects, "model_known_points": known, "adjusted": adjusted}
        rows.append(row)
    return {**response, "objects": rows}, assessments


def recovered_context_ids(response, optional):
    if not optional:
        return set()
    extras = set(response["spurious_reconstructed_ids"]) | set(response["unknown_unmatched_reconstructed_ids"])
    used = set()
    for row in response["objects"]:
        recovered = optional.intersection(row["reconstructed_ids"])
        if recovered and row["correspondence_status"] != "matched":
            raise ValueError("Optional context IDs require a confirmed source-object match")
        used.update(recovered)
    if extras.intersection(optional):
        raise ValueError("Unused optional context IDs are outside the scored inventory")
    return used


def validate_response(response, normalized, actual, source_binding, candidate_binding, schema):
    """Preserve v7 exact inventory/mapping/stage checks; append pure v8 appearance validation."""
    jsonschema.validate(response, schema)
    expected = {x['id'] for x in normalized['objects']}
    rows = response['objects']
    if len(rows) != len(expected) or {x['expected_id'] for x in rows} != expected:
        raise ValueError('Every frozen source reference exactly once')
    used = []
    for row in rows:
        used += row['reconstructed_ids']
        for stage in ['coarse', 'fine', 'texture']:
            known, unknown = row[stage + '_score'], row['unknown_stage_points'][stage]
            if not 0 <= known <= 10 or not 0 <= unknown <= 10 or known + unknown > 10 + 1e-9:
                raise ValueError('Explicit known+unknown stage shares must be0..10')
            if unknown and not row['unknown_stage_reasons'][stage].strip():
                raise ValueError('Nonzero unknown share needs a concrete reason')
        if row['correspondence_status'] in ['known_missing', 'known_wrong']:
            if any(row[x + '_score'] or row['unknown_stage_points'][x] for x in ['coarse', 'fine', 'texture']):
                raise ValueError('Known missing/wrong cannot receive unknown offsets')
        elif row['correspondence_status'] == 'unknown' and row['missing_or_obviously_wrong']:
            raise ValueError('Uncertain correspondence is not a known wrong flag')
    extra = response['spurious_reconstructed_ids'] + response['unknown_unmatched_reconstructed_ids']
    if len(used) != len(set(used)) or len(extra) != len(set(extra)) or set(used) & set(extra) or set(used) | set(extra) != set(actual):
        raise ValueError('Every actual ID uniquely mapped or explicitly classified, no nonexistent IDs')
    for row in response['appearance']['source_observations']:
        if not set(row['reference_ids']) <= expected:
            raise ValueError('Appearance cites an invented source reference ID')
    grade = grade_objects_unknown(normalized, response, sorted(actual))
    appearance = compose_appearance(response['appearance'], source_binding, candidate_binding)
    return grade, appearance


def validate_review(response, normalized, actual, source_binding, candidate_binding, schema, *, optional=()):
    coarse_scope = {}
    if "unmatched_judgments" in schema["properties"]:
        jsonschema.validate(response, schema)
        rows = response["unmatched_judgments"]
        ids = [row["candidate_id"] for row in rows]
        extras = set(response["spurious_reconstructed_ids"]) | set(response["unknown_unmatched_reconstructed_ids"])
        if len(ids) != len(extras) or set(ids) != extras:
            raise ValueError("Each unmatched object must have exactly one judgment")
        source_ordinals = {row.get("ordered_image_index_zero_based", row.get("ordinal", index))
                           for index, row in enumerate(source_binding["frames"])}
        evidence_ids = {row["id"] for row in candidate_binding["evidence"]}
        for row in rows:
            if (
                not row["reason"].strip()
                or not row["source_frame_ordinals"]
                or not set(row["source_frame_ordinals"]) <= source_ordinals
                or not row["candidate_evidence_ids"]
                or not set(row["candidate_evidence_ids"]) <= evidence_ids
            ):
                raise ValueError(f"Missing reason or unbound visual evidence for {row['candidate_id']}")
        response = {key: value for key, value in response.items() if key != "unmatched_judgments"}
        if "coarse_defects" in schema["properties"]["objects"]["items"]["properties"]:
            response, coarse_scope = apply_coarse_scope(response)
        schema = review_schema()
    scored_ids = set(actual) | recovered_context_ids(response, optional)
    grade, appearance = validate_response(response, normalized, scored_ids, source_binding, candidate_binding, schema)
    for row in grade["objects"]:
        if row["expected_id"] in coarse_scope:
            row["coarse_scope"] = coarse_scope[row["expected_id"]]
    return grade, appearance
