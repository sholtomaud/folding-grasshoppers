"""Job workflows (#33): the whole job, Lead to Paid, and the project's status.

A job workflow is a list of stages. A stage is reached when every one of its
steps is done:

- a **Claude step** is done when one of its tools has run in the project (or
  a person ticks it),
- a **manual step** is done when a person ticks it (who and when are kept),
- a **gate** is done while its check passes; it can't be ticked.

The first stage is where every job starts. The project's **status** is the
last stage reached in order. Job workflows are JSON files in
``~/Documents/Fold Theory/Job workflows/``; the built-in one is
``STANDARD_JOB``. A project keeps its workflow and ticks in ``job.json``.
"""

from __future__ import annotations

import copy
import json
import os
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .brand import documents_dir

JOBFLOW_SCHEMA = "foldtheory.jobflow/1"
JOB_SCHEMA = "foldtheory.job/1"
JOB_FILE = "job.json"
STEP_KINDS = ("claude", "manual", "gate")
# The checks a gate may name. Each is worked out by the engine from the project.
GATE_CHECKS: Dict[str, str] = {
    "brief_passes": "Every brief check passes",
    "quote_issued": "A quote has been issued",
    "concepts_frozen": "Every concept has a frozen version",
    "pitch_exported": "A pitch PDF has been made",
    "parts_nested": "The parts are nested on sheets",
    "invoice_made": "An invoice has been made",
}
MAX_STAGES = 30
MAX_STEPS = 20
MAX_TEXT = 200
MAX_FILE_BYTES = 256 * 1024
_SLUG = re.compile(r"[^a-z0-9]+")


class JobError(ValueError):
    pass


def _m(label: str) -> dict:
    return {"kind": "manual", "label": label}


def _c(label: str, *tools: str) -> dict:
    return {"kind": "claude", "label": label, "tools": list(tools)}


def _g(check: str) -> dict:
    return {"kind": "gate", "label": GATE_CHECKS[check], "check": check}


STANDARD_JOB_NAME = "Fold Theory job"
STANDARD_JOB: dict = {
    "schema": JOBFLOW_SCHEMA,
    "name": STANDARD_JOB_NAME,
    "description": "From the first enquiry to the last payment.",
    "stages": [
        {"name": "Lead", "steps": []},
        {"name": "Brief", "steps": [_c("Write the brief", "set_brief")]},
        {"name": "Concepts", "steps": [_c("Freeze the concepts", "freeze_concept")]},
        {"name": "Pitched", "steps": [_c("Make the pitch", "export_pitch"), _m("Pitch sent to the client")]},
        {"name": "Approved", "steps": [_m("Client approved")]},
        {"name": "Production files", "steps": [_g("brief_passes"), _g("quote_issued"),
                                               _c("Write the cut files", "export_cut_files")]},
        {"name": "Cut", "steps": [_m("Board ordered"), _m("Parts cut")]},
        {"name": "Assembled", "steps": [_m("Assembled and checked")]},
        {"name": "Delivered", "steps": [_m("Delivered and installed")]},
        {"name": "Invoiced", "steps": [_c("Make the invoice", "make_invoice")]},
        {"name": "Paid", "steps": [_m("Paid")]},
    ],
}


def jobflows_dir(home: str) -> str:
    return os.path.join(documents_dir(home), "Job workflows")


def _text(raw, what: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise JobError(f"{what} must be text")
    return raw.strip()[:MAX_TEXT]


def step_id(label: str) -> str:
    return _SLUG.sub("_", label.lower()).strip("_")[:60] or "step"


def validate(raw, tools: Optional[Iterable[str]]) -> dict:
    """A clean job workflow. ``tools``: the tools a Claude step may name (None: don't check)."""
    if not isinstance(raw, dict):
        raise JobError("A job workflow is {name, description, stages: [{name, steps}]}")
    if raw.get("schema", JOBFLOW_SCHEMA) != JOBFLOW_SCHEMA:
        raise JobError(f"schema must be {JOBFLOW_SCHEMA!r}")
    known_tools = set(tools) if tools is not None else None
    stages = raw.get("stages")
    if not isinstance(stages, list) or not stages or len(stages) > MAX_STAGES:
        raise JobError(f"A job workflow needs 1 to {MAX_STAGES} stages")
    out_stages, names, ids = [], set(), set()
    for i, st in enumerate(stages):
        if not isinstance(st, dict) or set(st) - {"name", "steps"}:
            raise JobError(f"Stage {i + 1} is {{name, steps}}")
        name = _text(st.get("name"), f"Stage {i + 1}'s name")
        if name.lower() in names:
            raise JobError(f"Two stages are called {name!r}")
        names.add(name.lower())
        steps = st.get("steps") or []
        if not isinstance(steps, list) or len(steps) > MAX_STEPS:
            raise JobError(f"{name}: steps must be a list of at most {MAX_STEPS}")
        clean_steps = []
        for j, s in enumerate(steps):
            where = f"{name}, step {j + 1}"
            if not isinstance(s, dict):
                raise JobError(f"{where}: a step is {{kind, label, tools or check}}")
            kind = s.get("kind")
            if kind not in STEP_KINDS:
                raise JobError(f"{where}: kind must be one of {', '.join(STEP_KINDS)}")
            allowed = {"kind", "label", "id"} | ({"tools"} if kind == "claude" else {"check"} if kind == "gate"
                                                 else set())
            extra = set(s) - allowed
            if extra:
                raise JobError(f"{where}: a {kind} step has no {sorted(extra)[0]!r}")
            label = _text(s.get("label") or (GATE_CHECKS.get(s.get("check"), "") if kind == "gate" else ""),
                          f"{where}'s label")
            sid = step_id(s.get("id") if isinstance(s.get("id"), str) and s.get("id").strip() else label)
            if sid in ids:
                raise JobError(f"{where}: two steps are called {label!r}")
            ids.add(sid)
            clean = {"id": sid, "kind": kind, "label": label}
            if kind == "claude":
                t = s.get("tools")
                if not isinstance(t, list) or not t or not all(isinstance(x, str) for x in t):
                    raise JobError(f"{where}: a Claude step lists the tools that do it")
                if known_tools is not None:
                    bad = [x for x in t if x not in known_tools]
                    if bad:
                        raise JobError(f"{where}: {bad[0]!r} is not a tool")
                clean["tools"] = list(t)
            elif kind == "gate":
                if s.get("check") not in GATE_CHECKS:
                    raise JobError(f"{where}: check must be one of {', '.join(GATE_CHECKS)}")
                clean["check"] = s["check"]
            clean_steps.append(clean)
        out_stages.append({"name": name, "steps": clean_steps})
    return {"schema": JOBFLOW_SCHEMA, "name": _text(raw.get("name"), "The workflow's name"),
            "description": str(raw.get("description") or "")[:500], "stages": out_stages}


def new_state(workflow: dict) -> dict:
    return {"schema": JOB_SCHEMA, "workflow": copy.deepcopy(workflow), "ticks": {}, "ran": {}}


def read_state(text: str) -> Optional[dict]:
    try:
        raw = json.loads(text)
        wf = validate(raw.get("workflow"), tools=None)
    except (ValueError, AttributeError):
        return None
    ticks = raw.get("ticks") if isinstance(raw.get("ticks"), dict) else {}
    ran = raw.get("ran") if isinstance(raw.get("ran"), dict) else {}
    return {"schema": JOB_SCHEMA, "workflow": wf,
            "ticks": {k: v for k, v in ticks.items() if isinstance(v, dict)},
            "ran": {k: v for k, v in ran.items() if isinstance(v, str)}}


def state_text(state: dict) -> str:
    return json.dumps(state, indent=2, ensure_ascii=False) + "\n"


def find_step(workflow: dict, step: str) -> Tuple[dict, dict]:
    """(stage, step) by id or label, any case. Raises JobError listing the steps."""
    want = step.strip().lower() if isinstance(step, str) else ""
    for st in workflow["stages"]:
        for s in st["steps"]:
            if want in (s["id"], s["label"].lower()) or step_id(want) == s["id"]:
                return st, s
    labels = ", ".join(s["label"] for st in workflow["stages"] for s in st["steps"] if s["kind"] != "gate")
    raise JobError(f"There is no step {step!r}. Steps: {labels}")


def evaluate(state: dict, gate: Callable[[str], Tuple[bool, str]]) -> dict:
    """Every stage and step with done/by/at, the status (last stage reached) and the next stage."""
    stages, status, blocked = [], None, False
    for i, st in enumerate(state["workflow"]["stages"]):
        steps = []
        for s in st["steps"]:
            row: Dict[str, Any] = {**s, "done": False, "by": None, "at": None, "message": ""}
            tick = state["ticks"].get(s["id"])
            if s["kind"] == "gate":
                ok, message = gate(s["check"])
                row.update(done=ok, message=message, by="engine" if ok else None)
            elif tick:
                row.update(done=True, by=tick.get("by"), at=tick.get("at"), message=tick.get("note") or "")
            elif s["kind"] == "claude":
                ran = [(state["ran"][t], t) for t in s["tools"] if t in state["ran"]]
                if ran:
                    at, tool = max(ran)
                    row.update(done=True, by="Claude", at=at, message=f"{tool} ran")
            steps.append(row)
        done = i == 0 or all(x["done"] for x in steps)
        reached = done and not blocked
        if reached:
            status = st["name"]
        else:
            blocked = True
        stages.append({"name": st["name"], "done": done, "reached": reached, "steps": steps})
    names = [s["name"] for s in stages]
    k = names.index(status)
    for s in stages:
        s["current"] = s["name"] == status
    return {"workflow": state["workflow"]["name"], "status": status,
            "next": names[k + 1] if k + 1 < len(names) else None, "stages": stages}


def step_rows(ev: dict) -> List[dict]:
    """One row per step for the Workflow tab: done, next (the stage after the status), blocked or later."""
    nxt = ev["next"]
    rows = []
    for st in ev["stages"]:
        for s in st["steps"]:
            if s["done"]:
                state = "done"
            elif st["name"] == nxt:
                state = "blocked" if s["kind"] == "gate" else "next"
            elif st["reached"]:
                state = "next"
            else:
                state = "later"
            rows.append({"stage": st["name"], "id": s["id"], "title": s["label"], "kind": s["kind"],
                         "done": s["done"], "by": s["by"], "at": s["at"], "message": s["message"], "state": state,
                         "tickable": s["kind"] != "gate"})
    return rows


def status_text(ev: dict) -> str:
    lines = [f"Status: {ev['status']}" + (f" (next: {ev['next']})" if ev["next"] else " (the job is done)")
             + f". Workflow: {ev['workflow']}."]
    for st in ev["stages"]:
        mark = "reached" if st["reached"] else ("ready" if st["done"] else "to do")
        lines.append(f"- {st['name']} [{mark}]")
        for s in st["steps"]:
            who = f", {s['by']}" + (f" {s['at']}" if s["at"] else "") if s["done"] and s["by"] else ""
            note = f" ({s['message']})" if s["message"] and not (s["kind"] == "claude" and s["done"]) else ""
            lines.append(f"  - [{'x' if s['done'] else ' '}] {s['label']} ({s['kind']}{who}){note}")
    return "\n".join(lines)


class JobStore:
    """Saved job workflows (one JSON file each) plus the built-in one."""

    def __init__(self, home: str, tools: Callable[[], Iterable[str]]):
        self.home = home
        self._tools = tools

    @property
    def folder(self) -> str:
        return jobflows_dir(self.home)

    def path(self, name: str) -> str:
        from .project import safe_project_name

        return os.path.join(self.folder, safe_project_name(name) + ".json")

    def all(self) -> List[dict]:
        found: Dict[str, dict] = {}
        try:
            names = sorted(f for f in os.listdir(self.folder) if f.endswith(".json") and not f.startswith("."))
        except OSError:
            names = []
        for f in names[:200]:
            p = os.path.join(self.folder, f)
            try:
                if os.path.getsize(p) > MAX_FILE_BYTES:
                    continue
                with open(p, encoding="utf-8") as fh:
                    wf = validate(json.load(fh), tools=None)
            except (OSError, ValueError):
                continue
            found.setdefault(wf["name"].lower(), wf)
        std = found.pop(STANDARD_JOB_NAME.lower(), None)
        return [std or validate(STANDARD_JOB, tools=None)] + sorted(found.values(), key=lambda w: w["name"].lower())

    def get(self, name) -> Optional[dict]:
        if not isinstance(name, str):
            return None
        return next((w for w in self.all() if w["name"].lower() == name.strip().lower()), None)

    def check(self, raw) -> dict:
        return validate(raw, tools=self._tools())

    def save(self, raw, set_by: str = "") -> dict:
        from . import history
        from .project import _write_atomic

        wf = self.check(raw)
        path = self.path(wf["name"])
        _write_atomic(path, json.dumps(wf, indent=2, ensure_ascii=False) + "\n")
        history.record_file(path, set_by)
        return wf
