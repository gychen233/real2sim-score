"""Command-line interface for the offline evidence scorer."""

import argparse
import json
import sys
from pathlib import Path

from jsonschema import ValidationError

from .export import export_round
from .scoring import PHYSICS_MAX, PHYSICS_WEIGHTS, VISUAL_MAX, score_packet
from .visual_protocol import detailed_review_schema, review_schema


SCORE_COLUMNS = ("Criterion", "Score", "Awarded unknown credit")


def _points(value):
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _score(value, maximum):
    return "Unavailable" if value is None else f"{_points(value)} / {_points(maximum)}"


def _row(label, value, maximum, unknown=None):
    credit = "" if unknown is None else _points(unknown)
    return label, _score(value, maximum), credit


def _score_rows(result):
    visual, physics = result["visual"], result["physics"]
    if visual:
        yield _row("Visual", visual["score"], visual["max_score"], visual["unknown_credit"])
        for name, label in (("appearance", "Appearance"), ("object_correctness", "Object correctness"), ("layout", "Layout")):
            item = visual["criteria"][name]
            yield _row(label, item["score"], item["max_score"], item.get("unknown_credit", 0))
    else:
        yield _row("Visual", None, VISUAL_MAX)

    if physics:
        yield _row("Physics", physics["score"], physics["max_score"], physics["feedback"]["unknown_credit"])
        yield _row("Per-object physics", physics["object_score"], physics["object_max_score"])
        criteria = physics["feedback"]["criteria"]
        for name, label in (
            ("collision_mesh", "Collision mesh"),
            ("cavity_clearance", "Cavity clearance"),
            ("penetration_contact", "Penetration and contact"),
            ("joints_parameters", "Joints and physical parameters"),
        ):
            item = criteria.get(name)
            if item is not None:
                maximum = item["score"] + item["known_deduction"]
                yield _row(label, item["score"], maximum, item["unknown_credit"])
        reproduction = criteria.get("reproduction", {})
        yield _row("Action reproduction", physics["reproduction_score"],
                   PHYSICS_WEIGHTS["reproduction"], reproduction.get("unknown_credit"))
    else:
        yield _row("Physics", None, PHYSICS_MAX)


def _evidence_notes(result):
    visual = result["visual"] or {}
    audit = visual.get("unknown_evidence_review", {})
    if breakdown := audit.get("object_unknown_breakdown"):
        direct = breakdown["direct_stage_credit"] + breakdown["direct_correspondence_credit"]
        yield (
            f"Object unknown credit includes {direct:g} direct credit, "
            f"{breakdown['unlocked_known_stage_points']:g} from unlocked stages, and "
            f"{breakdown['lowest_object_selection_effect']:g} from lowest-object selection."
        )
    physics = result["physics"] or {}
    if origins := physics.get("unknown_evidence_origins"):
        details = ", ".join(f"{name.replace('_', ' ')} {value:g}" for name, value in origins.items())
        yield f"Physics unknown credit by source: {details}."


def markdown(result):
    lines = [
        "# Real2Sim score", "",
        f"**Total** {_score(result['total_score'], result['max_score'])}", "",
        f"Evidence status **{result['status']}**", "",
        "| " + " | ".join(SCORE_COLUMNS) + " |",
        "| --- | ---: | ---: |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in _score_rows(result))
    for note in _evidence_notes(result):
        lines.extend(("", note))
    lines.extend(("", "[Per-object scores, evidence and deductions](score.json)", ""))
    return "\n".join(lines)


def _terminal_summary(result):
    rows = [SCORE_COLUMNS, *_score_rows(result)]
    criterion_width, score_width, credit_width = (max(map(len, column)) for column in zip(*rows))
    lines = [f"{_score(result['total_score'], result['max_score'])} ({result['status']})", ""]
    lines.extend(
        f"{label:<{criterion_width}}  {value:>{score_width}}  {credit:>{credit_width}}".rstrip()
        for label, value, credit in rows
    )
    for note in _evidence_notes(result):
        lines.extend(("", note))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    score = commands.add_parser("score", help="Score an evidence packet")
    score.add_argument("packet", type=Path)
    score.add_argument("--output", type=Path, required=True, help="New directory for JSON and Markdown reports")
    schema = commands.add_parser("review-schema", help="Print the visual review JSON Schema")
    schema.add_argument("--format", choices=("current", "detailed", "base"), default="current")
    export = commands.add_parser("export-round", help="Export a completed local 74-series round")
    export.add_argument("round", type=Path)
    export.add_argument("--output", type=Path, required=True, help="New evidence directory")
    args = parser.parse_args(argv)
    if args.command == "review-schema":
        spec = review_schema() if args.format == "base" else detailed_review_schema(scoped_coarse=args.format == "current")
        print(json.dumps(spec, indent=2, ensure_ascii=False))
        return 0
    try:
        if args.command == "export-round":
            print(export_round(args.round, args.output))
            return 0
        result = score_packet(args.packet)
        report = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "score.json").write_text(report, encoding="utf-8")
        (args.output / "score.md").write_text(markdown(result), encoding="utf-8")
    except ValidationError as error:
        where = ".".join(str(item) for item in error.absolute_path)
        print(f"Visual review validation failed at {where or 'root'}: {error.message}", file=sys.stderr)
        return 2
    except (OSError, ValueError, IndexError, KeyError, TypeError, OverflowError) as error:
        print(f"Scoring failed: {error}", file=sys.stderr)
        return 2
    print(_terminal_summary(result))
    print(f"\nReports: {args.output / 'score.md'}, {args.output / 'score.json'}")
    return 0
