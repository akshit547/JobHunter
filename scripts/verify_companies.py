"""Verify companies.yaml against the live public ATS APIs.

For each entry: fetch the board, count total jobs and India-located jobs.
- reachable and >=1 India job  -> verified: true
- reachable, 0 India jobs      -> verified: false (kept, note added)
- 404 / unreachable            -> disabled: true (skipped by the app)
Writes companies.yaml back (comments at the top are preserved) and prints a table.
Run:  .venv/bin/python scripts/verify_companies.py
"""
import sys
import time
from datetime import date
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.filters import INDIA_RE  # noqa: E402
from app.sources.ats import Ashby, Greenhouse, Lever, SmartRecruiters  # noqa: E402

ADAPTERS = {"greenhouse": Greenhouse(), "lever": Lever(), "ashby": Ashby(), "smartrecruiters": SmartRecruiters()}


def check(c):
    a = ADAPTERS[c["ats"]]
    url = a.board_url(c["token"]).replace("?content=true", "")
    try:
        r = httpx.get(url, timeout=25, headers={"User-Agent": "JobPilot/1.0 (company verifier)"}, follow_redirects=True)
    except Exception as e:
        return "unreachable", 0, 0, str(e)[:60]
    if r.status_code != 200:
        return "missing", 0, 0, f"HTTP {r.status_code}"
    items = a.items(r.json())
    india = 0
    for it in items:
        j = a.normalize(it, c)
        if j and INDIA_RE.search(j["location"] or "") and "indiana" not in (j["location"] or "").lower():
            india += 1
    return "ok", len(items), india, ""


def main():
    path = ROOT / "companies.yaml"
    text = path.read_text()
    header = "".join(l for l in text.splitlines(True) if l.startswith("#"))
    data = yaml.safe_load(text)
    out = []
    for c in data["companies"]:
        status, total, india, err = check(c)
        c = {k: v for k, v in c.items() if k not in ("verified", "disabled", "note", "checked")}
        if status == "ok":
            c["verified"] = india > 0
            c["note"] = f"{total} jobs, {india} in India"
        else:
            c["disabled"] = True
            c["note"] = err or status
        c["checked"] = date.today().isoformat()
        out.append(c)
        print(f"{c['ats']:16} {c['token']:32} {status:11} total={total:4} india={india:4} {err}")
        time.sleep(0.4)
    verified = sum(1 for c in out if c.get("verified"))
    print(f"\nverified with India jobs: {verified} / {len(out)}")
    lines = [header.rstrip("\n"), "companies:"]
    for c in out:
        lines.append("  - " + yaml.safe_dump(c, default_flow_style=True, sort_keys=False, width=1000).strip())
    path.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
