# Comparison on dev (67 pairs, 17 families)

Dev is the tuning split: these numbers are in-sample and optimistic.

| matcher | P | R | F1 [95% CI, by family] | acc | F1 cross-store | F1 certain | ms/pair | $/pair |
|---|---|---|---|---|---|---|---|---|
| m0 | 0.446 | 0.893 | 0.595 [0.485, 0.673] | 0.493 | 0.667 | 0.553 | 0.0 | 0.00000 |
| m1 | 0.703 | 0.929 | 0.800 [0.667, 0.906] | 0.806 | 0.825 | 0.772 | 5.9 | 0.00000 |

Answering "same" for every pair scores F1 0.589.

## Errors by type (false-match rate for negatives, miss rate for same; Wilson 95% CI)

| type | n | m0 | m1 |
|---|---|---|---|
| same | 28 | 3/28 [0.037, 0.272] | 2/28 [0.020, 0.226] |
| storage | 2 | 2/2 [0.342, 1.000] | 0/2 [0.000, 0.658] |
| ram | 2 | 2/2 [0.342, 1.000] | 0/2 [0.000, 0.658] |
| colour | 10 | 7/10 [0.397, 0.892] | 4/10 [0.168, 0.687] |
| pack_size | 7 | 7/7 [0.646, 1.000] | 0/7 [0.000, 0.354] |
| bundle | 1 | 0/1 [0.000, 0.793] | 0/1 [0.000, 0.793] |
| different_model | 13 | 9/13 [0.424, 0.873] | 7/13 [0.291, 0.768] |
| multi | 4 | 4/4 [0.510, 1.000] | 0/4 [0.000, 0.490] |

Wilson intervals treat pairs as independent; pairs of one family are not, so they run narrow.

## Paired comparisons (same pairs; B minus A)

| A | B | A wrong, B right | A right, B wrong | McNemar p | F1(B)-F1(A) [95% CI] | needed gap | verdict |
|---|---|---|---|---|---|---|---|
| m0 | m1 | 24 | 3 | 0.000 | +0.205 [0.114, 0.312] | 13 pairs | B ahead: the CI excludes 0 |

McNemar also treats pairs as independent; the family-bootstrap CI is the main evidence.
No winner is named when that CI includes 0.

"Needed gap": with this many disagreeing pairs, exact McNemar reaches p < 0.05 only if one
matcher wins at least this many more of them. As accuracy on 67 pairs, that is the gap / 67.

Smallest detectable gap on 67 pairs, by number of disagreeing pairs:

| disagreeing pairs | needed gap | as accuracy |
|---|---|---|
| 5 | none possible | - |
| 10 | 8 | 11.9% |
| 15 | 9 | 13.4% |
| 20 | 10 | 14.9% |
| 30 | 12 | 17.9% |
| 40 | 14 | 20.9% |

## Failure examples

### m0: 34 wrong
- p0007, false match (storage), flagged: none, score 0.93
  - Samsung Galaxy S25 5G Snapdragon (Silver Shadow, 128 GB)
  - Samsung Galaxy S25 5G Smartphone with Galaxy AI (Silver Shadow, 12GB RAM, 256GB Storage), Snapdragon 8 Elite, 50 MP Camera with ProVisual Engine and 4000mAh Battery
- p0008, false match (colour), flagged: none, score 0.83
  - Samsung Galaxy S25 5G Snapdragon (Navy, 256 GB) (12 GB RAM)
  - Samsung Galaxy S25 5G Smartphone with Galaxy AI (Silver Shadow, 12GB RAM, 256GB Storage), Snapdragon 8 Elite, 50 MP Camera with ProVisual Engine and 4000mAh Battery
- p0010, false match (different_model), flagged: none, score 0.85
  - SAMSUNG Galaxy S25 Plus 5G (12GB RAM, 256GB, Navy)
  - Samsung Galaxy S25 5G Snapdragon (Navy, 256 GB) (12 GB RAM)
- p0076, missed same, flagged: none, score 0.63
  - boAt Airdopes 311 Pro w/ 50 HRS Playback, ASAP Charge & Dual Mics ENx Technology Bluetooth Headset
  - boAt Airdopes 311 Pro TWS Earbuds (Active Black)
- p0096, missed same, flagged: none, score 0.55
  - Mi 20000 mAh 33 W Power Bank (Blue, Lithium Polymer)
  - Xiaomi Power Bank 4i 20000mAh Sonic Charge

### m1: 13 wrong
- p0050, false match (colour), flagged: none, score 0.73
  - MOTOROLA Edge 70 Fusion (Pantone COUNTRY AIR, 256 GB) (8 GB RAM)
  - Motorola Edge 70 Fusion 5G (Pantone Orient Blue, 8GB RAM, 256GB Storage) | AI Features | 6.78-inch 144Hz AMOLED | Snapdragon 7s Gen 4 | 50MP + 13MP Camera | 32MP Selfie | 7000mAh | 68W TurboPower
- p0079, false match (colour), flagged: none, score 0.58
  - boAt Airdopes 311 Pro w/ 50 HRS Playback, ASAP Charge & Dual Mics ENx Technology Bluetooth Headset
  - boAt Airdopes 311 Pro TWS Earbuds (Active Black)
- p0080, false match (colour), flagged: none, score 0.61
  - boAt Airdopes 311 Pro w/ 50 HRS Playback, ASAP Charge & Dual Mics ENx Technology Bluetooth Headset
  - boAt Airdopes 311 Pro TWS Earbuds (Dusk Blue)
- p0096, missed same, flagged: none, score 0.53
  - Mi 20000 mAh 33 W Power Bank (Blue, Lithium Polymer)
  - Xiaomi Power Bank 4i 20000mAh Sonic Charge
- p0097, missed same, flagged: none, score 0.47
  - Mi 20000 mAh 33 W Power Bank (Black, Lithium Polymer)
  - Xiaomi Power Bank 4i Sonic Charge

