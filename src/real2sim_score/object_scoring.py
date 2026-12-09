"""Original 74 visual object grading and unknown-credit arithmetic."""

from collections import Counter
from copy import deepcopy
from math import isfinite


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _nonnegative(value):
    return _number(value) and value >= 0


def _criterion(key, weight, score=0, status="missing_evidence", reason="缺少可判定证据。", evidence=None, metrics=None, coverage=0):
    return {"id": key, "score": round(score, 4), "max_score": weight,
            "status": status, "reason": reason, "evidence": evidence or [],
            "metrics": metrics or {}, "coverage": coverage}


def grade_objects(catalog, review, candidate_ids):
    """Pure deterministic policy: explicit zeros, continuous stages, lowest-five mean."""
    expected = catalog.get("objects", [])
    if catalog.get("expected_object_count") != len(expected) or len({row.get("id") for row in expected}) != len(expected):
        raise ValueError("Independent expected object count/IDs invalid")
    rows = review.get("objects", [])
    row_ids = [row.get("expected_id") for row in rows]
    if len(set(row_ids)) != len(row_ids):
        raise ValueError("Duplicate reference object review")
    references = {row.get("expected_id"): row for row in rows}
    mapping_counts = Counter(value for row in rows for value in set(row.get("reconstructed_ids", [])))
    known_candidates = set(candidate_ids)
    results, used = [], set()
    for expected_object in expected:
        key = expected_object["id"]
        row = references.get(key)
        ids = row.get("reconstructed_ids", []) if row else []
        used.update(value for value in ids if value in known_candidates)
        problems = []
        if row is None:
            problems.append("Reference instance omitted from review: conservatively zero; still in denominator.")
        elif row.get("missing_or_obviously_wrong") is True:
            problems.append("Missing or obviously wrong object.")
        if not ids:
            problems.append("No reconstructed counterpart.")
        if any(value not in known_candidates for value in ids):
            problems.append("Mapping names a nonexistent reconstructed ID.")
        if any(mapping_counts[value] > 1 for value in ids):
            problems.append("One reconstructed ID reused for distinct reference instances.")
        stages = [row.get(name) for name in ("coarse_score", "fine_score", "texture_score")] if row else [0, 0, 0]
        if not all(_number(value) and 0 <= value <= 10 for value in stages):
            problems.append("Invalid continuous stage score.")
            stages = [0, 0, 0]
        coarse, fine, texture = stages
        effective_fine = fine if coarse == 10 else 0
        effective_texture = texture if coarse == 10 and fine == 10 else 0
        score = 0 if problems else coarse + effective_fine + effective_texture
        results.append({"expected_id": key, "expected_name": expected_object.get("name"), "initial_presence": expected_object.get("initial_presence"),
                        "reference_evidence": expected_object.get("evidence"), "reconstructed_ids": ids, "total_score": score,
                        "raw_stage_scores": {"coarse": coarse, "fine": fine, "texture": texture},
                        "effective_stage_scores": {"coarse": 0 if problems else coarse, "fine": 0 if problems else effective_fine, "texture": 0 if problems else effective_texture},
                        "fine_unlocked": not problems and coarse == 10, "texture_unlocked": not problems and coarse == 10 and fine == 10,
                        "problems": problems, "coarse_reason": row.get("coarse_reason") if row else None, "fine_reason": row.get("fine_reason") if row else None,
                        "texture_reason": row.get("texture_reason") if row else None, "three_dimensional_evidence": row.get("three_dimensional_evidence") if row else None,
                        "inferred_hidden_structure_assessment": row.get("inferred_hidden_structure_assessment") if row else expected_object.get("hidden_structure_inference"),
                        "uncertainties": row.get("uncertainties") if row else expected_object.get("uncertainties")})
    spurious = (set(review.get("spurious_reconstructed_ids", [])) | (known_candidates - used)) & known_candidates
    for key in sorted(spurious):
        results.append({"expected_id": f"spurious::{key}", "reconstructed_ids": [key], "total_score": 0,
                        "problems": ["Unmatched/spurious reconstruction instance violates object count/correspondence."],
                        "fine_unlocked": False, "texture_unlocked": False})
    worst = sorted(results, key=lambda row: (row["total_score"], row["expected_id"]))[:5]
    score = sum(row["total_score"] for row in worst) / len(worst) if worst else 0
    return {"score": round(score, 6), "expected_object_count": len(expected), "count_min": catalog.get("count_min"), "count_max": catalog.get("count_max"),
            "objects": results, "lowest_object_ids": [row["expected_id"] for row in worst], "aggregation_denominator": len(worst),
            "catalog_concerns": review.get("catalog_concerns"), "scene_consistency_reason": review.get("scene_consistency_reason")}


def _object_credit(item, atoms, diagnostics):
    metrics = item.get("metrics", {})
    if metrics.get("unknown_credit_included") is True and metrics.get("unknown_credit_quantified") is True:
        if atoms:
            raise ValueError("Object stage credit is already composed; refusing duplicate credit")
        item.update(original_score=metrics["observed_score"], unknown_credit=metrics["unknown_credit"])
        diagnostics.extend(deepcopy(metrics.get("secondary_unknowns", [])))
        return
    if metrics.get("unknown_credit_included") is True and metrics.get("unknown_credit_quantified") is False:
        if atoms:
            raise ValueError("Object primary already includes unquantified unknown credit; refusing a second object credit")
        item.update(input_primary_score=item["score"], original_score=None, unknown_credit=None)
        diagnostics.append({"criterion_id": "object_correctness", "status": "unquantified_unknown", "unknown_points": None,
                            "reason": "Single primary review already applied unknown-full policy; uncredited object score and unknown share were not separately measured.",
                            "secondary_unknowns": deepcopy(metrics.get("secondary_unknowns", []))})
        return
    objects = metrics.get("objects", [])
    if not objects:
        if item.get("coverage", 0) < 1:
            coverage = item.get("coverage", 0)
            coverage = coverage if base._number(coverage) and 0 <= coverage <= 1 else 0
            _credit(item, item["max_score"] * (1 - coverage), "Only the unmeasured object-evaluation share is unknown; established error shares remain deductions.", diagnostics, criterion_id="object_correctness")
        return
    original = item["score"]
    for row in objects:
        additions = {stage: 0. for stage in ("coarse", "fine", "texture")}
        reasons = []
        for atom in atoms:
            if atom.get("object_id") != row.get("expected_id"):
                continue
            stage, points = atom.get("stage"), atom.get("unknown_points")
            if stage not in additions or atom.get("status") not in ("unknown", "partial_unknown") or not _nonnegative(points):
                raise ValueError("Invalid explicit object-stage unknown atom")
            additions[stage] += points
            reasons.append(deepcopy(atom))
        if row.get("mapping_error"):
            continue
        if row.get("correspondence_status") == "unknown":
            row.update(original_score=row["total_score"], unknown_credit=30 - row["total_score"], total_score=30)
            diagnostics.append({"criterion_id": "object_correctness", "object_id": row["expected_id"], "status": "unknown", "unknown_points": row["unknown_credit"], "reason": "Reference presence/correspondence remains explicitly uncertain, not verified missing/wrong."})
            continue
        # Explicit known correspondence errors retain their zero. Never parse
        # reason/uncertainties strings to infer an unknown numerical allowance.
        if row.get("problems") or row.get("correspondence_status") in ("known_missing", "known_wrong"):
            continue
        raw = row.get("raw_stage_scores", {})
        adjusted = {}
        for stage in additions:
            value = raw.get(stage, 0)
            if not _nonnegative(value) or value + additions[stage] > 10 + 1e-8:
                raise ValueError("Object original+unknown stage points must lie in0..10")
            adjusted[stage] = min(10, value + additions[stage])
        coarse, fine, final = (adjusted[key] for key in ("coarse", "fine", "texture"))
        score = coarse + (fine if coarse == 10 else 0) + (final if coarse == 10 and fine == 10 else 0)
        previous = row["total_score"]
        row.update(original_score=previous, unknown_credit=round(score - previous, 6), total_score=score, primary_stage_scores=adjusted,
                   fine_unlocked=coarse == 10, texture_unlocked=coarse == 10 and fine == 10, unknown_stage_atoms=reasons)
        if score > previous:
            diagnostics.append({"criterion_id": "object_correctness", "object_id": row["expected_id"], "status": "partial_unknown", "unknown_points": round(score - previous, 6), "reason": "Explicit stage unknown allowances, including any original exact-gate release; no text-based guess.", "atoms": reasons})
    worst = sorted(objects, key=lambda row: (row["total_score"], row["expected_id"]))[:5]
    score = sum(row["total_score"] for row in worst) / len(worst) if worst else 0
    metrics.update(lowest_object_ids=[row["expected_id"] for row in worst], aggregation_denominator=len(worst), score=round(score, 6))
    item.update(original_score=original, input_primary_score=original, unknown_credit=round(max(0, score - original), 6), score=round(score, 6))
    if score > original:
        item["status"] = "partial_unknown_credit"


def grade_objects_unknown(catalog, review, candidate_ids):
    """Same object units/gates/worst-five; explicit unknown stage allowances."""
    normalized = deepcopy(review)
    for incoming in normalized.get("objects", []):
        if incoming.get("correspondence_status") in ("known_missing", "known_wrong"):
            incoming["missing_or_obviously_wrong"] = True
        if incoming.get("correspondence_status") == "unknown" and incoming.get("missing_or_obviously_wrong") is True:
            raise ValueError("Contradictory known-missing and unknown correspondence")
    result = grade_objects(catalog, normalized, candidate_ids)
    reviews = {row["expected_id"]: row for row in review.get("objects", [])}
    usage = Counter(value for row in review.get("objects", []) for value in set(row.get("reconstructed_ids", [])))
    atoms = []
    unknown_extra = set(review.get("unknown_unmatched_reconstructed_ids", []))
    for row in result["objects"]:
        incoming = reviews.get(row["expected_id"], {})
        row["mapping_error"] = any(value not in set(candidate_ids) or usage[value] > 1 for value in incoming.get("reconstructed_ids", []))
        row["correspondence_status"] = incoming.get("correspondence_status", "matched")
        if row["expected_id"].startswith("spurious::") and row["reconstructed_ids"][0] in unknown_extra:
            row["correspondence_status"] = "unknown"
        for stage, amount in incoming.get("unknown_stage_points", {}).items():
            atoms.append({"criterion_id": "object_correctness", "object_id": row["expected_id"], "stage": stage,
                          "unknown_points": amount, "status": "partial_unknown", "reason": incoming.get("unknown_stage_reasons", {}).get(stage, "Explicit unmeasured stage share")})
    item = _criterion("object_correctness", 30, result["score"], "independent_model_review", metrics=result, coverage=1)
    diagnostics = []
    _object_credit(item, atoms, diagnostics)
    result.update(score=item["score"], observed_score=item["original_score"], unknown_credit=item["unknown_credit"],
                  unknown_credit_included=True, unknown_credit_quantified=True, secondary_unknowns=diagnostics)
    return result
