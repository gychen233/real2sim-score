# Eight real-scene first scores

Each row compares one real source video with the first Genesis candidate for that case. The pipeline scored round 1 before any refinement round. The first evaluation collected source views, rendered comparison views and recorded physics checks. The requested model configuration was GPT-6.2-sol, high reasoning effort and ultrafast service tier.

All eight scores met the strict unknown-credit target of **under 10 points**. The maximum was **9.10**. This table covers the eight completed cases.

![Frame previews from eight Genesis replays](gallery.jpg)

| Case | Visual / 55 | Physics / 45 | Total / 100 | Unknown credit | Scoring report | Genesis |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Scattered objects | 49.1134 | 32.9440 | 82.0574 | 0.980000 | [Markdown](scattered_objects/score.md) · [JSON](scattered_objects/score.json) | [Replay](scattered_objects/genesis.mp4) |
| Coins | 45.5686 | 35.1710 | 80.7396 | 3.365385 | [Markdown](coins/score.md) · [JSON](coins/score.json) | [Replay](coins/genesis.mp4) |
| Magnetic tiles | 48.6590 | 38.0290 | 86.6880 | 9.100000 | [Markdown](magnetic_tiles/score.md) · [JSON](magnetic_tiles/score.json) | [Replay](magnetic_tiles/genesis.mp4) |
| Shape puzzle | 44.9455 | 33.7410 | 78.6865 | 7.380000 | [Markdown](shape_puzzle/score.md) · [JSON](shape_puzzle/score.json) | [Replay](shape_puzzle/genesis.mp4) |
| Stamps and tray | 47.9323 | 41.8470 | 89.7793 | 2.840000 | [Markdown](stamps/score.md) · [JSON](stamps/score.json) | [Replay](stamps/genesis.mp4) |
| Musical keyboard | 51.5067 | 34.8060 | 86.3127 | 5.750000 | [Markdown](musical_keyboard/score.md) · [JSON](musical_keyboard/score.json) | [Replay](musical_keyboard/genesis.mp4) |
| Watercolors | 50.5317 | 37.3710 | 87.9027 | 0.910000 | [Markdown](watercolors/score.md) · [JSON](watercolors/score.json) | [Replay](watercolors/genesis.mp4) |
| Wire basket | 43.0881 | 31.6630 | 74.7511 | 1.080000 | [Markdown](wire_basket/score.md) · [JSON](wire_basket/score.json) | [Replay](wire_basket/genesis.mp4) |

## How to interpret the results

Unknown credit is the portion of the awarded score attributable to unresolved evidence. The 74-series rubric tracks direct unknown credit and the effects on later scoring stages and lowest-object selection. Confirmed missing or extra objects lose object correctness points. Measured physics failures are scored as deductions. Passing the unknown-credit target can coexist with confirmed reconstruction defects.

Six results came from revision v11. Scattered objects and watercolors came from revision v12, which updated builder preflight. The preflight check left the six v11 candidate programs unchanged. The repository includes the archived reports and Genesis replays. It records the source videos by SHA-256. The [synthetic packet](../synthetic/packet.json) includes all evidence needed to run the standalone scoring CLI.
