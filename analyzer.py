"""Analyze the sample server-log format and produce an hourly error report."""
import argparse
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


SAMPLE = Path(__file__).resolve().parent / "samples" / "server.log"
LINE = re.compile(r"^(\S+) (INFO|WARN|ERROR) ([A-Za-z][A-Za-z0-9_]*) (.+)$")
PROMPTS = {
    "brief": "In two plain-English sentences, summarize the error totals and busiest hour. Mention ties.",
    "handoff": "Write a shift handoff in three bullets: error volume, most frequent error types, and busiest hour. Mention ties.",
}


@dataclass
class Report:
    valid: int
    skipped: int
    by_type: dict
    by_hour: dict

    def facts(self):
        return {"valid_records": self.valid, "malformed_records": self.skipped,
                "error_count": sum(self.by_type.values()), "errors_by_type": self.by_type,
                "errors_by_utc_hour": self.by_hour}


def analyze(lines):
    valid = skipped = 0
    errors = []
    hours_observed = set()
    for line in lines:
        if not line.strip():
            continue
        match = LINE.fullmatch(line.rstrip("\r\n"))
        if match:
            timestamp, level, kind, _ = match.groups()
            try:
                hour = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%dT%H:00Z")
            except ValueError:
                match = None
        if not match:
            skipped += 1
            continue
        valid += 1
        hours_observed.add(hour)
        if level == "ERROR":
            errors.append((hour, kind))
    frame = pd.DataFrame(errors, columns=["hour", "kind"])
    by_type = frame.groupby("kind").size().sort_values(ascending=False, kind="stable")
    by_hour = frame.groupby("hour").size().reindex(sorted(hours_observed), fill_value=0)
    return Report(valid, skipped, by_type.to_dict(), by_hour.to_dict())


def local_summary(report):
    total = sum(report.by_type.values())
    lead = f"{total} error(s) across {report.valid} valid record(s)."
    if not total:
        return lead + " No errors were recorded."
    top = ", ".join(k for k, v in report.by_type.items() if v == max(report.by_type.values()))
    peak = max(report.by_hour.values())
    hours = ", ".join(k for k, v in report.by_hour.items() if v == peak)
    return f"{lead} Most frequent: {top}. Peak UTC hour(s): {hours} ({peak} errors per peak hour)."


def save_chart(report, path):
    fig, (types, hours) = plt.subplots(2, 1, figsize=(9, 6), layout="constrained")
    if report.by_type:
        types.barh(list(report.by_type), list(report.by_type.values()), color="#287475")
        types.invert_yaxis()
    else:
        types.text(0.5, 0.5, "No errors", ha="center", transform=types.transAxes)
    types.set(xlabel="Error count", title="Errors by type")
    keys = list(report.by_hour)
    positions = range(len(keys))
    hours.bar(positions, list(report.by_hour.values()), color="#416493")
    step = max(1, (len(keys) + 5) // 6)
    hours.set_xticks(list(positions)[::step], [k.replace("T", "\n").removesuffix("Z") for k in keys[::step]])
    hours.set(ylabel="Error count", title="Errors by observed hour (UTC)")
    fig.savefig(path, dpi=130)
    plt.close(fig)


def ai_summary(facts, style, api_key, model):
    payload = {"model": model, "messages": [
        {"role": "system", "content": PROMPTS[style] + " Use only the supplied counts. Avoid guessing causes."},
        {"role": "user", "content": json.dumps(facts, sort_keys=True)},
    ]}
    request = Request("https://api.openai.com/v1/chat/completions",
                      data=json.dumps(payload).encode(), headers={
                          "Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
    with urlopen(request, timeout=30) as response:
        content = json.load(response)["choices"][0]["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        raise ValueError("provider returned an empty summary")
    return content.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, default=SAMPLE, nargs="?")
    parser.add_argument("--out", type=Path, default=Path("report"))
    parser.add_argument("--ai", choices=PROMPTS, help="Also generate an AI summary of the bundled sample")
    args = parser.parse_args(argv)
    if args.ai and args.log.resolve() != SAMPLE.resolve():
        parser.error("AI mode uses only the bundled synthetic sample")
    key = os.getenv("OPENAI_API_KEY")
    if args.ai and not key:
        parser.error("set OPENAI_API_KEY to use --ai; omit --ai for the offline report")
    try:
        with args.log.open(encoding="utf-8") as stream:
            report = analyze(stream)
        args.out.mkdir(parents=True, exist_ok=True)
        facts = report.facts()
        (args.out / "counts.json").write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8")
        save_chart(report, args.out / "errors.png")
        summary = local_summary(report)
        (args.out / "summary.txt").write_text(summary + "\n", encoding="utf-8")
        print(summary)
        print(f"Skipped malformed records: {report.skipped}")
        if args.ai:
            ai_path = args.out / f"ai-{args.ai}.txt"
            ai_path.unlink(missing_ok=True)
            result = ai_summary(facts, args.ai, key, os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
            ai_path.write_text(result + "\n", encoding="utf-8")
            print(result)
    except (OSError, URLError, ValueError, KeyError, IndexError, TypeError) as exc:
        parser.exit(1, f"Report failed: {exc}\n")


if __name__ == "__main__":
    main()
