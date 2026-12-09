# Real2Sim Score

Real2Sim Score evaluates how closely a reconstructed simulation matches its source scene. It recomputes the 74-series rubric from a structured visual review, foreground masks, and recorded physics checks. It runs locally on CPU and writes a detailed JSON report and a Markdown summary.

| Branch | Maximum | What it measures |
| --- | ---: | --- |
| Visual | 55 | Intrinsic appearance (10), object correctness (30), foreground layout (15) |
| Physics | 45 | Per-object collision geometry, clearance, contact and physical parameters (25), action reproduction (20) |

## Quick start

From the repository root with Python 3.10 or later:

```sh
python -m pip install .
real2sim-score score examples/synthetic/packet.json --output out/synthetic
```

The synthetic packet scores **47/55 visual**, **37/45 physics**, and **84/100 overall**. The terminal prints the criterion scores and awarded unknown credit. The same breakdown is saved in `out/synthetic/score.md`, and `out/synthetic/score.json` adds the object scores, evidence coverage, and deductions. The example has an `incomplete` evidence status because some observations are explicitly unknown.

The CLI is also available as `python -m real2sim_score`. Python callers can pass a manifest path to `real2sim_score.score_packet(path)`.

## Eight real-scene results

Eight real source videos were scored against eight fresh Genesis simulations in the original evaluation pipeline. All eight first scores had **under 10 points of unknown credit**. The maximum was **9.10**. The [benchmark gallery](examples/benchmark/README.md) contains the breakdowns, Genesis replays, and known reconstruction defects, including the keyboard's failed key response.

[![Eight Genesis replays from the benchmark](examples/benchmark/gallery.jpg)](examples/benchmark/README.md)

The [transparent-container example](examples/archived-result/score.md) also shows the earlier report format and links to the [full JSON](examples/archived-result/score.json).

## Evaluate your evidence

- Prepare a packet using the [input format](docs/input-format.md) and the [synthetic example](examples/synthetic/packet.json). Run `real2sim-score review-schema` for the visual response schema.
- For a supported 74-series archive, export the original round's evidence, then score the exported packet.

  ```sh
  real2sim-score export-round path/to/visual_feedback/round_04 --output out/round_04
  real2sim-score score out/round_04/packet.json --output out/round_04_score
  ```

The original evaluation pipeline captures the frames, produces the independent visual review, and runs the Genesis experiments. This package starts from prepared evidence. The benchmark gallery contains archived results from that pipeline. Use the synthetic packet to reproduce a score from the files included here. See [the input format](docs/input-format.md) for supported evidence and archive formats.

## Scoring rules

**Visual.** The appearance review uses source frames and actual RGB render evidence. Object grading advances from coarse form to detailed geometry to final geometry and surface. Each stage unlocks at 10/10 on the preceding stage. The bottom five object scores are averaged, or all scores if fewer than five. Confirmed missing and extra objects take a zero. Layout is 15 times the foreground mask intersection over union in the evaluated view.

**Physics.** Applicable checks are normalized to 25 points per object, then the bottom five objects are averaged. Action reproduction adds up to 20 points across response (7), outcome (8), and physical anomalies (5).

The original rubric grants credit for explicitly unknown evidence and records it separately from observed credit and confirmed deductions. Read evidence status and unknown credit alongside the numeric score.

## Development

```sh
python -m unittest discover -s tests -v
```

See [implementation provenance](docs/provenance.md) for the original scoring modules and release boundary.
