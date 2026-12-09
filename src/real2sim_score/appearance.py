"""Pure v8 appearance composition and optional read-only evidence-byte checks."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

PROTOCOL_VERSION = "appearance_multiframe_v1"
ACTUAL_RGB_KINDS = {"actual_initial_rgb", "actual_material_rgb"}
EVIDENCE_KINDS = ACTUAL_RGB_KINDS | {"actual_material_definition", "uniform_geometry_diagnostic"}


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _hash(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def normalize_bindings(source_binding, candidate_binding):
    """Accept original source_frame_index_mapping style without changing bytes.

    Source: source_video:{path,sha256}, frames:[{ordered_image_index_zero_based,
    raw_video_frame_index,image:{path,sha256}}]. Short aliases ordinal/frame_index
    and video_sha256 are accepted. Candidate: evidence:[{id,kind,path,sha256}].
    Pure function validates declared identities; filesystem checks are separate.
    """
    video = source_binding.get("source_video", {})
    video_sha = video.get("sha256") if isinstance(video, dict) else None
    video_sha = video_sha or source_binding.get("video_sha256") or source_binding.get("source_video_sha256")
    if not _hash(video_sha):
        raise ValueError("Source video SHA256 required")
    frames = []
    for index, row in enumerate(source_binding.get("frames", [])):
        ordinal = row.get("ordered_image_index_zero_based", row.get("ordinal", index))
        raw = row.get("raw_video_frame_index", row.get("frame_index", row.get("index")))
        image = row.get("image", row)
        if not isinstance(ordinal, int) or isinstance(ordinal, bool) or ordinal < 0 or not isinstance(raw, int) or isinstance(raw, bool) or raw < 0:
            raise ValueError("Source ordinal/raw frame index must be nonnegative integers")
        if not isinstance(image.get("path"), str) or not _hash(image.get("sha256")):
            raise ValueError("Actual source image path/SHA required")
        frames.append({"ordinal": ordinal, "raw_video_frame_index": raw, "path": image["path"], "sha256": image["sha256"]})
    if len({r["ordinal"] for r in frames}) != len(frames):
        raise ValueError("Duplicate source image ordinal")
    evidence = []
    for row in candidate_binding.get("evidence", []):
        if not isinstance(row.get("id"), str) or not row["id"] or row.get("kind") not in EVIDENCE_KINDS or not isinstance(row.get("path"), str) or not _hash(row.get("sha256")):
            raise ValueError("Candidate evidence requires unique id, kind, actual path/SHA")
        evidence.append({k: row[k] for k in ("id", "kind", "path", "sha256")})
    if len({r["id"] for r in evidence}) != len(evidence):
        raise ValueError("Duplicate candidate evidence id")
    return {"source_video_sha256": video_sha, "frames": frames, "candidate_evidence": evidence,
            "source_binding_sha256": _digest(source_binding), "candidate_binding_sha256": _digest(candidate_binding)}


def verify_evidence_bindings(source_binding, candidate_binding):
    """Read-only SHA checks; never decode, render, run a model or change files."""
    bindings = normalize_bindings(source_binding, candidate_binding)
    checked = []
    for row in bindings["frames"] + bindings["candidate_evidence"]:
        actual = sha(row["path"])
        if actual != row["sha256"]:
            raise ValueError(f"Evidence bytes changed: {row['path']}")
        checked.append({"path": row["path"], "sha256": actual})
    video = source_binding.get("source_video", {})
    if isinstance(video, dict) and video.get("path"):
        if sha(video["path"]) != bindings["source_video_sha256"]:
            raise ValueError("Source video bytes changed")
        checked.append({"path": video["path"], "sha256": bindings["source_video_sha256"]})
    return {"status": "verified_actual_bytes", "files": checked, "binding": bindings}


def compose_appearance(appearance, source_binding, candidate_binding, first_frame_criterion=None, execution_status="success"):
    """Pure criterion; expected input is the review's TOP-LEVEL appearance dict.

    Missing measurement is explicit unknown10. Explicit reconstruction failure
    remains0. This never derives an allowance from a reason string or rescales a
    legacy pixel criterion. Existing layout and object scoring are untouched.
    """
    if execution_status not in ("success", "unknown", "failed"):
        raise ValueError("Invalid execution tri-state")
    bindings = normalize_bindings(source_binding, candidate_binding)
    diagnostics = []
    if execution_status == "failed":
        known, unknown, appearance = 0., 0., None
    elif appearance is None:
        known, unknown = 0., 10.
        diagnostics.append({"criterion_id": "appearance", "status": "unknown", "unknown_points": 10., "reason": "No multi-frame appearance measurement; unknown credit is not verified appearance."})
    else:
        if appearance.get("protocol_version") != PROTOCOL_VERSION:
            raise ValueError("Explicit multi-frame appearance protocol required; no v7 relabelling")
        known, unknown = appearance.get("known_score"), appearance.get("unknown_points")
        if not _number(known) or not _number(unknown) or known < 0 or unknown < 0 or known + unknown > 10 + 1e-8:
            raise ValueError("Appearance known+unknown must lie in0..10")
        ordinals = {r["ordinal"]: r for r in bindings["frames"]}
        cited = appearance.get("source_frame_ordinals", [])
        if not isinstance(cited, list) or len(set(cited)) != len(cited) or any(x not in ordinals or isinstance(x, bool) for x in cited):
            raise ValueError("Appearance cites source ordinal not actually supplied")
        for row in appearance.get("source_observations", []):
            ordinal = row.get("ordinal")
            if ordinal not in ordinals or row.get("raw_video_frame_index") != ordinals[ordinal]["raw_video_frame_index"]:
                raise ValueError("Source observation ordinal/raw-frame mapping changed")
        evidence = {r["id"]: r for r in bindings["candidate_evidence"]}
        used = appearance.get("candidate_evidence_ids", [])
        if not isinstance(used, list) or len(set(used)) != len(used) or any(x not in evidence for x in used):
            raise ValueError("Appearance cites unavailable candidate evidence")
        has_known_measurement = known > 0 or 10 - known - unknown > 1e-8
        if has_known_measurement and (not cited or not any(evidence[x]["kind"] in ACTUAL_RGB_KINDS for x in used)):
            raise ValueError("Known appearance assessment needs actual source and material RGB evidence, not uniform geometry views")
        if unknown:
            diagnostics.append({"criterion_id": "appearance", "status": "partial_unknown", "unknown_points": unknown,
                                "reason": "Explicit multi-frame unknown share", "secondary_unknowns": deepcopy(appearance.get("secondary_unknowns", []))})
    score = round(min(10., known + unknown), 6)
    return {"id": "appearance", "max_score": 10, "score": score, "status": "failed" if execution_status == "failed" else "unknown_credit" if unknown == 10 else "partial_unknown_credit" if unknown else "independent_multiframe_review",
            "coverage": 0 if execution_status == "failed" else round(1 - unknown / 10, 6),
            "input_primary_score": known, "original_score": known, "unknown_credit": unknown,
            "reason": "v8 same-call multi-frame intrinsic object appearance; source/candidate lighting and geometry diagnostics kept distinct.",
            "evidence": [r["path"] for r in bindings["candidate_evidence"] if r["kind"] in ACTUAL_RGB_KINDS],
            "metrics": {"protocol_version": PROTOCOL_VERSION, "known_score": known, "unknown_points": unknown,
                        "known_deduction": 0 if execution_status == "failed" else round(10 - known - unknown, 6),
                        "unknown_credit_included": True, "unknown_credit_quantified": True,
                        "review": deepcopy(appearance), "bindings": bindings,
                        "first_frame_diagnostics": deepcopy(first_frame_criterion),
                        "later_frames_are_initial_pixel_GT": False, "source_motion_replay_required": False},
            "secondary_diagnostics": diagnostics}
