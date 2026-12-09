"""Turn confirmed ratings into feedback for the simulation model."""

from collections import defaultdict


MAX_RECOMMENDATIONS = 5

LABELS = {
    "collision_mesh": "碰撞网格", "cavity_clearance": "空腔、开口与间隙",
    "penetration_contact": "穿模与接触", "joints_parameters": "关节与物理参数", "reproduction": "复现",
}

SIMULATION_CHANGES = {
    "enabled_collision_bounds": ("碰撞体注册与变换", "为该物体配置有效的原生碰撞体，统一米制尺度和物体局部变换。"),
    "collision_triangles": ("碰撞网格", "移除零面积碰撞三角面，重建受影响的局部碰撞网格并保留原壁厚和开口。"),
    "collision_visual_local_bounds": ("碰撞体尺寸与偏移", "将碰撞体实际接触的边界与可见物体的功能面贴合。支撑体以顶面和边缘为准，保留底部所需的实体厚度。"),
    "collision_functional_surface_fit": ("局部功能碰撞面", "让实际接触处的碰撞面贴合可见网格。补齐缩进或缺失的覆盖，削掉凸出的碰撞部分。"),
    "cavity_entry": ("入口碰撞几何", "重建入口截面与导向面，为配合件保留真实的入口和连续通道。"),
    "cavity_blocking": ("侧壁与止挡", "在原模型的实体侧壁或止挡处补齐连续碰撞面，保留相应开口。"),
    "cavity_support": ("空腔支撑面", "在空腔的实际内底、内壁或承托台阶处添加对应碰撞面，使配合件由实体接触承重。"),
    "pair_depth": ("接触求解", "增加刚体求解的子步数或接触迭代，减少碰撞时的法向压入。需要更硬的接触时，降低接触约束时间常数，同时满足求解步长对应的稳定下限。"),
    "active_surface_barrier": ("碰撞采样和功能表面", "提高碰撞采样频率，保留实际实体边界处的连续碰撞面。碰撞表面应与真实表面贴合。"),
    "persistent_penetration": ("接触柔顺性与碰撞几何", "减小持续接触的法向柔顺性。重合的碰撞实体须分开，功能接触面按真实间隙布置。"),
    "visible_intersection": ("功能碰撞面", "将发生穿插处的碰撞面贴到可见实体表面，为薄壁和止挡保留连续的碰撞边界。"),
    "mass_inertia_sanity": ("刚体质量与惯量", "按米、千克制设置质量和质心，为动态刚体设置有限正定的惯量张量。"),
    "friction_sanity": ("接触材料", "把异常摩擦系数改成符合两接触面材质的有限非负值。"),
    "joint_axis_parameters_and_limits": ("原生关节", "按真实铰轴或滑轨方向定义原生关节，设置物理限位和非负的关节摩擦、阻尼。"),
    "anomaly_penetration": ("实体碰撞面", "在穿越位置保留连续碰撞面，使实际阻挡面贴合可见实体。"),
    "anomaly_contact_response": ("接触几何与材料", "让碰撞面贴合实际边界，按接触材料设置摩擦与回弹。"),
    "anomaly_support": ("支撑面与连接", "将承重位置设为实际支撑面，使用刚体接触或原生连接维持末态。"),
    "anomaly_jitter": ("接触与关节求解", "调整接触阻尼和求解设置，避免静止接触反复注入能量。"),
    "anomaly_constraint_motion": ("刚体与关节约束", "按真实连接设置关节轴、行程和止挡，保持部件运动连续。"),
}

FINDINGS = {
    "collision_visual_local_bounds": "碰撞体与可见网格在物体局部坐标中的边界存在实测偏差。",
    "collision_functional_surface_fit": "局部接触位置的可见表面和碰撞面偏差超出容差。",
    "pair_depth": "这一对刚体的碰撞压入量超过容差。",
    "active_surface_barrier": "短程施力探针越过了预期的实体碰撞表面。",
    "persistent_penetration": "刚体接触压入超过容差的持续时间过长。",
    "visible_intersection": "可见实体表面发生穿插。",
}


def contact_defects(check, evidence):
    if check == "persistent_penetration":
        return [row for row in evidence if row["longest_over_tolerance_s"] > .05]
    return [row for row in evidence if row["peak_m"] > row.get("peak_limit_m", 3 * row["tolerance_m"])]


def explain(body, dimension, check, deduction):
    name = check["check"]
    evidence = check.get("evidence")
    target, change = SIMULATION_CHANGES.get(name, (None, None))
    if body is not None:
        objects = [body]
    elif isinstance(evidence, dict):
        definition = evidence.get("definition", {})
        objects = [definition[key] for key in ("body", "reference") if key in definition]
        objects.extend(evidence.get("bodies", []))
    else:
        objects = []
    issue = dict(criterion=dimension, check=name, objects=objects, deduction=deduction, evidence=evidence,
                 finding=FINDINGS.get(name), simulation_target=target, recommendation=change)
    if body is None and isinstance(evidence, dict):
        issue["finding"] = evidence.get("note")
    if name in {"pair_depth", "persistent_penetration"} and evidence:
        issue["evidence"] = contact_defects(name, evidence)
        issue["objects"].extend(sorted({row["other"] for row in issue["evidence"]} - {body}))
    return issue


def score_feedback(dimensions, max_score, body=None):
    """Express known score, awarded unknown credit, and known loss on the same scale."""
    active = [part for part in dimensions.values() if part["points"] is not None]
    normalizer = max_score / sum(part["weight"] for part in active)
    scores, defects = {}, []
    for name, part in dimensions.items():
        scores[name] = None
        if part["points"] is None:
            continue
        verified = unknown = deducted = 0.0
        for section in (part.get("components") or {"whole": part}).values():
            applicable = sum(c["weight"] for c in section["checks"] if c["status"] != "not_applicable")
            if not applicable:
                continue
            scale = normalizer * section["weight"] / applicable
            for check in section["checks"]:
                value = scale * check["weight"]
                if check["status"] == "pass":
                    verified += value
                if check["status"] == "unverified":
                    unknown += value
                if check["status"] == "fail":
                    earned = scale * check["earned"]
                    loss = value - earned
                    verified += earned
                    deducted += loss
                    defects.append(explain(body, name, check, loss))
        scores[name] = dict(label=LABELS[name], known_score=verified, unknown_credit=unknown,
                            known_deduction=deducted, score=verified + unknown)
    defects.sort(key=lambda item: (-item["deduction"], item["criterion"], item["check"]))
    return dict(criteria=scores, deductions=defects)


def scene_feedback(quality):
    objects = quality["objects"]
    for row in objects:
        row["feedback"] = score_feedback(row["dimensions"], quality["object_max_score"], row["body"])
    reproduction = quality["reproduction"]
    if reproduction is not None:
        reproduction["feedback"] = score_feedback({"reproduction": reproduction}, reproduction["weight"])
    selected = objects[:len(quality["selected"])]
    if not selected or reproduction is None:
        return dict(criteria={}, recommendations=[], unattributed_deductions=[],
                    known_score=None, unknown_credit=None, known_deduction=None)
    fields = ("known_score", "unknown_credit", "known_deduction", "score")
    criteria = {}
    issues = {}
    sources = [(row["body"], row["feedback"], 1 / len(selected)) for row in selected]
    sources.append((None, reproduction["feedback"], 1))
    for body, feedback, factor in sources:
        for name, score in feedback["criteria"].items():
            if score is None:
                continue
            values = criteria.setdefault(name, defaultdict(float))
            for field in fields:
                values[field] += score[field] * factor
        for issue in feedback["deductions"]:
            key = issue["criterion"], issue["check"]
            group = issues.setdefault(key, dict(criterion=key[0], check=key[1], selected_objects=set(),
                                                scope="object" if body is not None else "scene",
                                                known_deduction=0, simulation_target=issue["simulation_target"],
                                                finding=issue["finding"], recommendation=issue["recommendation"],
                                                examples={}))
            group["selected_objects"].update([body] if body is not None else issue["objects"])
            group["known_deduction"] += issue["deduction"] * factor
            if key[1] in {"pair_depth", "persistent_penetration"}:
                for sample in issue["evidence"]:
                    pair = tuple(sorted((body, sample["other"])))
                    item = dict(objects=list(pair), peak_mm=1000 * sample["peak_m"],
                                peak_time_s=sample["peak_time_s"],
                                longest_over_tolerance_s=sample["longest_over_tolerance_s"])
                    if sample.get("collision_parts"):
                        item["collision_parts"] = sample["collision_parts"]
                    priority = "peak_mm" if key[1] == "pair_depth" else "longest_over_tolerance_s"
                    if item[priority] > group["examples"].get(pair, {}).get(priority, -1):
                        group["examples"][pair] = item
            elif issue["evidence"] is not None:
                evidence = issue["evidence"]
                feature = evidence.get("feature") if isinstance(evidence, dict) else None
                pair_ids = tuple(evidence.get("pairs", [])) if isinstance(evidence, dict) else ()
                group["examples"].setdefault((body, feature, pair_ids),
                                             dict(objects=issue["objects"], evidence=evidence))
    for group in issues.values():
        group["selected_objects"] = sorted(group["selected_objects"])
        group["known_deduction"] = round(group["known_deduction"], 6)
        group["examples"] = sorted(group["examples"].values(), key=lambda example: -example.get("peak_mm", 0))[:3]
    aggregate = {field: round(sum(row[field] for row in criteria.values()), 6) for field in fields}
    ordered = sorted(issues.values(), key=lambda group: (-group["known_deduction"], group["check"]))
    return dict(**aggregate, criteria={name: dict(label=LABELS[name], **{k: round(v, 6) for k, v in data.items()})
                                      for name, data in criteria.items()},
                recommendations=[group for group in ordered if group["simulation_target"]][:MAX_RECOMMENDATIONS],
                unattributed_deductions=[group for group in ordered if not group["simulation_target"]])
