# Comparison on test (98 pairs, 25 families)

| matcher | P | R | F1 [95% CI, by family] | acc | F1 cross-store | F1 certain | ms/pair | $/pair |
|---|---|---|---|---|---|---|---|---|
| m0 | 0.441 | 1.000 | 0.612 [0.530, 0.681] | 0.469 | 0.726 | 0.554 | 0.0 | 0.00000 |
| m1 | 0.672 | 1.000 | 0.804 [0.731, 0.865] | 0.796 | 0.863 | 0.765 | 5.9 | 0.00000 |
| m2 single | 0.947 | 0.878 | 0.911 [0.822, 0.977] | 0.929 | 0.923 | 0.952 | 1078.0 | 0.00016 |

Answering "same" for every pair scores F1 0.590.

M2 costs and latency are per pair for all k calls; latency is per call.

## Errors by type (false-match rate for negatives, miss rate for same; Wilson 95% CI)

| type | n | m0 | m1 | m2 single |
|---|---|---|---|---|
| same | 41 | 0/41 [0.000, 0.086] | 0/41 [0.000, 0.086] | 5/41 [0.053, 0.255] |
| storage | 9 | 9/9 [0.701, 1.000] | 1/9 [0.020, 0.435] | 0/9 [0.000, 0.299] |
| ram | 6 | 6/6 [0.610, 1.000] | 0/6 [0.000, 0.390] | 0/6 [0.000, 0.390] |
| colour | 9 | 7/9 [0.453, 0.937] | 7/9 [0.453, 0.937] | 0/9 [0.000, 0.299] |
| pack_size | 9 | 9/9 [0.701, 1.000] | 0/9 [0.000, 0.299] | 0/9 [0.000, 0.299] |
| bundle | 4 | 4/4 [0.510, 1.000] | 3/4 [0.301, 0.954] | 0/4 [0.000, 0.490] |
| different_model | 12 | 12/12 [0.758, 1.000] | 8/12 [0.391, 0.862] | 2/12 [0.047, 0.448] |
| multi | 8 | 5/8 [0.306, 0.863] | 1/8 [0.022, 0.471] | 0/8 [0.000, 0.324] |

Wilson intervals treat pairs as independent; pairs of one family are not, so they run narrow.

## Paired comparisons (same pairs; B minus A)

| A | B | A wrong, B right | A right, B wrong | McNemar p | F1(B)-F1(A) [95% CI] | needed gap | verdict |
|---|---|---|---|---|---|---|---|
| m0 | m1 | 34 | 2 | 0.000 | +0.192 [0.145, 0.245] | 14 pairs | B ahead: the CI excludes 0 |
| m1 | m2 single | 18 | 5 | 0.011 | +0.107 [0.034, 0.181] | 11 pairs | B ahead: the CI excludes 0 |

McNemar also treats pairs as independent; the family-bootstrap CI is the main evidence.
No winner is named when that CI includes 0.

"Needed gap": with this many disagreeing pairs, exact McNemar reaches p < 0.05 only if one
matcher wins at least this many more of them. As accuracy on 98 pairs, that is the gap / 98.

Smallest detectable gap on 98 pairs, by number of disagreeing pairs:

| disagreeing pairs | needed gap | as accuracy |
|---|---|---|
| 5 | none possible | - |
| 10 | 8 | 8.2% |
| 15 | 9 | 9.2% |
| 20 | 10 | 10.2% |
| 30 | 12 | 12.2% |
| 40 | 14 | 14.3% |

## M2 run-to-run consistency

Not measured: one call per pair (k=1).

## Failure examples

### m0: 52 wrong
- p0004, false match (storage), flagged: none, score 0.94
  - SAMSUNG Galaxy S25 Ultra 5G (12GB RAM, 256GB, Titanium Gray)
  - Samsung Galaxy S25 Ultra 5G (Titanium Gray, 512 GB) (12 GB RAM)
- p0005, false match (colour), flagged: none, score 0.82
  - Samsung Galaxy S25 Ultra 5G AI Smartphone (Titanium Black, 12GB RAM, 256GB Storage), 200MP Camera, 5000mAh Ultra Long Battery, QHD+ Dynamic AMOLED 2X, Galaxy AI, Knox Security, S Pen Included
  - Samsung Galaxy S25 Ultra 5G (Titanium Jetblack, 256 GB)
- p0013, false match (storage), flagged: none, score 0.88
  - Samsung Galaxy S25 FE 5G Smartphone with Galaxy AI (Navy, 8GB RAM, 128GB Storage), 12MP Front Camera, ProVisual Engine, Long Battery Life
  - Samsung Galaxy S25 FE 5G (Navy, 256 GB) (8 GB RAM)

### m1: 20 wrong
- p0005, false match (colour), flagged: none, score 0.65
  - Samsung Galaxy S25 Ultra 5G AI Smartphone (Titanium Black, 12GB RAM, 256GB Storage), 200MP Camera, 5000mAh Ultra Long Battery, QHD+ Dynamic AMOLED 2X, Galaxy AI, Knox Security, S Pen Included
  - Samsung Galaxy S25 Ultra 5G (Titanium Jetblack, 256 GB)
- p0014, false match (colour), flagged: none, score 0.82
  - Samsung Galaxy S25 FE 5G Smartphone with Galaxy AI (JetBlack, 8GB RAM, 256GB Storage), 12MP Front Camera, ProVisual Engine, Long Battery Life
  - Samsung Galaxy S25 FE 5G (Navy, 256 GB) (8 GB RAM)
- p0019, false match (colour), flagged: none, score 0.82
  - Samsung Galaxy A56 5G 256 GB, 8 GB RAM, Awesome Light Gray, Mobile Phone
  - Samsung Galaxy A56 5G (Awesome Graphite, 256 GB) (8 GB RAM)

### m2 single: 7 wrong
- p0069, false match (different_model), flagged: none, score 0.95
  - Apple AirPods 4 Wireless Earbuds with Active Noise Cancellation, Adaptive Audio Bluetooth Headset
  - Apple AirPods 4
- p0070, false match (different_model), flagged: none, score 0.95
  - Apple AirPods 4 Wireless Earbuds, Personalised Spatial Audio,Sweat and Water Resistant Bluetooth Headset
  - Apple AirPods 4 Wireless Earbuds with Active Noise Cancellation, Adaptive Audio Bluetooth Headset
- p0072, missed same, flagged: colour, score 0.80
  - OnePlus Buds 3 TWS, in Ear Earbuds with Sliding Volume Control and 49dB ANC Bluetooth Headset
  - OnePlus Buds 3 TWS Earbuds (Blue)
- p0074, missed same, flagged: colour, score 0.55
  - OnePlus Nord Buds 3 Pro Truly Wireless Earbuds with 49dB Active Noise Cancellation Bluetooth Headset
  - OnePlus Nord Buds 3 Pro TWS Earbuds (Blue)

