"""A paper's run folder: run.json (intake), feature_list.json (stage state) and human approvals."""
import datetime
import json
import os

from ara import paths
from ara.util import Problem

STAGES = ["intake", "research", "plan", "draft", "integrity", "review", "revise", "finalize"]
# approval name -> the stage it unlocks (finalize unlocks nothing; it releases the package)
APPROVALS = {"research-plan": "research", "research": "plan", "plan": "draft", "finalize": None}

DEFAULT_STATEMENT = ("Parts of the text were drafted with AI assistance (Claude) under the author's direction "
                     "and checked against the cited sources.")
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates",
                           "run.schema.json")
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
                      "verification": "python3 -m ara gate %s %s" % (s, slug),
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
        lines.append("  %-12s %s" % (x["id"][len("stage-"):], x["state"]))
    for name in APPROVALS:
        lines.append("  approval %-14s %s" % (name, "given" if approved(slug, name) else "waiting"))
    return lines
