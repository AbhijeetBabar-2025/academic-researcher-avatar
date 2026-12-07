"""GET JSON. With ARA_FIXTURES set to a JSON file, answers from it by key and never touches the network."""
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from ara.util import Problem

USER_AGENT = "academic-researcher-avatar/0.1"


def fixture_mode():
    """True when answers come from the ARA_FIXTURES file; data stored then is tagged "fixture" (R28)."""
    return bool(os.environ.get("ARA_FIXTURES"))


def get_json(url, fixture_key):
    """GET url as JSON; None on 404."""
    fx = os.environ.get("ARA_FIXTURES")
    if fx:
        with open(fx, encoding="utf-8") as f:
            canned = json.load(f)
        if fixture_key not in canned:
            raise Problem("no fixture for %s" % fixture_key, "tests must never reach the network",
                          "add the key %r to %s" % (fixture_key, fx))
        return canned[fixture_key]
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = "HTTP %s" % e.code
        except (OSError, ValueError, http.client.HTTPException) as e:
            # OSError covers URLError, socket.timeout (3.9), connection resets; ValueError covers a body that is not JSON
            err = str(e) or type(e).__name__
        if attempt == 1:
            time.sleep(2)
    raise Problem("request to %s failed (%s)" % (urllib.parse.urlsplit(url).netloc, err),
                  "the scholarly API could not be reached, so nothing was recorded",
                  "check the network and run the same command again; do not fill in results by hand")
