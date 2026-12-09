"""Convert an existing 74-series evaluation round to a portable evidence packet."""

import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .appearance import normalize_bindings, sha
from .scoring import _mask, _read, score_packet
from .visual_inventory import grouped_render_mask, visual_inventory
from .visual_protocol import recovered_context_ids


def _write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def _bound_path(base, record):
    path = base / record["path"]
    if sha(path) != record["sha256"]:
        raise ValueError(f"Archived evidence hash changed: {path}")
    return path


def _copy_frame(base, record, folder, name):
    path = _bound_path(base, record)
    target = folder / "images" / (name + path.suffix.lower())
    shutil.copyfile(path, target)
    return {"path": target.relative_to(folder).as_posix(), "sha256": record["sha256"]}


def _export_bindings(review, folder):
    source = _read(review / "source_appearance_binding.json")
    candidate = _read(review / "candidate_appearance_binding.json")
    bindings = normalize_bindings(source, candidate)
    if isinstance(source.get("source_video"), dict) and source["source_video"].get("path"):
        _bound_path(review, source["source_video"])
    (folder / "images").mkdir()
    frames = [
        {
            "ordinal": frame["ordinal"],
            "raw_video_frame_index": frame["raw_video_frame_index"],
            "image": _copy_frame(review, frame, folder, f"source-{index:02}"),
        }
        for index, frame in enumerate(bindings["frames"])
    ]
    evidence = [
        {"id": item["id"], "kind": item["kind"], **_copy_frame(review, item, folder, f"candidate-{index:02}")}
        for index, item in enumerate(bindings["candidate_evidence"])
    ]
    _write(folder / "source-binding.json", {"source_video_sha256": bindings["source_video_sha256"], "frames": frames})
    _write(folder / "candidate-binding.json", {"evidence": evidence})


def _candidate_mask(product, proof, response):
    scene = _read(product / "scene.json")
    if sha(product / "scene.json") != proof["scene_sha256"]:
        raise ValueError("Archived scene hash changed")
    targets, context, groups = visual_inventory(scene)
    assigned = {member for members in groups.values() for member in members}
    actual = sorted((targets.keys() - assigned) | groups.keys())
    mask = _mask(product / "render_mask.png")
    optional = set()
    if groups or proof.get("recover_visible_context") is True:
        segmentation = {}
        for name in ("segmentation.npy", "render_segmentation.json"):
            path = product / name
            if sha(path) != proof["group_segmentation"][name]["sha256"]:
                raise ValueError(f"Archived {name} hash changed")
            segmentation[name] = path
        labels = np.load(segmentation["segmentation.npy"], allow_pickle=False)
        ownership = _read(segmentation["render_segmentation.json"])
        if proof.get("recover_visible_context") is True:
            visible = set(np.unique(labels))
            optional = {
                row["id"] for row in ownership["entities"]
                if row["id"] in context and context[row["id"]]["role"] == "context"
                and row["id"] not in assigned | targets.keys() | groups.keys() and visible.intersection(row["labels"])
            }
        recovered = recovered_context_ids(response, optional)
        if groups or recovered:
            mask = grouped_render_mask(labels, ownership, mask, scene, recovered)
    return actual, sorted(optional), mask


def _build_packet(home, folder):
    request = _read(home / "request.json")
    review = home / "review"
    product = home / request["run"]
    proof = _read(home / "evidence.json")
    response_path = review / "vision_response.json"
    audit_path = review / "unknown_evidence_review.json"
    audit = None
    if audit_path.is_file():
        audit = _read(audit_path)
        for key, filename in (("original", "vision_response.json"), ("source", "source_appearance_binding.json"),
                              ("candidate", "candidate_appearance_binding.json")):
            if sha(review / filename) != audit[key]["sha256"]:
                raise ValueError(f"Archived supplemental review no longer binds {filename}")
        if saved := audit.get("refined"):
            response_path = review / "evidence_review_response.json"
            if sha(response_path) != saved["sha256"]:
                raise ValueError("Archived supplemental review response hash changed")
    response = _read(response_path)
    historical_form = response.pop("form_judgments", None)
    if historical_form is not None:
        _write(folder / "historical-form-judgments.json", historical_form)
    _export_bindings(review, folder)
    shutil.copyfile(review / "source_catalog_normalized_v7.json", folder / "catalog.json")
    _write(folder / "review.json", response)
    actual, optional, mask = _candidate_mask(product, proof, response)
    Image.fromarray(mask.astype(np.uint8) * 255).save(folder / "candidate-mask.png")

    reference = home / request["mask"]
    shutil.copyfile(reference, folder / "reference-mask.png")
    visual = {
        "catalog": "catalog.json",
        "review": "review.json",
        "source_binding": "source-binding.json",
        "candidate_binding": "candidate-binding.json",
        "candidate_ids": actual,
        "optional_context_ids": optional,
        "reference_mask": "reference-mask.png",
        "candidate_mask": "candidate-mask.png",
    }
    if audit is not None:
        fields = ("status", "baseline_unknown", "final_unknown", "pending", "needs_review", "object_unknown_breakdown",
                  "unresolved_correspondence", "unreviewed_scoring_items", "unresolved_request_ids")
        _write(folder / "unknown-evidence-review.json", {key: audit[key] for key in fields if key in audit})
        visual["evidence_review"] = "unknown-evidence-review.json"
    if request.get("visual_domain"):
        domain_path = home / request["visual_domain"]
        domain = _read(domain_path)
        if (domain["source_only_pixels"] is not True or domain["mask_sha256"] != sha(reference)
                or domain["sample_video_sha256"] != proof["source_video_sha256"]):
            raise ValueError("Archived visible domain does not bind the source")
        visible = _bound_path(domain_path.parent, domain["known_visible_domain"])
        occluded = _bound_path(domain_path.parent, domain["human_occlusion_ignore"])
        resolution = mask.shape[1], mask.shape[0]
        if not np.array_equal(_mask(visible, resolution), ~_mask(occluded, resolution)):
            raise ValueError("Archived visible domain and occlusion masks must be complements")
        shutil.copyfile(visible, folder / "visible-domain.png")
        visual["visible_domain"] = "visible-domain.png"

    packet = {"version": 1, "visual": visual}
    physics = home / "physics" / "operation" / "physical_quality.json"
    if physics.is_file():
        record = _read(physics)
        output = {key: record[key] for key in ("version", "weights", "reproduction", "hard_failures")}
        for field in ("unknown_evidence_review", "unknown_evidence_origins"):
            if field in record:
                output[field] = record[field]
        output["objects"] = [
            {"body": row["body"], "dimensions": {
                name: {"checks": dim["checks"]} for name, dim in row["dimensions"].items()
            }}
            for row in record["objects"]
        ]
        _write(folder / "physics.json", output)
        packet["physics"] = {"quality": "physics.json"}
    _write(folder / "packet.json", packet)
    return historical_form is not None


def export_round(home: Path, output: Path) -> Path:
    """Export a local round with a completed visual review and optional physics."""
    if output.exists():
        raise FileExistsError(f"Choose a new export directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp) / "packet"
        folder.mkdir()
        historical_form = _build_packet(home, folder)
        result = score_packet(folder / "packet.json")
        if historical_form:
            archived = _read(home / "score.json")["criteria"]
            computed = {name: item["score"] for name, item in result["visual"]["criteria"].items()}
            if computed != archived:
                raise ValueError("Archived form-review extension changed the score and requires its original scorer")
        folder.rename(output.resolve())
    return output / "packet.json"
