"""Proposals (#32): a change Claude suggests, which the designer accepts, edits or rejects.

A proposal names its kind (formula, view, setting, workflow, operation or a
design change), the change itself, why, and the engine's check of it, made
when it is proposed: the card shows whether a worked example passes. Nothing
changes until the designer accepts, and a proposal whose check fails cannot be
accepted. Each one is kept as ``proposals/P-0001.json`` in the project folder,
open, accepted or rejected (with the reason).
"""

import json
import re
from typing import List, Optional

PROPOSAL_SCHEMA = "foldtheory.proposal/1"
PROPOSALS_DIR = "proposals"
KINDS = ("formula", "view", "setting", "workflow", "operation", "design", "job_workflow")
STATUSES = ("open", "accepted", "rejected")
ID_RE = re.compile(r"^P-(\d{4,6})$")
MAX_PROPOSALS = 1000
MAX_WHY = 1000


class ProposalError(ValueError):
    pass


def next_id(proposals: List[dict]) -> str:
    numbers = [int(ID_RE.match(p["id"]).group(1)) for p in proposals if ID_RE.match(p.get("id", ""))]
    return f"P-{(max(numbers) if numbers else 0) + 1:04d}"


def rel_path(pid: str) -> str:
    return f"{PROPOSALS_DIR}/{pid}.json"


def file_text(p: dict) -> str:
    return json.dumps(p, indent=2, ensure_ascii=False) + "\n"


def read(text: str, rel: str) -> Optional[dict]:
    """A proposal read back from its file, or None if it is not one."""
    try:
        p = json.loads(text)
    except ValueError:
        return None
    if not isinstance(p, dict) or p.get("schema") != PROPOSAL_SCHEMA or not ID_RE.match(str(p.get("id"))):
        return None
    if p.get("kind") not in KINDS or p.get("status") not in STATUSES or rel != rel_path(p["id"]):
        return None
    return p


def summary(p: dict) -> str:
    """One line for Claude and lists."""
    after = p.get("after") or {}
    name = after.get("key") or after.get("id") or after.get("name") or (p["change"] or {}).get("tool", "")
    state = p["status"] + (f" by {p['decided_by']}" if p.get("decided_by") else "")
    reason = f" ({p['reason']})" if p.get("reason") else ""
    check = "" if p["check"]["ok"] else " [check fails]"
    return f"{p['id']}: {p['kind']} {name}, {state}{reason}{check}. Why: {p['why']}"
