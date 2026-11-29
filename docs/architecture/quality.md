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
python tools/uv_run.py --group vision airc eval quality --seed 401 --parts 60
python tools/uv_run.py --group vision airc eval quality --seed 401 --parts 60 `
    --replay experiments/results/quality_thx02_401.jsonl          # offline, same numbers
```

Each sample is one part (random class, ok/rework/scrap in thirds) near PE1 at a random pose,
rendered by `cam_inspect` with the image randomisation. The cell's detector runs on the window
around PE1 and the crop is cut exactly as the vision worker cuts it (box + 10 %). Each detected
part goes through the cell's `DecisionService` with the cell's prompt (free tier, client rate
limit 50 decisions per minute, per-part budget 120 s so no answer is lost to the rate limit).
Every exchange is recorded next to the result; `--replay` reproduces the result offline. Seed
400 is for prompt work, seed 401 was run for the numbers below; the prompt was not changed.

Result (`experiments/results/quality_thx02_401.json`, THX-02 on 2026-11-29, 60/60 answered):

| truth \ THX-02 | ok | rework | scrap |
|---|---|---|---|
| ok (20) | 20 | 0 | 0 |
| rework (20) | 15 | 5 | 0 |
| scrap (20) | 20 | 0 | 0 |

Accuracy 0.42 (25/60). Recall: ok 1.00, rework 0.25, scrap 0.00. As a defect detector (rework or
scrap vs ok) precision 1.00, recall 0.125. The five rework parts it found are all boxes (5 of 7
rework boxes); no rework jar or can and no scrap part was flagged. Mean probabilities per truth:
ok parts 0.79 / 0.13 / 0.08 (ok / rework / scrap), rework 0.55 / 0.30 / 0.15, scrap 0.73 / 0.14 /
0.13: the burn hardly moves the scrap probability. Identification was judged reliable for all 60.
API round trip 176 ms p50 / 198 ms p95.

So with the current prompt THX-02 does not sort by quality: in a `p6_quality` run nearly every
defective part would go to its type bin. The prompt's criteria name dents, scratches and labels
(rework) and crushed, torn or leaking parts (scrap), not stains or burns; describing the cell's
defect catalogue in the criteria is the next thing to try, tuned on seed 400 and checked once more
on seed 401. The hosted model is not version-pinned, so the numbers hold for the date above.
