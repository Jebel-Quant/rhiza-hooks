#!/usr/bin/env python3
"""Canonical schema for ``.rhiza/template.yml`` — keys, aliases, normalization.

This is the single source of truth for the shape of a rhiza template config. It
owns the canonical key sets (:data:`REQUIRED_KEYS`, :data:`OPTIONAL_KEYS`,
:data:`VALID_KEYS`), the :data:`KEY_ALIASES` map from accepted alias spellings to
their canonical names, and :func:`normalize_config`, which rewrites a raw mapping
so every alias becomes its canonical key. :class:`FieldRule` is the form of a rule for one key;
the rules themselves belong to the validator.

The config validator (:mod:`rhiza_hooks.check_rhiza_config`) imports from here,
so the key sets and alias handling live apart from the reporting logic. The module
is a leaf: it imports nothing from the rest of :mod:`rhiza_hooks`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

REQUIRED_KEYS = {"template-repository", "template-branch"}
# `language` names the project's rhiza language layer (python, rust, go). The
# rhiza-claude plugin writes it for every non-Python repo it scaffolds and reads it
# back for language detection, gate discovery and badge rendering, so it is
# load-bearing on the consumer side rather than decoration. Absent means Python,
# which is why Python pointers omit it and why its absence from this set went
# unnoticed until the language layers shipped in rhiza v1.3.0 (#330).
#
# Deliberately no enum of accepted values here. rhiza pins a rhiza-hooks version, so
# a hard-coded {python, rust, go} would make adding a fourth language layer upstream
# break every repo still on an older pin — the same failure this key already caused
# once. The value is type-checked in check_rhiza_config instead.
#
# `secrets` maps the template's secret names to the project's own; the sync writes the
# latter into the workflows (jebel-quant/rhiza#2112).
#
# `template-host` says which forge the template is cloned from, and `template-bundles-path`
# where the template keeps its bundle definitions. The sync reads both (#556). The host is
# not enumerated either, for the reason given for `language`.
OPTIONAL_KEYS = {
    "include",
    "exclude",
    "templates",
    "language",
    "secrets",
    "template-host",
    "template-bundles-path",
}
VALID_KEYS = REQUIRED_KEYS | OPTIONAL_KEYS
# Alternative (alias) key names mapped to their canonical spellings.
KEY_ALIASES = {
    "repository": "template-repository",
    "ref": "template-branch",
    "profiles": "templates",
}


def normalize_config(config: dict[str, Any]) -> dict[str, Any]:
    """Normalize configuration by replacing aliases with canonical keys.

    Args:
        config: Raw configuration dictionary

    Returns:
        Normalized configuration with aliases replaced
    """
    normalized: dict[str, Any] = {}
    for key, value in config.items():
        # Replace alias with canonical name if it exists
        canonical_key = KEY_ALIASES.get(key, key)
        normalized[canonical_key] = value
    return normalized


@dataclass(frozen=True)
class FieldRule:
    """Declarative rule for a presence-conditional field.

    When the field is present its value must be an instance of one of ``types``,
    otherwise ``type_error`` is reported. If ``empty_error`` is set, a falsy value
    (empty list, empty string) or a blank string is rejected with that message. ``exclude`` permits
    ``None`` by including ``type(None)`` in its ``types``.

    Both messages leave out the key, which is reported as the file spells it.
    """

    key: str
    types: tuple[type, ...]
    type_error: str
    empty_error: str | None = None
