"""Public challenge endpoint; verification is deliberately server-side."""

import json

from tg import TGController, abort, expose, request, response

from .. import create_challenge
from ..configuration import ConfigurationError, MAX_CONTEXT_BYTES
from ..pow import _reject_constant, _unique_object, _validated_context


_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


def _requested_context():
    """Accept optional, bounded, unsigned client-requested metadata.

    The application still supplies the trusted expected context during
    verification. Merely requesting signed metadata is not authorization.
    """
    values = request.GET.getall("context")
    if not values:
        return None
    if len(values) != 1 or len(values[0]) > MAX_CONTEXT_BYTES:
        raise ValueError("Invalid ALTCHA context")
    context = json.loads(
        values[0], object_pairs_hook=_unique_object, parse_constant=_reject_constant
    )
    if type(context) is not dict:
        raise ValueError("Invalid ALTCHA context")
    return _validated_context(context)


class RootController(TGController):
    @expose("json")
    def challenge(self, **kwargs):
        """Issue one new, non-cacheable challenge on demand."""
        response.headers.update(_CACHE_HEADERS)
        if request.method != "GET":
            abort(405, detail="GET required", headers={**_CACHE_HEADERS, "Allow": "GET"},
                  passthrough="json")
        try:
            context = _requested_context()
        except (ValueError, RecursionError):
            abort(400, detail="Invalid ALTCHA context", headers=_CACHE_HEADERS,
                  passthrough="json")

        try:
            return create_challenge(context=context)
        except ConfigurationError:
            abort(503, detail="ALTCHA service unavailable", headers=_CACHE_HEADERS,
                  passthrough="json")
