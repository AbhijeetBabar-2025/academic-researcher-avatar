"""A paper's run folder: run.json (intake), feature_list.json (stage state) and human approvals."""
import datetime
import hashlib
import json
import os
import re

from ara import paths
from ara.util import Problem

STAGES = ["intake", "research", "plan", "draft", "integrity", "review", "revise", "finalize"]
# approval name -> the stage it unlocks (finalize unlocks nothing; it releases the package)
APPROVALS = {"research-plan": "research", "research": "plan", "plan": "draft", "finalize": None}
# R28: files in the run folder whose sha-256 an approval records; the gates refuse when one changed afterwards.
_RESEARCH_INPUTS = ["run.json", "rq-brief.md", "screening.csv", "prisma.json", "matrix.csv", "quotes.csv", "brief.md"]
APPROVAL_INPUTS = {"research-plan": ["run.json", "rq-brief.md"], "research": _RESEARCH_INPUTS,
                   "plan": _RESEARCH_INPUTS + ["outline.md"],
                   # D1: the exported text and the review and revise record (cost.jsonl, inbox/ and notes left out)
                   "finalize": _RESEARCH_INPUTS + ["outline.md", "paper.md", "provenance.jsonl", "integrity-1.json",
                                                   "integrity-2.json", "review-1/decision.json",
                                                   "review-2/decision.json", "response-1.json", "response-2.json",
                                                   "delta-1.json", "delta-2.json", "response-final.json",
                                                   "title-page.json"]}
# D2: inputs that exist only on some paths; stage.sh records "" for a missing file, which stays current only for these
OPTIONAL_INPUTS = frozenset({"review-2/decision.json", "response-1.json", "response-2.json", "delta-1.json",
                             "delta-2.json", "response-final.json", "title-page.json"})

DEFAULT_STATEMENT = ("Parts of the text were drafted with AI assistance (Claude) under the author's direction "
                     "and checked against the cited sources.")
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "templates",
                           "run.schema.json")
TEMPLATES = ["rq-brief", "brief", "outline"]
GENERATED = ["paper"]  # built from the run's own files, not copied from templates/
PAPER_TYPES = ["empirical-review", "literature-review", "argumentative", "report"]  # = run.schema.json paper_type enum
_TYPES = {"string": str, "integer": int, "boolean": bool, "object": dict}


def _check(value, schema, where, errors):
    import re
    t = schema.get("type")
    if t:
        ok = isinstance(value, _TYPES[t]) and not (t == "integer" and isinstance(value, bool))
        if not ok:
            errors.append("%s must be a %s" % (where, t))
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s must be one of %s" % (where, ", ".join(str(x) for x in schema["enum"])))
    if "pattern" in schema and not re.search(schema["pattern"], value):
        errors.append("%s must match %s" % (where, schema["pattern"]))
    if "minLength" in schema and len(value) < schema["minLength"]:
        errors.append("%s must not be empty" % where)
    if "minimum" in schema and value < schema["minimum"]:
        errors.append("%s must be at least %s" % (where, schema["minimum"]))
    if "maximum" in schema and value > schema["maximum"]:
        errors.append("%s must be at most %s" % (where, schema["maximum"]))
    if t == "object":
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s.%s is missing" % (where, key) if where != "run.json" else "%s is missing" % key)
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                _check(value[key], sub, key if where == "run.json" else "%s.%s" % (where, key), errors)


def validate(manifest):
    """Raise Problem when the manifest breaks templates/run.schema.json or the disclosure rule."""
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        schema = json.load(f)
    errors = []
    _check(manifest, schema, "run.json", errors)
    if manifest.get("drafting") is True and "disclosure" not in manifest:
        errors.append("disclosure is missing (required when drafting is on)")
    if isinstance(manifest.get("disclosure"), dict) and manifest.get("drafting") is True \
            and manifest["disclosure"].get("ai_drafting") is not True:
        errors.append("disclosure.ai_drafting must be true when drafting is on")
    if isinstance(manifest.get("disclosure"), dict) and manifest.get("drafting") is True \
            and not str(manifest["disclosure"].get("statement") or "").strip():
        errors.append("disclosure.statement must not be blank when drafting is on")
    if not errors and manifest["year_from"] > manifest["year_to"]:
        errors.append("year_from must not be after year_to")
    if errors:
        raise Problem("run manifest is invalid: " + "; ".join(errors),
                      "run.json must follow templates/run.schema.json (docs/DATABASE.md)",
                      "fix the listed fields, or create a new run with: python3 -m ara run new <slug> --topic <topic>")


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def verification(slug, stage):
    """The stage's gate command with the workspace pinned (C3): verify-feature.sh runs it, so an ARA_WORKSPACE set
    around that call cannot point the gate at another folder. Finalize pins the --exported form (decision D3): the
    stage is done only when export.json matches the outputs."""
    cmd = "ARA_WORKSPACE='%s' python3 -m ara gate %s %s" % (paths.workspace().replace("'", "'\\''"), stage, slug)
    return cmd + " --exported" if stage == "finalize" else cmd


def template(slug, name):
    """Write templates/<name>.md into the run as <name>.md; never overwrites (N-I3). Returns the new path."""
    if name not in TEMPLATES + GENERATED:
        raise Problem("unknown template %r" % name, "templates are: %s" % ", ".join(TEMPLATES + GENERATED),
                      "use one of those names")
    d = paths.run_dir(slug)
    if not os.path.isdir(d):
        raise Problem("no run %s" % slug, "%s does not exist" % d,
                      "create it with: python3 -m ara run new %s --topic <topic>" % slug)
    target = os.path.join(d, name + ".md")
    if os.path.exists(target):
        raise Problem("%s.md already exists in run %s" % (name, slug), "a template never overwrites your work",
                      "edit the existing file: %s" % target)
    if name == "paper":
        text = _paper_skeleton(slug)
    else:
        with open(os.path.join(os.path.dirname(SCHEMA_PATH), name + ".md"), encoding="utf-8") as f:
            text = f.read()
    with open(target, "x", encoding="utf-8") as f:
        f.write(text)
    return target


def _paper_skeleton(slug):
    from ara import outline, paper  # lazy: paper imports modules that import run
    parsed = outline.read(slug)  # Problem when outline.md is missing or not UTF-8
    m = load(slug)
    statement = (m.get("disclosure") or {}).get("statement", "") if m["drafting"] else ""
    return paper.skeleton(parsed, statement, slug)


def repin(slug):
    """Rewrite every stage's verification in the run's feature_list.json to the pinned gate command for the
    current workspace (states are kept). Returns the number of stages that changed."""
    load(slug)
    path = os.path.join(paths.run_dir(slug), "feature_list.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        feats = data["features"]
    except (OSError, ValueError, KeyError, TypeError):
        raise Problem("feature_list.json of %s is missing or unreadable" % slug, "repin rewrites its stage commands",
                      "recreate the run with: python3 -m ara run new <slug> --topic <topic>")
    changed = 0
    for x in feats:
        stage = str(x.get("id", ""))[len("stage-"):]
        if str(x.get("id", "")).startswith("stage-") and stage in STAGES and x.get("verification") != verification(slug, stage):
            x["verification"] = verification(slug, stage)
            changed += 1
    _write_json(path, data)
    return changed


def file_sha(path):
    """sha-256 of a file, or None when it does not exist."""
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def stale_inputs(slug, name, data):
    """Inputs of approval `name` whose sha-256 differs from what `data` (the approval) recorded; None when the
    approval records no input hashes at all. A recorded "" (stage.sh's mark for a missing file) or an absent key is
    current only for an OPTIONAL_INPUTS name whose file is still missing (D2, B5: an approval made before an optional
    input was added stays current while that file is missing); otherwise an absent key is stale."""
    inputs = data.get("inputs") if isinstance(data, dict) else None
    if not isinstance(inputs, dict):
        return None
    d = paths.run_dir(slug)

    def current(n):
        now = file_sha(os.path.join(d, n))
        if inputs.get(n) in ("", None) and now is None:
            return n in OPTIONAL_INPUTS
        return inputs.get(n) is not None and inputs.get(n) == now
    return [n for n in APPROVAL_INPUTS[name] if not current(n)]


def new(slug, intake):
    """Create the run folder for slug from intake (topic, angle, instructions, paper_type, words, ...)."""
    d = paths.run_dir(slug)
    today = datetime.date.today()
    drafting = intake.get("drafting", True)
    manifest = {
        "schema": 1,
        "slug": slug,
        "created": today.isoformat(),
        "topic": (intake.get("topic") or "").strip(),
        "angle": intake.get("angle") or "",
        "instructions": intake.get("instructions") or "",
        "paper_type": intake.get("paper_type") or "literature-review",
        "target_words": intake.get("words", 3000),
        "year_from": intake.get("year_from", 2015),
        "year_to": intake.get("year_to", today.year),
        "citation_style": "apa7",
        "drafting": drafting,
        "disclosure": {"ai_drafting": bool(drafting), "statement": DEFAULT_STATEMENT if drafting else ""},
        "loops": {"draft_retries": 0, "revisions": 0, "frozen": False},
        "token_cap": intake.get("token_cap", 2000000),
    }
    for key in ("audience", "venue"):
        if intake.get(key):
            manifest[key] = intake[key]
    validate(manifest)
    if os.path.exists(d):
        raise Problem("run %s already exists" % slug, "a run folder is never overwritten",
                      "pick another slug, or work in %s" % d)
    os.makedirs(d)
    for sub in ("approvals", "sources", "raw"):
        os.makedirs(os.path.join(d, sub))
    _write_json(os.path.join(d, "run.json"), manifest)
    _write_json(os.path.join(d, "feature_list.json"), {
        "avatar": "academic",
        "run": slug,
        "rules": {"single_active_feature": True, "passing_requires_evidence": True,
                  "states": ["not_started", "active", "blocked", "passing"]},
        "features": [{"id": "stage-" + s,
                      "behavior": "The %s stage of %s passes its gate." % (s, slug),
                      "verification": verification(slug, s),
                      "state": "not_started"} for s in STAGES],
    })
    return d


def load(slug):
    p = os.path.join(paths.run_dir(slug), "run.json")
    if not os.path.isfile(p):
        raise Problem("no run %s" % slug, "%s does not exist" % p,
                      "create it with: python3 -m ara run new %s --topic <topic>" % slug)
    try:
        with open(p, encoding="utf-8") as f:
            manifest = json.load(f)
    except ValueError as e:
        raise Problem("run.json of %s is not valid JSON" % slug, str(e), "restore it from a backup or recreate the run")
    if not isinstance(manifest, dict):
        raise Problem("run.json of %s is not an object" % slug, "it must follow templates/run.schema.json",
                      "restore it from a backup or recreate the run")
    validate(manifest)
    return manifest


def approved(slug, name):
    if name not in APPROVALS:
        raise Problem("unknown approval %r" % name, "approvals are: %s" % ", ".join(sorted(APPROVALS)),
                      "use one of those names")
    return os.path.isfile(os.path.join(paths.run_dir(slug), "approvals", name + ".json"))


_APPROVAL_TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")  # as stage.sh writes it; anything else is not shown


def status(slug):
    """Lines describing stage state and approvals for ara run status."""
    m = load(slug)
    d = paths.run_dir(slug)
    with open(os.path.join(d, "feature_list.json"), encoding="utf-8") as f:
        feats = json.load(f)["features"]
    lines = ["run %s: %s (%s, %d words, %d-%d, drafting %s)" % (
        slug, m["topic"], m["paper_type"], m["target_words"], m["year_from"], m["year_to"],
        "on" if m["drafting"] else "off")]
    for x in feats:
        stage = x["id"][len("stage-"):]
        lines.append("  %-12s %s" % (stage, x["state"]))
        if x.get("verification") != verification(slug, stage):
            lines.append("  WARNING %s verification is %r, not the pinned gate command %r: a stage marked passing "
                         "with it proves nothing; fix: python3 -m ara run repin %s"
                         % (x["id"], x.get("verification"), verification(slug, stage), slug))
    from ara import ledger  # ledger imports this module
    for name in APPROVALS:
        if not approved(slug, name):
            lines.append("  approval %-14s waiting" % name)
            continue
        sha = None
        try:
            with open(os.path.join(d, "approvals", name + ".json"), "rb") as f:
                raw = f.read()  # one read: shown, and hashed for the ledger, from the same bytes
            sha = hashlib.sha256(raw).hexdigest()
            data = json.loads(raw.decode("utf-8"))
            stale = stale_inputs(slug, name, data)
        except (OSError, ValueError, RecursionError):
            data, stale = None, None
        ts = data.get("ts") if isinstance(data, dict) else None
        when = ts if isinstance(ts, str) and _APPROVAL_TS.fullmatch(ts) else "an unknown time"
        p = ledger.problem(slug, name, sha) if stale == [] else None
        if p:
            lines.append("  approval %-14s given at %s, %s; fix: %s" % (name, when, p.what, p.fix))
        elif stale == []:
            lines.append("  approval %-14s given at %s" % (name, when))
        else:
            lines.append("  approval %-14s given at %s, stale (%s): ask the user to run: bash scripts/stage.sh "
                         "reapprove %s %s" % (name, when, ", ".join(stale) + " changed" if stale else "no input hashes",
                                              slug, name))
    return lines
