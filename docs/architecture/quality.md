# Quality sorting: defective parts and the THX-02 evaluation

The cell sorts by type and quality into six bins (`E_Bin`): TypeA, TypeB, TypeC for ok parts of
class 0, 1, 2, then Rework, Scrap, and Quarantine for parts that were not identified.
`F_SelectBin` routes by the quality in the decision message (`E_Quality`: Unknown 0, Ok 1,
Rework 2, Scrap 3). This page covers where the twin's defective parts come from, how a run is
judged against them, and how well THX-02 tells them apart.

## Defective parts in the twin

A part has a quality, `ok`, `rework` or `scrap` (`PartSpec.quality`, `PartTruth.quality`,
default `ok`). A scenario can add defects to its supply:

```yaml
spawn:
  defects: {rework: 0.15, scrap: 0.15}   # default: none
```

The qualities come from their own random stream (seeded with the scenario seed), so adding
defects leaves the classes, poses and spacing of a scenario unchanged. `config/scenarios/
p6_quality.yaml` is `p2_demo` with 15 % rework and 15 % scrap.

Defects are visible to the camera. Every pooled part body carries thin, flat ellipsoids on its top
face (`DEFECT_MARKS` in `src/airc/twin/scene.py`): geom group 5, no collisions, outside the parts'
geom group, so the suction ray and the photo-eyes ignore them. They are built transparent; on
spawn the twin makes the marks of the part's quality opaque, so the model is never rebuilt.

- rework: a dark brown stain, a few percent of the top;
- scrap: a charred black burn with a scorched rim over about half of the top, off centre.

![ok, rework and scrap parts as cam_inspect sees them](../images/defects_example.png)

Thin dark scratch lines were tried first and dropped: on the jar and the can they cut YOLOE's
confidence below the 0.6 threshold or turned a jar into a can. With the stain and the burn, the
cell's detector (YOLOE-26 with visual prompts) found all parts of the evaluation below with the
right class except one scrap part (59/60, confidence p50 0.91 to 0.93 for every quality).

The pool's parked bodies are transparent as well, so the showcase camera no longer shows them
lying next to the cell ([showcase render](../images/twin_showcase_clean.png)).

## Judging a run

The run report (`airc run`) compares every part in a bin with its expected bin: the type bin for
an ok part, Rework or Scrap for a defective one.

- `wrong_bin`: a part in a bin other than its expected bin (Quarantine included); for defect-free
  runs this is the same count as before.
- `quality_correct` / `quality_wrong`: for parts in a type, Rework or Scrap bin, whether the bin's
  quality (type bins = ok) is the part's. A defective part in a type bin, an ok part in Rework or
  Scrap and a rework part in Scrap (or the reverse) are wrong. Quarantine judges no quality.

Without a quality decision the PLC's fallback rule sends every identified part to its type bin,
so a `p6_quality` run without THX-02 puts the defective 30 % in type bins.

## THX-02 evaluation

```powershell
python tools/uv_run.py --group vision airc eval quality --seed 401 --parts 60 `
    --out experiments/results/quality_thx02_ref_401.json
python tools/uv_run.py --group vision airc eval quality --seed 401 --parts 60 `
    --replay experiments/results/quality_thx02_ref_401.jsonl `
    --out experiments/results/replayed_401.json                    # offline, same numbers
```

Each sample is one part (random class, ok/rework/scrap in thirds) near PE1 at a random pose,
rendered by `cam_inspect` with the image randomisation. The cell's detector runs on the window
around PE1 and the crop is cut exactly as the vision worker cuts it (box + 10 %). Each detected
part goes through the cell's `DecisionService` with the cell's prompt (free tier, client rate
limit 50 decisions per minute, per-part budget 120 s so no answer is lost to the rate limit).
Every exchange is recorded next to the result; `--replay` reproduces the result offline (with the
prompt and reference images of the code that recorded it).

### What THX-02 is asked

One request per part (`build_request` in `src/airc/decision/thx02.py`) with two images:

1. a **reference**: a good part of the detected class, rendered once by
   `tools/render_quality_refs.py` at PE1, yaw 0, without image randomisation, and cut like a crop
   (`assets/quality_refs/<class>.png`, `decision.reference_dir` in `config/cell.yaml`);
2. the part's crop.

The quality question says that the first image is a good part and the second the part to
inspect, and asks to compare their top surfaces for stains, discoloration and burn marks. The
criteria: `ok` looks like the good part, with no dark area the good part does not have;
`rework` is one small dark spot or stain, much smaller than the top surface; `scrap` is a large
black, charred or dark brown area, burn mark or hole over a third of the top or more (or a
crushed or broken part). The identification question asks whether the second image shows one
whole part of the detected class. A class without a reference file gets the crop alone and the
single-image wording (same defect names, no comparison); it was only tried on dev seed 400
(accuracy 0.63 there, scrap 0/8), so the references matter.

The free tier refuses request bodies over 256 KB (`413`, "the free tier accepts request bodies
up to 256 KB"), although the documentation names 8 MB: the references are 9 to 36 KB and the
largest crop plus reference of the dev seeds was 164 KB as base64, so upscaling the crop is not
an option without a key (and did not help on dev seed 400 either).

### How the prompt was chosen (dev seeds 400 and 403 only)

Tuning used only seeds 400 and 403 (24 parts each, the quality question alone); seeds 401 and
402 were each run once at the end. Accuracy and scrap parts found (the scraps were where
variants differed):

| Variant (each row stands alone) | Dev parts | Accuracy | Scrap found |
|---|---|---|---|
| Old prompt (dents, scratches; crushed, torn) | 400 + 403 | 0.35 | 0/16 |
| Old prompt, crop upscaled to 320 px | 400 | 0.38 | 0/8 |
| Criteria naming stains, discoloration and burns | 400 | 0.63 | 0/8 |
| Same, plus a description of the products' light, closed tops | 400 | 0.71 | 1/8 |
| Same, with `think: true` or with `tta: 4` | 400 | 0.71 | 1/8 |
| Same, scrap criterion also naming a hole | 400 | 0.67 | 1/8 |
| Good part (an ok crop of seed 403) first, comparison wording | 400 | 0.71 | 1/8 |
| Same, scrap criterion also naming a hole | 400 | 0.92 | 7/8 |
| Rendered reference, scrap names a hole | 400 + 403 | 0.81 | 8/16 |
| Same, with `think: true` | 400 + 403 | 0.83 | 10/16 |
| Rendered reference, final criteria (`ok` = no dark area the good part lacks) | 400 + 403 | 0.92 | 12/16 |

The stain was found as soon as the criteria named it. The burn was not: with `think: true` THX-02
explained that the dark disc on the lid "appears to be the internal opening" of the can, so it
read the burn as part of the product. Only showing what the top of a good part looks like
moved it. Through the cell's pipeline (both questions, `airc eval quality`) the dev seeds gave
0.88 (seed 400) and 0.92 (seed 403), `experiments/results/quality_thx02_ref_dev40{0,3}.json`.

### Results (held out)

THX-02 on 2026-11-29, 60 parts per seed, all answered. Before: the old prompt, one image
(`quality_thx02_401.json`, `quality_thx02_402.json`, recorded with the code before this
change; seed 402 with commit `397681d`). After: the
reference and the new criteria (`quality_thx02_ref_401.json`, `quality_thx02_ref_402.json`).

Seed 401 before / after:

| truth \ THX-02 | ok | rework | scrap |
|---|---|---|---|
| ok (20) | 20 / 20 | 0 / 0 | 0 / 0 |
| rework (20) | 15 / 0 | 5 / 20 | 0 / 0 |
| scrap (20) | 20 / 5 | 0 / 0 | 0 / 15 |

Seed 402 before / after:

| truth \ THX-02 | ok | rework | scrap |
|---|---|---|---|
| ok (20) | 20 / 20 | 0 / 0 | 0 / 0 |
| rework (20) | 20 / 0 | 0 / 20 | 0 / 0 |
| scrap (20) | 20 / 3 | 0 / 0 | 0 / 17 |

| | Seed 401 before | Seed 401 after | Seed 402 before | Seed 402 after |
|---|---|---|---|---|
| Accuracy | 0.42 | 0.92 | 0.33 | 0.95 |
| Recall ok / rework / scrap | 1.00 / 0.25 / 0.00 | 1.00 / 1.00 / 0.75 | 1.00 / 0.00 / 0.00 | 1.00 / 1.00 / 0.85 |
| Defect precision / recall | 1.00 / 0.13 | 1.00 / 0.88 | - / 0.00 | 1.00 / 0.93 |
| Identification reliable | 60/60 | 59/60 | 60/60 | 59/60 |
| API round trip p50 / p95 | 176 / 198 ms | 174 / 212 ms | | 177 / 208 ms |

Mean probabilities (ok / rework / scrap) after, seed 401: ok parts 0.78 / 0.16 / 0.06, rework
0.08 / 0.81 / 0.11, scrap 0.27 / 0.18 / 0.55 (seed 402 nearly the same). No ok part was called
defective and no rework part scrap, or the reverse. All misses are scrap parts called ok: on seed
401 four cans and one jar, on seed 402 two cans and one jar; every scrap box was found. The can's
burn, a dark disc on a round lid, is the one THX-02 still takes for an opening at times.

Identification: one scrap box per seed (401: part 40, 402: part 7) got P(yes) below 0.2, so the
cell would quarantine it instead of sending it to Scrap. Before, no part was flagged; the second
image and the damaged box both play a part, which of them was not separated.

The detector saw the same images as before (the change is in what is sent to THX-02, not in the
twin): every part found, with the right class except one scrap part on seed 401 (59/60 and
60/60), confidence p50 0.91 to 0.93. The hosted model is not version-pinned, so the numbers hold
for the date above.
