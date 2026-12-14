"""Private test consumer; not part of the installed ALTCHA package."""

import os
import sys
import time

from tg import TGController, abort, expose, request
from tgext.altcha import verify_solution


def identity():
    uwsgi = sys.modules.get("uwsgi")
    monkey = sys.modules.get("gevent.monkey")
    return {
        "pid": os.getpid(),
        "worker": uwsgi.worker_id() if uwsgi else None,
        "gevent_patched": bool(monkey and monkey.is_module_patched("time")
                               and monkey.is_module_patched("threading")),
    }


class RootController(TGController):
    @expose("json")
    def index(self):
        uwsgi = sys.modules.get("uwsgi")
        gevent = sys.modules.get("gevent")
        version = getattr(uwsgi, "version", None)
        if isinstance(version, bytes):
            version = version.decode("ascii", errors="replace")
        return {**identity(), "python": sys.version, "uwsgi": version,
                "gevent": getattr(gevent, "__version__", None)}

    @expose("json")
    def probe(self, delay="0", marker=None):
        # Deliberate overlapping requests, also allowing cheaper to spawn
        # workers under load. The fixture is not exposed to the network.
        delay = float(delay)
        if not 0 <= delay <= 2:
            abort(400)
        # Read through TG2's request-local proxy on both sides of a yield.
        # Comparing the bound controller argument alone would not detect
        # an incorrectly shared request-local stack.
        before = request.params.get("marker")
        start = time.monotonic()
        time.sleep(delay)
        return {**identity(), "start": start, "end": time.monotonic(),
                "marker_before": before, "marker_after": request.params.get("marker")}

    @expose("json")
    def submit(self, payload=None, delay="0", marker=None):
        if request.method != "POST":
            abort(405)
        delay = float(delay)
        if not 0 <= delay <= 2:
            abort(400)
        before = request.POST.get("marker")
        time.sleep(delay)
        after = request.POST.get("marker")
        result = verify_solution(payload, expected_context={"purpose": "uwsgi-qualification"})
        return {**identity(), "verified": result.verified, "reason": result.reason,
                "marker_before": before, "marker_after": after}
