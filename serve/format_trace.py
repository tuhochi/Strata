"""Request-local structured-output facts; never log request or compiler contents."""
import json
import uuid


def requested_format(path, request):
    value = request.get("response_format")
    if path == "/v1/responses":
        text = request.get("text")
        value = text.get("format") if isinstance(text, dict) else None
    elif path != "/v1/chat/completions":
        value = None
    kind = value.get("type") if isinstance(value, dict) else None
    return kind if kind in ("json_object", "json_schema", "lark") else None


class FormatTrace:
    def __init__(self, path, request, lock):
        self.lock = lock
        self.record = None
        self.finished = False
        kind = requested_format(path, request)
        self.facts = {"id": uuid.uuid4().hex[:12], "response_format": kind,
                      "constrained": None if kind else False,
                      "constraint_status": "pending" if kind else "not_requested",
                      "constraint_reason": None, "constraint_used": False,
                      "constraint_fallback": False, "tool_mask_used": False,
                      "validation_mode": "pending" if kind else "none", "generation_ids": []}

    def attach(self, record):
        self.record = record
        self.update()

    def update(self, **facts):
        with self.lock:
            self.facts.update(facts)
            if self.record is not None:
                self.record.update(self.facts)

    def state(self, status, reason=None):
        self.update(constrained=status == "active", constraint_status=status,
                    constraint_reason=reason)

    def fallback(self, reason):
        self.update(constraint_fallback=True)
        self.state("fallback", reason)
        if self.facts["response_format"]:
            self.log("warning")

    def log(self, level):
        print("[strata] structured_output " + json.dumps({"level": level, **self.facts},
                                                       sort_keys=True), flush=True)

    def finish(self):
        if self.finished:
            return
        self.finished = True
        if self.facts["constraint_status"] == "pending":
            self.state("not_evaluated", "generation_not_reached")
        if self.facts["response_format"]:
            self.log("info")


class TracedConstraint:
    """Observe the existing protocol without changing masks or generation decisions."""
    def __init__(self, constraint, trace):
        self.constraint = constraint
        self.trace = trace
        self.json = constraint.inner if hasattr(constraint, "inner") else constraint
        self.tool = hasattr(constraint, "inner")
        self.json_row = False
        self.tool_row = False

    def __getattr__(self, name):
        return getattr(self.constraint, name)

    @property
    def __class__(self):
        return self.constraint.__class__

    def _state(self):
        if self.json is None:
            return
        failed = self.json.failed
        if failed == "tool call":
            self.trace.state("tool_call", "tool_turn_not_json_answer")
        elif failed or self.json.m.is_error():
            if not self.trace.facts["constraint_fallback"]:
                self.trace.fallback("mask_runtime_failed")
        elif not self.json.armed:
            self.trace.state("waiting", "thinking")
        else:
            self.trace.state("active") if self.json_row else self.trace.state("prepared", "awaiting_mask_exchange")

    def reply(self, drafts=None):
        try:
            result = self.constraint.reply(drafts=drafts)
        except Exception:
            self.trace.fallback("mask_runtime_failed")
            raise
        masked = result.startswith(("MK ", "MKN "))
        self.json_row = bool(masked and self.json is not None and self.json.active())
        self.tool_row = masked and self.tool
        self._state()
        if self.json_row:
            self.trace.state("active")
        return result

    def feed(self, token):
        if self.json_row:
            self.trace.update(constraint_used=True)
        if self.tool_row:
            self.trace.update(tool_mask_used=True)
        self.constraint.feed(token)
        self._state()

    def observe(self, tokens):
        # Prompt-side continuation is not emitted model output.
        self.constraint.observe(tokens)
        self._state()

    def mock_replay(self, *args, **kwargs):
        # MockEngine has no native MQ exchange; do not claim native mask use.
        yield from self.constraint.mock_replay(*args, **kwargs)
        self._state()
