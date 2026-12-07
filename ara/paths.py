"""Where ara reads and writes. ARA_WORKSPACE overrides the default <repo>/workspace."""
import os
import re

from ara.util import Problem

SLUG_RE = re.compile(r"[a-z0-9-]{3,60}")


def workspace():
    env = os.environ.get("ARA_WORKSPACE")
    if env:
        return os.path.abspath(env)
    return os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "workspace")


def root():
    """The folder that holds the workspace; search reports are shown relative to it."""
    return os.path.dirname(workspace())


def library_path():
    return os.path.join(workspace(), "library", "refs.json")


def search_log_path():
    return os.path.join(workspace(), "library", "search-log.jsonl")


def abstracts_dir():
    return os.path.join(workspace(), "library", "abstracts")


def raw_dir():
    return os.path.join(workspace(), "library", "raw")


def run_dir(slug):
    if not SLUG_RE.fullmatch(slug or ""):
        raise Problem("invalid run slug %r" % slug, "slugs are 3-60 characters of a-z, 0-9 and hyphen",
                      "use a slug like my-paper-2026")
    return os.path.join(workspace(), "runs", slug)
