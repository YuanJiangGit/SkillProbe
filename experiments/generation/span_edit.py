"""Literal edits for the optional SkillProbe span-v2 protocol."""

OPS = ("KEEP", "REPLACE", "APPEND", "PREPEND")


class InvalidEdit(ValueError):
    """A malformed edit is a rejected candidate, never a full-text fallback."""


def span_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["op", "target_span", "new_text"],
        "properties": {
            "op": {"type": "string", "enum": list(OPS)},
            "target_span": {"type": "string"},
            "new_text": {"type": "string"},
        },
    }


def apply_span_edit(parent: str, edit: dict) -> str:
    """Preserve the exact parent outside one unambiguous, literal span."""
    fields = ("op", "target_span", "new_text")
    if not isinstance(edit, dict) or set(edit) != set(fields):
        raise InvalidEdit("invalid_fields")
    op, span, text = (edit[k] for k in fields)
    if not all(isinstance(v, str) for v in (op, span, text)) or op not in OPS:
        raise InvalidEdit("invalid_operation_or_type")
    if op != "REPLACE" and span:
        raise InvalidEdit("unexpected_target_span")
    if op == "KEEP":
        if text:
            raise InvalidEdit("unexpected_keep_text")
        return parent
    if not text.strip():
        raise InvalidEdit("empty_new_text")
    if op == "APPEND":
        return parent + ("" if parent[-1:].isspace() or text[0].isspace() else " ") + text
    if op == "PREPEND":
        return text + ("" if text[-1].isspace() or parent[:1].isspace() else " ") + parent

    if not span.strip():
        raise InvalidEdit("empty_span")
    start = parent.find(span)
    if start < 0:
        raise InvalidEdit("missing_span")
    # str.count misses overlapping occurrences, e.g. "aa" in "aaa".
    if parent.find(span, start + 1) >= 0:
        raise InvalidEdit("ambiguous_span")
    prefix, suffix = parent[:start], parent[start + len(span):]
    if not any(c.isalnum() for c in prefix + suffix):
        raise InvalidEdit("whole_request")
    if text == span:
        raise InvalidEdit("unchanged_span")
    return prefix + text + suffix
