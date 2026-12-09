# Musical keyboard

Round 1 scored **86.3127 / 100** with **5.750000** points of unknown credit.

| Criterion | Score | Unknown credit |
| --- | ---: | ---: |
| **Visual** | 51.5067 / 55 | 5.750000 |
| Intrinsic appearance | 8.5000 / 10 | 0.500000 |
| Object correctness | 28.8000 / 30 | 5.250000 |
| Foreground layout | 14.2067 / 15 | 0.000000 |
| **Physics** | 34.8060 / 45 | 0.000000 |
| Collision mesh | 9.3056 / 12.5 | 0.000000 |
| Penetration and contact | 6.2500 / 6.25 | 0.000000 |
| Joints and physical parameters | 6.2500 / 6.25 | 0.000000 |
| Action reproduction | 13.0000 / 20 | 0.000000 |

The original video cycles from the outer keys toward the center and back. The simulation script sends six two-key press commands. Several measured keys stay near the 0.056 rad upper travel limit after the command returns to zero, so later strokes lack the expected depression and return. The four action-response segments earned 0/7. The stationary end state earned 8/8 and physical anomaly checks earned 5/5, for 13/20 in action reproduction. The 7-point loss is a confirmed deduction.

[Genesis replay](genesis.mp4) · [Score JSON](score.json) · [All cases](../README.md)
