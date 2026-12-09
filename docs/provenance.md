# Implementation provenance

The scoring code derives from the Real2Sim 74-series independent visual and physics evaluation:

| Package component | Original source |
| --- | --- |
| Multi-frame appearance | `experiment/judge/appearance_multiframe_v1.py` |
| Object correspondence, stage gates and unknown credit | `experiment/judge/evaluate_v3.py`, `experiment/judge/evaluate_v7.py` |
| Visual review schemas and validation | `experiment/judge/object_review_v3.py`, `object_review_v7.py`, `object_review_v8.py`, `experiment/cache/rsi_source_catalog_runtime_review_v8.py` |
| Scoped coarse judgment and foreground layout | `experiment/parallel/rsi_b/scoring74_recovery96/visual_scoring.py` |
| Segmentation and visual scoring groups | `experiment/parallel/rsi_b/scoring74_recovery96/visual_inventory.py` |
| Physical score aggregation and feedback | `scene_pipeline/reproduce/quality.py`, `quality_visual.py`, `quality_feedback.py` |

The portable entry point loads an evidence packet and recomposes the reports. The main scoring rules use the extracted source implementations. The layout loader accepts a precomputed scoring foreground mask and an optional visible domain. The archive adapter exports those masks from the original round and resolves the associated evidence bindings.

The synthetic example is generated for this package. Its images, object review, and physics checks demonstrate calculation and evidence status. The runtime inputs for a live evaluation originate in the existing Real2Sim and Genesis workflow.
