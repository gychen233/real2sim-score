"""Visual scoring groups over existing Genesis registrations."""

import re

import numpy as np


def declared_groups(scene):
    config = scene.get("caller_scene_config")
    return config.get("visual_scoring_groups", {}) if isinstance(config, dict) else {}


def visual_inventory(scene):
    targets = {row["id"]: row for row in scene["objects"]}
    context = {
        row["id"]: row for row in scene.get("support", {}).get("registered_context", [])
        if row["role"] in {"support", "context"}
    }
    groups = declared_groups(scene)
    if not isinstance(groups, dict):
        raise ValueError("visual_scoring_groups must map group IDs to member ID lists")
    registered = targets.keys() | context.keys()
    selected = set()
    for group, members in groups.items():
        if not isinstance(group, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", group):
            raise ValueError(f"Invalid or reused visual group ID: {group}")
        if (
            not isinstance(members, list) or not members
            or (group in registered and group not in members)
            or not all(isinstance(member, str) and member in registered for member in members)
            or len(set(members)) != len(members) or selected.intersection(members)
        ):
            raise ValueError(f"Visual group {group} requires uniquely owned registered members")
        selected.update(members)
    return targets, context, groups


def grouped_render_mask(segmentation, label_map, render_mask, scene, recovered=()):
    targets, context, groups = visual_inventory(scene)
    records = {row["id"]: row for row in label_map["entities"]}
    if label_map["source"] != "actual_Genesis_segmentation_idx_dict" or len(records) != len(label_map["entities"]):
        raise ValueError("Expected a unique Genesis segmentation label map")
    if (
        segmentation.shape != render_mask.shape
        or segmentation.dtype.kind not in "iu"
        or not np.array_equal(np.isin(segmentation, label_map["target_mask_indices"]), render_mask)
    ):
        raise ValueError("Genesis labels do not reproduce the original render mask")
    ids = {member for members in groups.values() for member in members}
    if ids.intersection(recovered) or not set(recovered) <= context.keys():
        raise ValueError("Recovered context must be registered separately from scored groups")
    ids.update(recovered)
    labels = set()
    seen_targets = set()
    target_labels = set()
    for row in records.values():
        if row["id"] not in targets and row["id"] not in ids:
            continue
        obj = targets.get(row["id"], context.get(row["id"]))
        if row["role"] != obj["role"] or row["entity_idx"] != obj["entity_idx"]:
            raise ValueError(f"Genesis label ownership differs for {row['id']}")
        for label in row["labels"]:
            value = label_map["label_to_entity_link_geom"][str(label)]
            entity_idx = value[0] if isinstance(value, list) else value
            if entity_idx != row["entity_idx"]:
                raise ValueError(f"Genesis label {label} belongs to another entity")
        if row["id"] in targets:
            seen_targets.add(row["id"])
            target_labels.update(row["labels"])
        else:
            labels.update(row["labels"])
    if not ids <= records.keys() or seen_targets != targets.keys():
        raise ValueError("Genesis segmentation is missing declared target or group members")
    if target_labels != set(label_map["target_mask_indices"]):
        raise ValueError("Genesis target labels differ from the registered targets")
    if labels.intersection(label_map["background_indices"]) or labels.intersection(label_map["target_mask_indices"]):
        raise ValueError("Group labels overlap the background or existing target mask")
    return render_mask | np.isin(segmentation, list(labels))
