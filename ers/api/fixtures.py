"""Dump every dashboard GET response for one project to JSON files (T6.2).

The web app reads these when started with `VITE_FIXTURES=1` (offline demo, UI work without the backend). File
names mirror the routes: `projects.json`, `<pid>/status.json`, `<pid>/items/<item_id>.json`, ...
"""

from __future__ import annotations

from pathlib import Path

import orjson

from ers.api.service import ProjectAPI


def _write(path: Path, body) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SERIALIZE_NUMPY, default=str))
    return path


def dump(api: ProjectAPI, project_id: str, out: str | Path, award_lambdas=(0.0, 0.5, 1.0)) -> list[Path]:
    out = Path(out)
    base = out / project_id
    written = [_write(out / "projects.json", api.projects())]
    for name, fn in (("status", api.status), ("risk", api.risk), ("timeline", api.timeline), ("items", api.items),
                     ("vendors", api.vendors), ("plan", api.plan), ("chases", api.chases),
                     ("review-tasks", api.review_tasks)):
        written.append(_write(base / f"{name}.json", fn(project_id)))
    written.append(_write(base / "risk-independent.json", api.risk(project_id, "independent")))
    written.append(_write(base / "review-tasks-all.json", api.review_tasks(project_id, "ALL")))
    written.append(_write(base / "audit.json", api.audit(project_id, 200)))
    for lam in award_lambdas:
        try:
            written.append(_write(base / f"award-{lam:g}.json", api.award(project_id, lam)))
        except KeyError:
            break
    items = api.items(project_id)["result"]
    for it in items:
        written.append(_write(base / "items" / f"{it['item_id']}.json", api.item(project_id, it["item_id"])))
    docs = {e["doc_id"] for it in items for e in api.item(project_id, it["item_id"])["result"]["promises"]}
    for t in api.review_tasks(project_id, "ALL")["result"]:
        if t.get("doc_id"):
            docs.add(t["doc_id"])
    for d in sorted(docs):
        written.append(_write(base / "documents" / f"{d}.json", api.document(d, project_id)))
    return written
