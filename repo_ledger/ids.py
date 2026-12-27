"""Entity ID spellings: project-key prefix, type aliases, and their resolution to a local ID.

The canonical form is ``KEY-TYPE-N`` (for example ``FRX-DEC-298``). Inside its own ledger a
project may write the short form ``TYPE-N``; a former project key and a type alias
(``DECISION`` for ``DEC``) resolve to the same entity. Parsing runs right to left: the
number, then a configured type spelling (letters only), then the project key, so
``FRX2-TASK-16`` and ``FRX-TASK-216`` never collide.
"""
from dataclasses import dataclass
import re

from .config import NAMESPACE_KEY_RE

KEY_PATTERN = r"[A-Z0-9]{1,5}"


@dataclass(frozen=True)
class Resolved:
    """kind: local (entity of this ledger), foreign (declared external key),
    unknown_namespace, bare (a short TYPE-N in a several-project ledger, where it names no
    entity unless it is a registered legacy alias), or invalid (not an ID spelling here)."""
    kind: str
    local_id: str = ""
    namespace: str = ""
    type_name: str = ""
    number: str = ""


def reference_pattern(cfg, with_namespace=None, extra_spellings=()):
    """Regex for ID mentions; the left boundary is tested by the caller.

    Without [namespaces] (and with_namespace left as None) the pattern has no key group, so
    a project that has not opted in scans exactly as before.
    """
    names = sorted(set(cfg.type_spellings()) | set(extra_spellings), key=lambda t: (-len(t), t))
    spellings = "|".join(re.escape(t) for t in names)
    if with_namespace is None:
        with_namespace = cfg.namespaces.configured
    key = rf"(?:(?P<ns>{KEY_PATTERN})-)?" if with_namespace else ""
    return re.compile(rf"{key}(?P<type>{spellings})-(?P<num>[0-9]+)(?![\w-])")


def classify(cfg, namespace, spelling, number):
    type_name = cfg.canonical_type(spelling)
    if type_name is None:
        return Resolved("invalid")
    if namespace and not NAMESPACE_KEY_RE.fullmatch(namespace):
        return Resolved("invalid")
    ns = cfg.namespaces
    if ns.qualified:
        if not namespace:
            return Resolved("bare", f"{type_name}-{number}", "", type_name, number)
        key = ns.current_key(namespace)
        if key:
            return Resolved("local", f"{key}-{type_name}-{number}", key, type_name, number)
    elif not namespace or namespace in ns.local_keys():
        return Resolved("local", f"{type_name}-{number}", namespace or ns.default, type_name, number)
    if namespace in ns.external:
        return Resolved("foreign", "", namespace, type_name, number)
    return Resolved("unknown_namespace", "", namespace, type_name, number)


def resolve(cfg, token):
    """Resolve one whole token such as ``FRX-DEC-298``, ``DECISION-298`` or ``TASK-16``."""
    if not isinstance(token, str):
        return Resolved("invalid")
    match = reference_pattern(cfg, with_namespace=True).fullmatch(token)
    if not match:
        return Resolved("invalid")
    namespace = match["ns"] or ""
    if namespace and not cfg.namespaces.configured:
        # A key prefix only means something once this ledger declares its own key.
        return Resolved("invalid")
    return classify(cfg, namespace, match["type"], match["num"])


def canonical_id(cfg, local_id):
    """Full canonical spelling of a local ID: ``KEY-TYPE-N`` when a project key is declared."""
    if cfg.namespaces.configured and not cfg.namespaces.qualified:
        return f"{cfg.namespaces.default}-{local_id}"
    return local_id


def id_type(entity_id_or_scope):
    """Type part of ``KEY-TYPE-N``, ``TYPE-N``, ``KEY-TYPE`` or ``TYPE``."""
    parts = entity_id_or_scope.split("-")
    if parts[-1].isdigit():
        parts = parts[:-1]
    return parts[-1]


def id_scope(entity_id):
    """Counter scope of an ID: ``KEY-TYPE`` in a several-project ledger, else ``TYPE``."""
    return entity_id.rsplit("-", 1)[0]
