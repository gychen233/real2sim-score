# Input evidence

The CLI accepts a version 1 JSON manifest. Manifest paths are relative to the manifest's directory. Paths inside visual bindings are relative to their respective binding JSON files. The scorer accepts an absolute path for an existing local file as well.

```json
{
  "version": 1,
  "visual": {
    "catalog": "catalog.json",
    "review": "review.json",
    "source_binding": "source-binding.json",
    "candidate_binding": "candidate-binding.json",
    "candidate_ids": ["block"],
    "reference_mask": "reference-mask.pgm",
    "candidate_mask": "candidate-mask.pgm"
  },
  "physics": {
    "quality": "physics.json"
  }
}
```

Supply both branches for a score out of 100. A single branch produces its own score and an unavailable combined total.

## Visual evidence

| Input | Required content |
| --- | --- |
| Source catalog | `sample_video_sha256`, `expected_object_count`, and a source-only `objects` list with unique `id` values. Names and source evidence can accompany the IDs. The exported normalized v7 catalog has this shape. |
| Source binding | `source_video_sha256` and `frames`. Each frame records the review ordinal, raw video frame index, and an image path and SHA-256. A `source_video` object with `path` and `sha256` can supply the source identity and let the scorer check the original file. |
| Candidate binding | `evidence` records with unique `id`, `kind`, `path`, and `sha256`. Known appearance assessments cite actual initial or material RGB evidence. |
| Visual review | Response matching `real2sim-score review-schema`. The CLI also accepts the two historical formats printed with `--format detailed` and `--format base`. The original full review uses 24 source frames. |
| Candidate IDs | Unique scorable object or group IDs from the reconstructed scene. `optional_context_ids` can list additional visible objects that count only when the review confirms their correspondence. |
| Foreground masks | Reference and candidate foreground images for the same camera view, with mask values above 127 counted as foreground. The candidate mask defines the evaluation resolution. Reference and optional `visible_domain` masks are nearest-neighbor resized to it. |

If group members or recovered context contribute to the score, include their pixels in the candidate mask. The legacy exporter reconstructs that mask from the recorded Genesis segmentation and label map. For manually prepared packets, the caller provides the final mask and keeps the object inventory, masks and visual review aligned to the same case and camera.

## Physics evidence

Use the `physical_quality.json` from the same evaluated round, version 5. The package uses the check records under `objects[].dimensions` and `reproduction.components`. It recomputes aggregate scores from those records. The object dimensions are `collision_mesh`, `cavity_clearance`, `penetration_contact`, and `joints_parameters`.

Each dimension has a `checks` array. A check carries its name under `check`, its `weight`, `status`, `earned` points, and any supporting `evidence`. Known passes earn the full check weight, known failures can earn a partial score, unverified checks carry the rubric's unknown credit, and inapplicable checks have zero earned points and drop out of the applicable weight.

For explicitly prepared inputs, supply `behavior_review` in place of `reproduction`. Its `behavior_response` and `outcome_state` arrays contain ordered review features with a verdict and the referenced trial metrics. The scorer also accepts the original anomaly observations and hard-failure records for that review. See the [synthetic physics evidence](../examples/synthetic/physics.json) for a minimal example.

## Export an archived round

`export-round` reads a 74-series `visual_feedback/round_NN` directory with its completed review, evidence, and rendered product. The paths in the original request and bindings must still resolve on the local machine. If a physics report is present, it adds its scoring checks to the packet. The exported packet contains the copied source frames, candidate evidence, masks, and review data. Keep it local or confirm the intended recipients can receive those inputs before sharing the packet.

For older rounds with experimental `form_judgments`, the exporter preserves those annotations alongside the packet and checks the recomputed visual criteria against the archived score.

When a round includes a supplemental evidence review, the exporter verifies its bindings and carries the revised assessment and review audit into the score report. The audit records remaining evidence limitations and items still awaiting review.

When the upstream audit includes unknown-credit origins, the summary also shows the direct visual allowance, stage unlocking, and lowest-object selection effect. The physics section identifies pending assessment or measurement and records cited view limitations.

The adapter supports rounds whose visual assessments use the vendored review schemas above. Newer archives that use source-qualified visual group splitting or background matching require the corresponding upstream scorer. The [eight-case benchmark](../examples/benchmark/README.md) ships its resulting scores and replays for inspection. The [synthetic packet](../examples/synthetic/packet.json) can be scored directly with this package.
