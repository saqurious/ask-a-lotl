# Measuring the output

`run.py` makes a map for each interest set in `topics.yaml`, scores it and writes a scorecard. Run it from the project folder. It uses the model and OpenAlex settings in your `.env`.

```powershell
# A first try: two sets
uv run --project api --group eval python eval/run.py --limit 2

# All sets. Keep the scores file as your baseline.
uv run --project api --group eval python eval/run.py

# After changing a prompt or model: compare
uv run --project api --group eval python eval/run.py --baseline eval/reports/scores-<earlier>.json
```

## What is measured

| Measure | How |
|---|---|
| Papers support the gap, usefulness, specificity, already answered | A model rates each gap against the abstracts it cites |
| Citations of papers not supplied | Checked against the papers the map was made from. Should be 0 |
| Gaps repeating another gap | Close wording, or exactly the same papers |
| Different papers cited, papers without a DOI, median year | Counted |
| Gaps within the prompt's format | A title of up to 8 words; a question of up to 45 words |
| Same papers cited on a repeat run | With `--repeat 3` |
| Time and cost per map | From the run |

## Trusting the judge

By default the model that writes the gaps also rates them, so read its scores as a way to compare runs. To see how far it agrees with you, tick a review sheet and score the same maps again:

```powershell
uv run --project api --group eval python eval/run.py --saved eval/reports/generation-20261223-154322.json --review eval/reports/review-20261223-154322.md
```

`--judge-model <name>` rates with another model on the same endpoint. Its price is counted as your usual model's.

## Cost and repeatability

- A set costs well under a cent in model calls at the default prices, and a run stops at `--max-usd` (0.25). Literature searches count against your OpenAlex allowance.
- The papers for each set are kept in `fixtures/`, so later runs differ only by the prompt or model. `--refresh` fetches them again.
- Ten sets are a small sample. Do not read much into changes of a few tenths.
