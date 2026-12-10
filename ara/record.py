"""process-record.md (decisions F2, F6/D9): what happened in a run, for a supervisor, rendered from the run's files
only (no clock, no model). Text taken from files has its control characters removed and `|` escaped in table cells;
no sha256 is shown. `ara export` writes it (render); unanswered lists the final-round comments no response and no
wording pass answered, and answered_in_wording those response-final.json answered in wording (B7)."""
import hashlib
import json
import os
import re
import stat

from ara import (cost, decided, decision, gates, integrity, ledger, method, paper, paths, provenance, review,
                 revise, run, wording)

_TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_STATES = {"not_started": "not started", "active": "in progress", "blocked": "blocked", "passing": "passed"}
_EVIDENCE = (("full-text", "full text"), ("abstract", "abstract only"), ("none", "title only"))
WORDING_PASS = ("After the final decision, one wording-only pass may follow; it is not recorded per comment, so a "
                "comment below may have been met in wording only.")
WORDING_RECORDED = "response-final.json records the wording-only pass: the comments below were not answered in it."
NO_WORDING = "No wording pass was recorded per comment."


def _text(value):
    """One line of file-sourced text: control characters removed, and '\\', '[', ']', '!' and '<' escaped, so no
    Markdown link or image renders and no HTML tag or comment can open (C4); a backslash is escaped too, so one in the
    text cannot cancel the escape that follows it."""
    return re.sub(r"([\\\[\]!<])", r"\\\1", review._one_line(str(value)))


def _cell(value):
    return _text(value).replace("|", "\\|")  # after _text, so every backslash before the '|' is already doubled


def _when(ts):
    return ts if isinstance(ts, str) and _TS.fullmatch(ts) else "an unknown time"


def _json(path):
    """The JSON object at path, or None when it is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _table(head, rows):
    return ["| %s |" % " | ".join(head), "|%s|" % "|".join("---" for _ in head)] + \
        ["| %s |" % " | ".join(r) for r in rows]


def _approval_stage(name):
    """The stage an approval is given in: research-plan and research in research, plan in plan, finalize in finalize."""
    return name.split("-")[0]


def _history(path):
    """(sha-256, JSON object or {}) of the bytes at path, read once, so the bytes checked against the approval
    ledger are the bytes listed; None when it cannot be read or is not a regular file (opened O_NONBLOCK, so a FIFO
    cannot hang the open)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        regular = stat.S_ISREG(os.fstat(fd).st_mode)
    except OSError:
        regular = False
    if not regular:
        os.close(fd)
        return None
    try:
        with open(fd, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        data = None
    return hashlib.sha256(raw).hexdigest(), data if isinstance(data, dict) else {}


def _approvals(slug):
    """([(name, data, replaced)] per approval name in run.APPROVALS order: the replaced ones from approvals/history/
    (oldest first) that the approval ledger confirms, then the current one; the number of replaced ones left out)."""
    d = os.path.join(paths.run_dir(slug), "approvals")
    try:
        history = os.listdir(os.path.join(d, "history"))
    except OSError:
        history = []
    out, omitted = [], 0
    for name in run.APPROVALS:
        # stage.sh names them <name>-<UTC time>.json, or <name>-<UTC time>-<pid>.json when that name was taken
        found = [(m.group(1), int(m.group(2) or 0), h) for h in history
                 for m in [re.fullmatch(re.escape(name) + r"-([0-9]{8}T[0-9]{6}Z)(?:-([0-9]+))?\.json", h)] if m]
        for _, _, h in sorted(found):
            read = _history(os.path.join(d, "history", h))
            if read is None or ledger.history_problem(slug, h, read[0]) is not None:
                omitted += 1  # it may have been planted in the workspace: the user's ledger does not record it
                continue
            out.append((name, read[1], True))
        data = _json(os.path.join(d, name + ".json"))
        if data is not None:
            out.append((name, data, False))
    return out, omitted


def _given(name, data):
    note = data.get("note")
    return "%s at %s%s" % (name, _when(data.get("ts")), " (%s)" % _cell(note) if isinstance(note, str) and note.strip()
                           else "")


def _stages(slug, approvals):
    feats = (_json(os.path.join(paths.run_dir(slug), "feature_list.json")) or {}).get("features")
    states = {str(x.get("id")): x.get("state") for x in feats if isinstance(x, dict)} if isinstance(feats, list) else {}
    rows = []
    for stage in run.STAGES:
        state = states.get("stage-" + stage)
        check = "FAIL" if gates.run_gate(stage, slug) else "PASS"
        names = [n for n in run.APPROVALS if _approval_stage(n) == stage]
        given = {n: data for n, data, replaced in approvals if not replaced}
        shown = "; ".join(_given(n, given[n]) if n in given else "%s not given" % n for n in names)
        result = _STATES.get(state, "unknown") if isinstance(state, str) else "unknown"
        rows.append([stage, "exported now" if stage == "finalize" else result, check,  # C5: only ara export renders
                     shown or "no approval at this stage"])
    return ["## Stages", ""] + _table(["Stage", "Result", "Check now", "Approval"], rows)


def _approval_rows(approvals, omitted):
    rows = []
    for name, data, replaced in approvals:
        note = data.get("note")
        rechecked = "yes, at %s" % _when(data.get("rechecked_at")) if data.get("rechecked") is True else "no"
        rows.append([name + (" (replaced)" if replaced else ""), _when(data.get("ts")),
                     _cell(note) if isinstance(note, str) and note.strip() else "none", rechecked])
    note = ["", "%d replaced approval(s) omitted: not confirmed by the approval ledger." % omitted] if omitted else []
    if not rows:
        return ["## Approvals", "", "No approval was recorded."] + note
    return ["## Approvals", ""] + _table(["Approval", "Given at", "Note", "Rechecked against Crossref"], rows) + note


def _integrity(slug):
    reports = [_json(os.path.join(paths.run_dir(slug), integrity.names(n)[0])) for n in (1, 2)]
    out = ["## Integrity checks", ""]
    for n, rep in enumerate(reports, 1):
        verdict = rep.get("verdict") if rep else None
        out.append("- Gate %d: %s" % (n, verdict if verdict in ("PASS", "FAIL") else "not recorded"))

    def result(rep, cid):
        c = next((c for c in (rep or {}).get("checks") or [] if isinstance(c, dict) and c.get("id") == cid), None)
        if not c or not isinstance(c.get("failed"), int):
            return "not run"
        return "passed" if c["failed"] == 0 else "failed (%d)" % c["failed"]
    rows = [[cid, name, result(reports[0], cid), result(reports[1], cid)] for cid, name in integrity.CHECKS]
    out += [""] + _table(["Check", "What it checks", "Gate 1", "Gate 2"], rows) + [""]
    regs = (reports[1] or {}).get("regressions")
    regs = [_cell(r) for r in regs] if isinstance(regs, list) else None
    out.append("Regressions since gate 1: %s" % (", ".join(regs) or "none" if regs is not None else "not recorded"))
    return out


def _rounds(slug):
    """[(n, decision.json)] of the decided rounds."""
    return [(n, data) for n in range(1, review.MAX_ROUNDS + 1) for data in [revise._decision(slug, n)] if data]


def _label(value):
    return decision.LABELS.get(value, _cell(value)) if isinstance(value, str) else "unknown"


def _review(rounds):
    out = ["## Peer review", ""]
    for n, data in rounds:
        reviews = [r for r in data["reviews"] if isinstance(r, dict)] if isinstance(data["reviews"], list) else []
        rows = [[_cell(r.get("role")), _cell(c), _cell(v)] for r in reviews
                for c, v in (r.get("scores") if isinstance(r.get("scores"), dict) else {}).items()]
        comments = [c for r in reviews for c in (r.get("comments") or []) if isinstance(c, dict)]
        out += ["Round %d: %s (the lowest decision the reviews allowed: %s)" % (n, _label(data["decision"]),
                                                                               _label(data["floor"])), ""]
        out += _table(["Reviewer", "Criterion", "Score (1-5)"], rows) + [""]
        out += ["Comments: %d major, %d minor." % tuple(sum(1 for c in comments if c.get("severity") == s)
                                                        for s in review.SEVERITIES), ""]
    return out + ([] if rounds else ["No review round was decided.", ""])


def _revisions(slug, rounds):
    d = paths.run_dir(slug)
    out = []
    for n, data in rounds:
        if data["decision"] not in revise.REVISED:
            continue
        resp, dlt = _json(os.path.join(d, "response-%d.json" % n)), _json(os.path.join(d, "delta-%d.json" % n))
        if resp is None:
            out.append("- Round %d: no response was recorded." % n)
            continue
        acts = [e.get("action") for e in resp.get("entries") or [] if isinstance(e, dict)]
        line = "- Round %d: %d changed, %d declined." % (n, acts.count("changed"), acts.count("declined"))
        if dlt is not None:
            kinds = [c.get("kind") for c in dlt.get("changes") or [] if isinstance(c, dict)]
            line += " Paragraphs: %d changed, %d added, %d removed." % tuple(kinds.count(k) for k in
                                                                            ("changed", "added", "removed"))
        out.append(line)
    return ["## Revisions", ""] + (out or ["No revision was recorded."])


def _final(slug):
    """(the final decided round's comments, its response-n entry ids, {id: response-final.json entry} or None when no
    wording pass records that round); no comments when no round is decided or the paper was rejected."""
    n = decided.last_decided(slug)
    data = revise._decision(slug, n)
    if data is None or data["decision"] == "reject":
        return [], set(), None
    resp = _json(os.path.join(paths.run_dir(slug), "response-%d.json" % n)) or {}
    answered = {e.get("id") for e in resp.get("entries") or [] if isinstance(e, dict)}
    st = wording.load(slug)
    ents = st.get("entries") if isinstance(st, dict) and st.get("round") == n else None
    words = {e["id"]: e for e in ents if isinstance(e, dict) and isinstance(e.get("id"), str)} \
        if isinstance(ents, list) else None
    return revise._comments(slug, n, data), answered, words


def _comment(c):
    return {k: c[k] for k in ("id", "role", "severity", "location", "text")}


def unanswered(slug):
    """[{id, role, severity, location, text, reason}] of the final decided round's comments that no recorded response
    and no wording pass answered, in review order (F2, B7): every round-2 comment after a round-2 accept or minor,
    less those response-final.json answered in wording; none after a response-2. reason is the not-answered text of
    response-final.json, or None. Empty when no round is decided or the paper was rejected."""
    comments, answered, words = _final(slug)
    out = []
    for c in comments:
        e = (words or {}).get(c["id"]) or {}
        if c["id"] in answered or e.get("action") == "wording":
            continue
        reason = e.get("text") if e.get("action") == "not-answered" else None
        out.append(dict(_comment(c), reason=reason if isinstance(reason, str) else None))
    return out


def answered_in_wording(slug):
    """[{id, role, severity, location, text, locations, note}] of the final round's comments that response-final.json
    answered in wording, in comment order (B7)."""
    comments, answered, words = _final(slug)
    out = []
    for c in comments:
        e = (words or {}).get(c["id"]) or {}
        if c["id"] not in answered and e.get("action") == "wording":
            locs = e.get("locations")
            out.append(dict(_comment(c), locations=[str(x) for x in locs] if isinstance(locs, list) else [],
                            note=e.get("text")))
    return out


def _head(c):
    return "- **%s** (%s) %s: %s" % (_text(c["id"]), _text(c["severity"]), _text(c["location"]), _text(c["text"]))


def _answered(slug):
    lines = []
    for c in answered_in_wording(slug):
        lines += [_head(c), "  - Changed in wording at %s: %s" % (_text(", ".join(c["locations"])), _text(c["note"]))]
    recorded = _final(slug)[2] is not None
    return ["## Comments answered in wording", ""] + (lines or ["None." if recorded else NO_WORDING])


def _unanswered(slug):
    lines = []
    for c in unanswered(slug):
        lines += [_head(c)] + (["  - Reason: %s" % _text(c["reason"])] if c["reason"] is not None else [])
    intro = WORDING_RECORDED if _final(slug)[2] is not None else WORDING_PASS
    return ["## Comments not answered (known limits)", "", intro, ""] + (lines or ["None."])


def _who(slug):
    latest, order = {}, []
    for ln in provenance.load(slug)[0]:
        key = paper.norm(ln["section"])
        if key not in latest:
            order.append(key)
        latest[key] = ln
    rows = [[_cell(latest[k]["section"]), "the author" if latest[k]["author"] == "user" else "AI",
             str(latest[k]["words"]), _when(latest[k]["ts"])]
            for k in order]
    if not rows:
        return ["## Who wrote what", "", "No section was recorded."]
    return ["## Who wrote what", ""] + _table(["Section", "Last written by", "Words", "Recorded at"], rows)


def _read(slug):
    f = method.facts(slug)
    ev, pr = f["evidence"], f["prisma"]
    included = sum(ev.values())
    excluded = pr["excluded_by_reason"]
    out = ["## What was read", "",
           "- " + ", ".join("%s: %d" % (label, ev.get(level, 0)) for level, label in _EVIDENCE) +
           ", of %d included." % included,
           "- PRISMA counts: identified: %d (search %d, author PDFs %d), duplicates removed: %d, screened: %d, "
           "excluded: %d%s, included: %d." % (
               pr["identified"]["search"] + pr["identified"]["corpus"], pr["identified"]["search"],
               pr["identified"]["corpus"], pr["duplicates_removed"], pr["screened"], sum(excluded.values()),
               " (%s)" % ", ".join("%s: %d" % (method.LABELS.get(c, c), k) for c, k in excluded.items())
               if excluded else "", pr["included"])]
    return out


def _cost(slug, cap):
    try:
        lines = cost.read_lines(slug)  # the reader the cap uses, so the table and the run total agree
    except OSError:
        lines = []
    rows = [[_when(ln.get("ts")), str(ln["turns"]) if type(ln.get("turns")) is int else "unknown",
             format(ln["tokens"]["total"], ",")] for ln in lines]
    if not rows:
        return ["## Model use", "", "No token measure was recorded."]
    total = cost.run_total(lines)
    return ["## Model use", ""] + _table(["Measured at", "Turns", "Tokens"], rows) + [
        "", "Run total: %s tokens (the latest measure of each session, added up), against a token cap of %s."
            % (format(total, ","), format(cap, ","))]


def disclosure_block(statement):
    """The disclosure shown verbatim (C4): one line in a fenced code block with the info string text, fenced by
    backticks one longer than its longest backtick run, at least 3. Nothing renders inside, so nothing is escaped."""
    text = review._one_line(str(statement))
    fence = "`" * max([3] + [len(m) + 1 for m in re.findall(r"`+", text)])
    return [fence + "text", text, fence]


def render(slug, exported_as):
    """process-record.md text for run slug; exported_as is the Export section's format line."""
    m = run.load(slug)
    titles = paper.read(slug).titles
    approvals, omitted = _approvals(slug)
    final = next((data for name, data, replaced in approvals if name == "finalize" and not replaced), None)
    rounds = _rounds(slug)
    statement = str((m.get("disclosure") or {}).get("statement") or "").strip()
    out = ["# Process record: %s" % _text(titles[0] if titles else slug), "",
           "Run %s · topic: %s · paper type: %s · %s" % (
               _text(slug), _text(m["topic"]), _text(m["paper_type"].replace("-", " ")),
               "approved for export at %s" % _when(final.get("ts")) if final else "not approved for export"), ""]
    for part in (_stages(slug, approvals), _approval_rows(approvals, omitted), _integrity(slug), _review(rounds),
                 _revisions(slug, rounds), _answered(slug), _unanswered(slug), _who(slug), _read(slug),
                 _cost(slug, m["token_cap"])):
        out += part + ([""] if part[-1] else [])
    out += ["## AI use disclosure", ""] + (disclosure_block(statement) if statement else [
        "No disclosure statement is recorded: AI drafting was off for this run."]) + [""]
    out += ["## Export", "", "Format: %s" % _text(exported_as)]
    return "\n".join(out) + "\n"
