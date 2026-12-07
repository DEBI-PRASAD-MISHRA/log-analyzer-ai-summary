# Log Analyzer with AI Summary

Count errors by type and UTC hour, plot them, and generate a short incident summary. The included server log is synthetic. Python and pandas compute the counts. Matplotlib renders a two-panel chart. The default report runs offline.

## Run

Use Python 3.10+ from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python analyzer.py
```

Open `report/errors.png`, `report/counts.json`, and `report/summary.txt`. The sample has 11 valid records and 6 errors. Timeout occurs 3 times, DatabaseError twice, and ValidationError once. The busiest hour starts at 09:00 UTC with 4 errors.

## Compare two AI prompts

Set `OPENAI_API_KEY` in your environment, then run:

```bash
python analyzer.py --ai brief
python analyzer.py --ai handoff
```

The two commands each make one OpenAI Chat Completions API request, which may incur charges. Set `OPENAI_MODEL` to a compatible model available to your account (default `gpt-4o-mini`). The request contains the aggregate counts from the bundled sample. The two prompts use the same facts. One requests two sentences and the other requests a shift handoff. Compare `report/ai-brief.txt` and `report/ai-handoff.txt` against `counts.json`, checking the total, top error type and peak hour. Model output can vary.

## Input and tests

For offline analysis, pass another file with the same space-delimited format:

```text
2026-04-01T09:02:00Z ERROR Timeout Upstream response exceeded deadline
```

The fields are UTC timestamp, level (`INFO`, `WARN`, or `ERROR`), category, and free-text message. Blank lines are ignored. Malformed records are counted and skipped. Each observed hour is included, even if it contains zero errors. Hours absent from the input have no data.

```bash
python analyzer.py samples/server.log --out report
python -m unittest discover -s tests -v
```
