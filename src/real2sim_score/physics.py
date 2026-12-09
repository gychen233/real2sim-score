"""Original 74 physics aggregation and action reproduction scoring."""

import numpy as np


BEHAVIOR_WEIGHTS = {"behavior_response": 7, "outcome_state": 8}


WEIGHTS = {"collision_mesh": 10, "cavity_clearance": 5, "penetration_contact": 5,
           "joints_parameters": 5, "reproduction": 20}


MAX_SCORE = sum(WEIGHTS.values())


ANOMALY_BUDGET = WEIGHTS["reproduction"] - sum(BEHAVIOR_WEIGHTS.values())


OBJECT_WEIGHTS = {name: weight for name, weight in WEIGHTS.items() if name != "reproduction"}


OBJECT_MAX_SCORE = sum(OBJECT_WEIGHTS.values())


def witness(name, points, passed, evidence=None, *, deduction=None):
    status = ("not_applicable" if passed == "na" else "unverified" if passed is None
              else "pass" if passed else "fail")
    earned = points if status in {"pass", "unverified"} else 0
    if deduction is not None:
        earned = points - deduction
    return dict(check=name, weight=points, status=status, earned=earned, evidence=evidence)


def dimension(name, checks, weight=None):
    applicable = sum(w["weight"] for w in checks if w["status"] != "not_applicable")
    measured = sum(w["weight"] for w in checks if w["status"] in {"pass", "fail"})
    earned = sum(w["earned"] for w in checks)
    weight = WEIGHTS[name] if weight is None else weight
    status = "not_applicable" if not applicable else "verified" if measured == applicable else "unverified"
    return dict(status=status, weight=weight, points=weight * earned / applicable if applicable else None,
                coverage=measured / applicable if applicable else None, checks=checks)


def scene_reproduction(review, hard_failures):
    """Score scene-level behavior and deduct once per confirmed physical incident."""
    components = {}
    invalid_operation = []
    invalid_metrics = {key for issue in hard_failures for key in issue.get("witnesses", [])}
    unexecuted = {issue["segment"]: issue["reason"] for issue in hard_failures
                  if issue["type"] == "unexecuted_source_segment"}
    invalid_trace = any(issue["type"] == "invalid_execution_trace" for issue in hard_failures)
    invalid_actions = {}
    for name, weight in BEHAVIOR_WEIGHTS.items():
        checks = []
        features = review.get(name, [])
        for feature in features:
            item = dict(feature)
            verdict = item["verdict"]
            segment = item.get("index", -1) - (name == "outcome_state")
            if segment in unexecuted:
                verdict = item["verdict"] = "invalid_operation"
                item["note"] = unexecuted[segment]
            elif invalid_trace or invalid_metrics.intersection(item["metrics"]):
                verdict = item["verdict"] = "invalid_operation"
                item["note"] = "这条轨迹的施力或撤力未通过执行校验。"
            if name == "outcome_state" and verdict == "mismatch" and item.get("index", 0) > 0:
                cause = invalid_actions.get(item["index"] - 1)
                if cause and item["metrics"] and set(item["metrics"]) <= set(cause["metrics"]):
                    verdict = item["verdict"] = "invalid_operation"
                    item["observed_verdict"] = "mismatch"
                    item["operation_note"] = cause["note"]
            if verdict == "invalid_operation":
                invalid_operation.append(item)
                if name == "behavior_response" and "index" in item:
                    invalid_actions[item["index"]] = item
            passed = None if verdict in {"unknown", "invalid_operation"} else verdict == "matched"
            checks.append(witness(name, weight / len(features), passed, item))
        components[name] = dimension("reproduction", checks or [witness(name, weight, None)], weight)

    behavior_checks = [row for part in components.values() for row in part["checks"]]
    source_match = "matched"
    if any(row["status"] == "fail" for row in behavior_checks):
        source_match = "mismatch"
    elif any(row["status"] == "unverified" for row in behavior_checks):
        source_match = "unknown"

    anomalies = []
    reviewed_anomalies = [] if invalid_trace else review.get("anomalies", [])
    for incident in sorted(reviewed_anomalies, key=lambda item: -item["deduction"]):
        if any(set(incident["bodies"]) == set(other["bodies"]) and set(incident["pairs"]).intersection(other["pairs"])
               for other in anomalies):
            continue
        anomalies.append(incident)
    debit = sum(incident["deduction"] for incident in anomalies)
    applied = 0
    checks = []
    for incident in anomalies:
        deduction = min(incident["deduction"], ANOMALY_BUDGET - applied)
        if deduction:
            checks.append(witness("anomaly_" + incident["kind"], deduction, False, incident))
            applied += deduction
    remaining = ANOMALY_BUDGET - applied
    if remaining:
        segments = review.get("anomaly_segments") or []
        if segments:
            for row in segments:
                observable = row["status"] == "observed" and not invalid_trace
                checks.append(witness("physical_anomaly_balance", remaining / len(segments),
                                      True if observable else None, row))
        else:
            observable = review.get("anomaly_coverage") == "observed" and not invalid_trace
            checks.append(witness("physical_anomaly_balance", remaining, True if observable else None))
    components["physical_anomalies"] = dimension("reproduction", checks, ANOMALY_BUDGET)
    components["physical_anomalies"].update(incidents=anomalies, raw_deduction=debit, applied_deduction=applied,
                                             coverage_by_segment=review.get("anomaly_segments", []))
    weight = WEIGHTS["reproduction"]
    return dict(status="verified" if all(part["status"] == "verified" for part in components.values()) else "unverified",
                weight=weight, points=sum(part["points"] for part in components.values()),
                coverage=sum(part["weight"] * part["coverage"] for part in components.values()) / weight,
                components=components, match=source_match, invalid_operation=invalid_operation)


def score_objects(objects, hard_failures, reproduction=None):
    ranked = sorted(objects, key=lambda item: (item["score"], item["body"]))
    worst = ranked[:5]
    summary = {name: round(float(np.mean(values)), 3) if values else None for name in OBJECT_WEIGHTS
               for values in [[row["dimensions"][name]["points"] for row in worst
                               if row["dimensions"][name]["points"] is not None]]}
    object_score = float(np.mean([item["score"] for item in worst])) if worst else None
    reproduction_score = reproduction["points"] if reproduction is not None else None
    total = None if object_score is None or reproduction_score is None else round(object_score + reproduction_score, 3)
    return dict(max_score=MAX_SCORE, score=total, object_max_score=OBJECT_MAX_SCORE,
                object_score=round(object_score, 3) if object_score is not None else None,
                reproduction_score=round(reproduction_score, 3) if reproduction_score is not None else None,
                reproduction=reproduction,
                score_basis="deduct_confirmed_defects_only", status="scored" if total is not None else "unverified",
                evidence_complete=(total is not None and reproduction["coverage"] >= .999999
                                   and all(item["coverage"] >= .999999 for item in ranked)),
                hard_gate="failed" if hard_failures else "incomplete" if worst else "unverified",
                hard_failures=hard_failures, object_count=len(ranked), selected=[item["body"] for item in worst],
                selected_dimension_means=summary, objects=ranked)
