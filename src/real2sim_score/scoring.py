"""Load portable evidence and run the two independent scoring branches."""

import json
from copy import deepcopy
from math import isfinite
from pathlib import Path

import numpy as np
from PIL import Image

from .appearance import normalize_bindings, verify_evidence_bindings
from .physics import (
    ANOMALY_BUDGET,
    BEHAVIOR_WEIGHTS,
    MAX_SCORE as PHYSICS_MAX,
    OBJECT_MAX_SCORE,
    OBJECT_WEIGHTS,
    WEIGHTS as PHYSICS_WEIGHTS,
    dimension,
    scene_reproduction,
    score_objects,
)
from .quality_feedback import scene_feedback
from .visual_protocol import detailed_review_schema, review_schema, validate_review

VISUAL_VERSION = "candidate_0074_visual_v1"
VISUAL_WEIGHTS = {"appearance": 10, "object_correctness": 30, "layout": 15}
VISUAL_MAX = sum(VISUAL_WEIGHTS.values())


def _reject_constant(value):
    raise ValueError(f"Non-finite JSON number: {value}")


def _read(path):
    value = json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=_reject_constant)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path.name}")
    return value


def _ids(values, name):
    if not isinstance(values, list) or any(not isinstance(value, str) or not value for value in values):
        raise ValueError(f"{name} must be a list of non-empty strings")
    if len(values) != len(set(values)):
        raise ValueError(f"{name} contains duplicate IDs")
    return set(values)


def _checked_bindings(source_path, candidate_path):
    source, candidate = _read(source_path), _read(candidate_path)
    source_files, candidate_files = deepcopy((source, candidate))
    for row in source_files["frames"]:
        item = row.get("image", row)
        item["path"] = str(source_path.parent / item["path"])
    if isinstance(source_files.get("source_video"), dict) and source_files["source_video"].get("path"):
        video = source_files["source_video"]
        video["path"] = str(source_path.parent / video["path"])
    for item in candidate_files["evidence"]:
        item["path"] = str(candidate_path.parent / item["path"])
    verify_evidence_bindings(source_files, candidate_files)
    return source, candidate


def _mask(path, resolution=None):
    with Image.open(path) as image:
        mask = image.convert("L")
        if resolution is not None:
            mask = mask.resize(resolution, Image.Resampling.NEAREST)
        return np.asarray(mask) > 127


def _layout(settings, directory):
    candidate = _mask(directory / settings["candidate_mask"])
    resolution = candidate.shape[1], candidate.shape[0]
    reference = _mask(directory / settings["reference_mask"], resolution)
    if settings.get("visible_domain"):
        visible = _mask(directory / settings["visible_domain"], resolution)
        if (reference & ~visible).any():
            raise ValueError("Reference foreground extends outside the visible domain")
        reference &= visible
        candidate &= visible
    if not reference.any():
        raise ValueError("Reference foreground is empty")
    iou = float((reference & candidate).sum() / (reference | candidate).sum())
    return {
        "score": round(VISUAL_WEIGHTS["layout"] * iou, 6),
        "max_score": VISUAL_WEIGHTS["layout"],
        "mask_iou": iou,
        "reference_foreground_pixels": int(reference.sum()),
        "candidate_foreground_pixels": int(candidate.sum()),
    }


def _visual(settings, directory):
    catalog = _read(directory / settings["catalog"])
    expected = _ids([item["id"] for item in catalog["objects"]], "Source objects")
    if catalog["expected_object_count"] != len(expected) or not expected:
        raise ValueError("Source catalog must list every expected object exactly once")
    source, candidate = _checked_bindings(
        directory / settings["source_binding"], directory / settings["candidate_binding"]
    )
    bindings = normalize_bindings(source, candidate)
    if catalog["sample_video_sha256"] != bindings["source_video_sha256"]:
        raise ValueError("Object inventory and source frames refer to different videos")
    actual = _ids(settings["candidate_ids"], "candidate_ids")
    optional = _ids(settings.get("optional_context_ids", []), "optional_context_ids")
    if actual & optional:
        raise ValueError("Candidate IDs and optional context IDs must be disjoint")

    review = _read(directory / settings["review"])
    if "unmatched_judgments" in review:
        scoped = any("coarse_defects" in item for item in review["objects"])
        schema = detailed_review_schema(scoped_coarse=scoped)
    else:
        schema = review_schema()
    objects, appearance = validate_review(review, catalog, actual, source, candidate, schema, optional=optional)
    layout = _layout(settings, directory)
    criteria = {
        "appearance": appearance,
        "object_correctness": {"max_score": VISUAL_WEIGHTS["object_correctness"], **objects},
        "layout": layout,
    }
    credit = round(appearance["unknown_credit"] + objects["unknown_credit"], 6)
    evidence_path = settings.get("evidence_review")
    audit = _read(directory / evidence_path) if evidence_path else None
    coverage = (round(1 - credit / VISUAL_MAX, 4) if audit is not None
                else round((10 * appearance["coverage"] + 45) / VISUAL_MAX, 4))
    complete = coverage == 1 and (audit is None or audit["status"] == "complete" and not audit["unreviewed_scoring_items"])
    result = {
        "rubric_version": VISUAL_VERSION,
        "source_video_sha256": bindings["source_video_sha256"],
        "score": round(sum(item["score"] for item in criteria.values()), 4),
        "max_score": VISUAL_MAX,
        "status": "scored" if complete else "incomplete",
        "evidence_coverage": coverage,
        "unknown_credit": credit,
        "criteria": criteria,
    }
    if audit is not None:
        result["unknown_evidence_review"] = audit
    return result


def _valid_number(value):
    return type(value) in (int, float) and isfinite(value)


def _dimension(name, record, weight):
    checks = record["checks"]
    if not isinstance(checks, list) or not checks:
        raise ValueError(f"{name} needs at least one check")
    for check in checks:
        status, possible, earned = (check[key] for key in ("status", "weight", "earned"))
        if (not isinstance(check["check"], str) or status not in ("pass", "fail", "unverified", "not_applicable")
                or not _valid_number(possible) or possible <= 0
                or not _valid_number(earned) or not 0 <= earned <= possible):
            raise ValueError(f"Invalid check in {name}")
        if status in ("pass", "unverified") and earned != possible or status == "not_applicable" and earned != 0:
            raise ValueError(f"Check status and earned points disagree in {name}")
    return dimension(name, checks, weight)


def _physics_objects(rows):
    _ids([row["body"] for row in rows], "Physics objects")
    objects = []
    for row in rows:
        if set(row["dimensions"]) != set(OBJECT_WEIGHTS):
            raise ValueError("Each physics object needs the four object dimensions")
        parts = {name: _dimension(name, row["dimensions"][name], weight) for name, weight in OBJECT_WEIGHTS.items()}
        available = [part for part in parts.values() if part["points"] is not None]
        possible = sum(part["weight"] for part in available)
        if not possible:
            raise ValueError(f"All physics dimensions are inapplicable for {row['body']}")
        objects.append({
            "body": row["body"],
            "score": sum(part["points"] for part in available) * OBJECT_MAX_SCORE / possible,
            "coverage": sum(part["weight"] * part["coverage"] for part in available) / possible,
            "dimensions": parts,
        })
    return objects


def _replay_reproduction(record):
    weights = {**BEHAVIOR_WEIGHTS, "physical_anomalies": ANOMALY_BUDGET}
    if set(record["components"]) != set(weights):
        raise ValueError("Reproduction needs behavior, outcome and anomaly components")
    components = {
        name: {**record["components"][name], **_dimension("reproduction", record["components"][name], weight)}
        for name, weight in weights.items()
    }
    if any(part["points"] is None for part in components.values()):
        raise ValueError("Use unverified checks to record unobserved reproduction components")
    behavior = [check for name in BEHAVIOR_WEIGHTS for check in components[name]["checks"]]
    if any(check["status"] == "fail" for check in behavior):
        match = "mismatch"
    elif any(check["status"] == "unverified" for check in behavior):
        match = "unknown"
    else:
        match = "matched"
    weight = PHYSICS_WEIGHTS["reproduction"]
    return {
        **{key: record[key] for key in ("invalid_operation",) if key in record},
        "components": components,
        "match": match,
        "weight": weight,
        "points": sum(part["points"] for part in components.values()),
        "coverage": sum(part["weight"] * part["coverage"] for part in components.values()) / weight,
        "status": "verified" if all(part["status"] == "verified" for part in components.values()) else "unverified",
    }


def _physics(path):
    record = _read(path)
    if record["version"] != 5 or record.get("weights", PHYSICS_WEIGHTS) != PHYSICS_WEIGHTS:
        raise ValueError("Physics input requires version 5 with the 25+20 rubric")
    hard_failures = record.get("hard_failures", [])
    if "behavior_review" in record:
        reproduction = scene_reproduction(record["behavior_review"], hard_failures)
    else:
        captured = record.get("reproduction")
        reproduction = _replay_reproduction(captured) if captured is not None else None
    score = score_objects(_physics_objects(record["objects"]), hard_failures, reproduction)
    score["feedback"] = scene_feedback(score)
    for field in ("unknown_evidence_review", "unknown_evidence_origins"):
        if field in record:
            score[field] = record[field]
    return score


def score_packet(path: str | Path) -> dict:
    """Recompute scores from a version 1 evidence manifest."""
    path = Path(path)
    packet = _read(path)
    if packet["version"] != 1 or not (packet.get("visual") or packet.get("physics")):
        raise ValueError("Expected a version 1 packet containing visual or physics evidence")
    directory = path.parent
    visual = _visual(packet["visual"], directory) if packet.get("visual") else None
    physics = _physics(directory / packet["physics"]["quality"]) if packet.get("physics") else None
    both = visual is not None and physics is not None and physics["score"] is not None
    return {
        "version": 1,
        "status": "scored" if both and visual["status"] == "scored" and physics["evidence_complete"] else "incomplete",
        "visual": visual,
        "physics": physics,
        "total_score": round(visual["score"] + physics["score"], 4) if both else None,
        "max_score": VISUAL_MAX + PHYSICS_MAX,
    }
