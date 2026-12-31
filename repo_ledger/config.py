"""Strict Python 3.11+ TOML configuration."""
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
import re
import tomllib
from .errors import LedgerError

DEFAULT_GUARD_SCOPE = [
    "*.py", "**/*.py", "*.ts", "**/*.ts", "*.js", "**/*.js",
    "*.go", "**/*.go", "*.rs", "**/*.rs", "*.json", "**/*.json",
    "*.md", "**/*.md",
]

REFERENCE_TOKEN_RE = re.compile(r"[A-Z][A-Z_]*-[0-9]{1,}")
# Namespace (project) keys: 1-5 uppercase letters and digits in any order, at least one letter.
NAMESPACE_KEY_RE = re.compile(r"(?=[A-Z0-9]*[A-Z])[A-Z0-9]{1,5}")
TYPE_NAME_RE = re.compile(r"[A-Z][A-Z_]*")
PRESET_NAME_RE = re.compile(r"[a-z][a-z0-9_-]*")
PRESET_DIR = Path(__file__).resolve().parent / "presets"
PUBLIC_TEXT_EXTENSIONS = (".md", ".tex", ".bib", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml",
                          ".toml", ".py", ".rst", ".html", ".cff", ".sty", ".cls", ".bbl")


def relative_path(value):
    return (isinstance(value, str) and bool(value) and "\\" not in value
            and ":" not in value and not PurePosixPath(value).is_absolute()
            and all(p not in ("", ".", "..", ".git") for p in value.split("/")))


def _guard_glob(value):
    """Accept repository-relative matching patterns, never arbitrary regex."""
    return (isinstance(value, str) and bool(value) and "\\" not in value
            and ":" not in value and not PurePosixPath(value).is_absolute()
            and all(p not in ("", ".", "..", ".git") for p in value.split("/")))


def _guard_token(value):
    return (isinstance(value, str) and bool(value) and value == value.strip()
            and not any(ord(c) < 32 or c in "\x7f\x85\u2028\u2029" for c in value))


def _reference_token(value):
    """Exemptions name the exact token they silence; never a shape or a path."""
    return isinstance(value, str) and bool(REFERENCE_TOKEN_RE.fullmatch(value))

@dataclass
class EntityTypeConfig:
    prefix: str
    allowed_statuses: list[str]
    require_anchor: bool = True
    description: str = ""
    # Other spellings of this type (for example DECISION for DEC); never a second counter.
    aliases: list[str] = field(default_factory=list)


@dataclass
class LegacyGuardConfig:
    enabled: bool = True
    scope_globs: list[str] = field(default_factory=lambda: list(DEFAULT_GUARD_SCOPE))
    exclude_globs: list[str] = field(default_factory=list)
    forbidden_tokens: list[str] = field(default_factory=list)
    file_exemptions: list[str] = field(default_factory=list)
    column_masks: dict[str, list[int]] = field(default_factory=dict)
    fence_exemptions: list[str] = field(default_factory=list)
    string_line_exemptions: dict[str, list[int]] = field(default_factory=dict)
    # A retired alias that is also ordinary text elsewhere (H2, D3) is reported only in the
    # files its globs declare; hits elsewhere are counted in the audit, never dropped silently.
    ambiguous_tokens: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class IndexConfig:
    """Optional [index] table: where repo-ledger index writes pages and whether check verifies them."""
    out_dir: str = ""
    check: bool = False


@dataclass
class FullNameGuardConfig:
    """User-facing prose: every entity mention carries its full registered name."""
    enabled: bool = False
    scope_globs: list[str] = field(default_factory=list)
    exclude_globs: list[str] = field(default_factory=list)
    display_prefixes: dict[str, str] = field(default_factory=dict)


@dataclass
class LetterLabelGuardConfig:
    """Prose ordinals (sections, headings, list and table labels) carry digits only."""
    enabled: bool = False
    scope_globs: list[str] = field(default_factory=lambda: ["*.md", "**/*.md"])
    exclude_globs: list[str] = field(default_factory=list)
    # Literal tokens per label kind that are domain terms, not ordinals (3d, 8b, (c)); each
    # allowed hit is listed in the audit.
    allowed_tokens: dict[str, list[str]] = field(default_factory=dict)


# Label kinds an allow-list may name.  Section pointers and step numbers are always labels.
ALLOWABLE_LABEL_KINDS = ("heading", "list", "table", "inline")


@dataclass
class NamingBaselineConfig:
    """Ratchet for historical text: rows may only be removed, never added."""
    path: str = ""
    history_globs: list[str] = field(default_factory=list)
    live_globs: list[str] = field(default_factory=list)


@dataclass
class NamespaceKey:
    """One project (namespace) key; former keys stay resolvable and are never reassigned."""
    key: str
    name: str = ""
    role: str = ""
    former: list[str] = field(default_factory=list)


@dataclass
class NamespaceConfig:
    """Optional [namespaces] table: this ledger's project key, its former keys and known foreign keys."""
    default: str = ""
    keys: dict = field(default_factory=dict)
    external: list[str] = field(default_factory=list)

    @property
    def configured(self):
        return bool(self.keys)

    @property
    def qualified(self):
        """Several-project ledger: every registry ID carries its project key (KEY-TYPE-N)."""
        return bool(self.keys) and not self.default

    def local_keys(self):
        """Every key of this ledger and every former spelling of one."""
        return {name for spec in self.keys.values() for name in (spec.key, *spec.former)}

    def current_key(self, spelling):
        """The current key for a key or a former key of this ledger, else None."""
        for spec in self.keys.values():
            if spelling == spec.key or spelling in spec.former:
                return spec.key
        return None


@dataclass
class PublicGuardConfig:
    """Opt-in guard: files published outside the project carry no internal IDs."""
    enabled: bool = False
    scope_globs: list[str] = field(default_factory=list)
    exclude_globs: list[str] = field(default_factory=list)
    flag_namespace_keys: bool = False
    exemptions: dict = field(default_factory=dict)


@dataclass
class ExportConfig:
    """Optional [export]: where repo-ledger export writes this ledger's ID list for other projects."""
    path: str = ""
    check: bool = False


@dataclass
class ExternalSnapshot:
    """One [[external]] entry: a committed copy of another project's export."""
    snapshot: str
    source: str = ""


@dataclass
class LedgerConfig:
    schema_version: str = "1.0"
    registry_path: str = ".ledger/ENTITY_REGISTRY.md"
    archive_registry_paths: list[str] = field(default_factory=list)
    allow_gaps: bool = True
    independent_order: bool = False
    unique_order_within_scope: bool = False
    code_extensions: list[str] = field(default_factory=lambda: [".py", ".ts", ".js", ".go", ".rs", ".json", ".md"])
    ignore_globs: list[str] = field(default_factory=list)
    reference_exemptions: dict[str, list[str]] = field(default_factory=dict)
    legacy_guard: LegacyGuardConfig = field(default_factory=LegacyGuardConfig)
    index: IndexConfig = field(default_factory=IndexConfig)
    full_name_guard: FullNameGuardConfig = field(default_factory=FullNameGuardConfig)
    letter_label_guard: LetterLabelGuardConfig = field(default_factory=LetterLabelGuardConfig)
    naming_baseline: NamingBaselineConfig = field(default_factory=NamingBaselineConfig)
    namespaces: NamespaceConfig = field(default_factory=NamespaceConfig)
    public_guard: PublicGuardConfig = field(default_factory=PublicGuardConfig)
    export: ExportConfig = field(default_factory=ExportConfig)
    externals: list = field(default_factory=list)
    extends: str = ""
    # True when ledger.toml has any naming table; check adds its naming audit only then.
    naming_configured: bool = False
    types: dict = field(default_factory=dict)

    def data_files(self):
        """Export and snapshot files: ID data read separately, never scanned as prose."""
        files = [self.export.path] if self.export.path else []
        return files + [entry.snapshot for entry in self.externals]

    def type_aliases(self):
        """Map every alias spelling to its declared type name."""
        return {alias: name for name, spec in self.types.items() for alias in spec.aliases}

    def canonical_type(self, spelling):
        """Declared type name for a declared name or one of its aliases, else None."""
        if spelling in self.types:
            return spelling
        return self.type_aliases().get(spelling)

    def type_spellings(self):
        """Declared type names plus aliases, longest first so a regex never stops at a prefix."""
        return sorted({*self.types, *self.type_aliases()}, key=lambda t: (-len(t), t))

    @classmethod
    def default(cls):
        return cls(types={
            "TASK": EntityTypeConfig("TASK", ["BACKLOG", "READY", "IN_PROGRESS", "BLOCKED", "DONE", "DROPPED"]),
            "DECISION": EntityTypeConfig("DECISION", ["DRAFT", "IN_FORCE", "SUPERSEDED"]),
            "ISSUE": EntityTypeConfig("ISSUE", ["OPEN", "INVESTIGATING", "RESOLVED", "WONT_FIX"]),
        })

    @classmethod
    def load(cls, path):
        def fail(reason):
            raise LedgerError("ERR_CONFIG", reason, f"{path}:1:1", category="configuration")
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            fail(str(exc))
        if set(data) - {"ledger", "types", "legacy_guard", "reference_exemptions", "index",
                        "full_name_guard", "letter_label_guard", "naming_baseline",
                        "namespaces", "public_guard", "export", "external"}:
            fail("Unknown top-level configuration field")
        cfg = cls.default()
        section = data.get("ledger", {})
        allowed = {"schema_version", "registry_path", "archive_registry_paths", "allow_gaps", "independent_order",
                   "unique_order_within_scope",
                   "code_extensions", "ignore_globs", "doc_dirs", "extends"}
        if not isinstance(section, dict) or set(section) - allowed:
            fail("Unknown ledger field (transition/evidence policies are not supported yet)")
        for key, value in section.items():
            if key == "doc_dirs":
                if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                    fail("doc_dirs must be a string array; retained for legacy compatibility")
                continue
            setattr(cfg, key, value)
        if cfg.schema_version != "1.0" or not relative_path(cfg.registry_path):
            fail("Expected schema 1.0 and a safe repository-relative registry_path")
        archives = cfg.archive_registry_paths
        if (not isinstance(archives, list) or not all(relative_path(p) for p in archives)
                or len(set(archives)) != len(archives) or cfg.registry_path in archives):
            fail("archive_registry_paths must be distinct safe paths excluding registry_path")
        for key in ("allow_gaps", "independent_order", "unique_order_within_scope"):
            if type(getattr(cfg, key)) is not bool:
                fail(f"{key} must be boolean")
        for key in ("code_extensions", "ignore_globs"):
            value = getattr(cfg, key)
            if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
                fail(f"{key} must be a string array")
        if not all(x.startswith(".") for x in cfg.code_extensions):
            fail("code_extensions entries must start with a dot")
        guard_data = data.get("legacy_guard", {})
        if not isinstance(guard_data, dict):
            fail("legacy_guard must be a table")
        allowed_guard = {"enabled", "scope_globs", "exclude_globs", "forbidden_tokens",
                         "file_exemptions", "column_masks", "fence_exemptions",
                         "string_line_exemptions", "ambiguous_tokens"}
        if set(guard_data) - allowed_guard:
            fail("Unknown legacy_guard field")
        guard = LegacyGuardConfig()
        for key, value in guard_data.items():
            setattr(guard, key, value)
        if type(guard.enabled) is not bool:
            fail("legacy_guard.enabled must be boolean")
        for key in ("scope_globs", "exclude_globs", "file_exemptions"):
            value = getattr(guard, key)
            if not isinstance(value, list) or not all(_guard_glob(x) for x in value):
                fail(f"legacy_guard.{key} must be a string array of safe globs")
        if not isinstance(guard.forbidden_tokens, list) or not all(_guard_token(x) for x in guard.forbidden_tokens):
            fail("legacy_guard.forbidden_tokens must be a string array of literal tokens")
        if len(set(guard.forbidden_tokens)) != len(guard.forbidden_tokens):
            fail("legacy_guard.forbidden_tokens must be distinct")
        if not isinstance(guard.fence_exemptions, list) or not all(isinstance(x, str) for x in guard.fence_exemptions):
            fail("legacy_guard.fence_exemptions must be a string array")
        for key in ("column_masks", "string_line_exemptions"):
            value = getattr(guard, key)
            if not isinstance(value, dict) or not all(
                _guard_glob(path) and isinstance(columns, list)
                and all(type(number) is int and number > 0 for number in columns)
                and len(set(columns)) == len(columns)
                for path, columns in value.items()):
                fail(f"legacy_guard.{key} must map safe globs to distinct positive integer arrays")
        # Whether each key is a guarded token is checked by scan_legacy, which also knows the
        # registry's legacy values.  An empty glob list would retire the guard for that token.
        if not isinstance(guard.ambiguous_tokens, dict) or not all(
                _guard_token(token) and isinstance(scope, list) and scope
                and all(_guard_glob(x) for x in scope) and len(set(scope)) == len(scope)
                for token, scope in guard.ambiguous_tokens.items()):
            fail("legacy_guard.ambiguous_tokens must map literal tokens to nonempty arrays of "
                 "distinct safe globs where the token is still reported")
        guard.ambiguous_tokens = {token: list(scope) for token, scope in guard.ambiguous_tokens.items()}
        cfg.legacy_guard = guard
        exemptions = data.get("reference_exemptions", {})
        if not isinstance(exemptions, dict) or not all(
            _guard_glob(path) and isinstance(tokens, list) and tokens
            and all(_reference_token(token) for token in tokens)
            and len(set(tokens)) == len(tokens)
            for path, tokens in exemptions.items()):
            fail("reference_exemptions must map safe file globs to distinct TYPE-N literal tokens")
        cfg.reference_exemptions = {path: list(tokens) for path, tokens in exemptions.items()}
        index_data = data.get("index", {})
        if not isinstance(index_data, dict):
            fail("index must be a table")
        if set(index_data) - {"out_dir", "check"}:
            fail("index has an unknown field; only out_dir and check are supported")
        index = IndexConfig(index_data.get("out_dir", ""), index_data.get("check", False))
        if "out_dir" in index_data and not relative_path(index.out_dir):
            fail("index.out_dir must be a safe repository-relative directory without a trailing slash")
        if type(index.check) is not bool:
            fail("index.check must be boolean")
        if index.check and not index.out_dir:
            fail("index.check = true requires index.out_dir")
        cfg.index = index
        preset = {}
        if cfg.extends != "":
            if not isinstance(cfg.extends, str) or not PRESET_NAME_RE.fullmatch(cfg.extends):
                fail("ledger.extends must name a bundled type catalog, for example \"research\"")
            preset = load_preset(cfg.extends, fail)
        if "types" in data:
            if not isinstance(data["types"], dict) or not data["types"]:
                fail("types must be a nonempty table")
            cfg.types = {}
            for name, spec in data["types"].items():
                base = _preset_entry(preset, name)
                cfg.types[name] = _parse_type(name, spec, fail, base)
        elif preset:
            cfg.types = {name: spec for name, spec in preset.items()}
        _check_aliases(cfg.types, fail)
        _load_namespaces(cfg, data, fail)
        _load_public_guard(cfg, data, fail)
        _load_federation(cfg, data, fail)
        _load_naming_guards(cfg, data, fail)
        return cfg


def _parse_type(name, spec, fail, base=None):
    """One [types.NAME] table; fields missing here are taken from the catalog entry, if any."""
    if not TYPE_NAME_RE.fullmatch(name) or not isinstance(spec, dict):
        fail("Invalid type name or table")
    if set(spec) - {"prefix", "allowed_statuses", "require_anchor", "description", "aliases"}:
        fail("Unknown type configuration field")
    statuses = spec.get("allowed_statuses", base.allowed_statuses if base else None)
    if (not isinstance(statuses, list) or not statuses
        or not all(isinstance(s, str) and re.fullmatch("[A-Z][A-Z_]*", s) for s in statuses)
        or len(set(statuses)) != len(statuses)):
        fail("allowed_statuses must be distinct uppercase names")
    anchor = spec.get("require_anchor", base.require_anchor if base else True)
    if spec.get("prefix", name) != name or type(anchor) is not bool:
        fail("prefix must equal type name; require_anchor must be boolean")
    description = spec.get("description", base.description if base else "")
    if not isinstance(description, str):
        fail("description must be a string")
    if "aliases" in spec:
        aliases = spec["aliases"]
    elif base:
        # A project that declares a catalog alias (DECISION) keeps the catalog name (DEC) as an alias.
        aliases = [a for a in [base.prefix, *base.aliases] if a != name]
    else:
        aliases = []
    if (not isinstance(aliases, list) or not all(isinstance(a, str) and TYPE_NAME_RE.fullmatch(a)
                                                 for a in aliases)
            or len(set(aliases)) != len(aliases) or name in aliases):
        fail(f"types.{name}.aliases must be distinct type-shaped names other than {name}")
    return EntityTypeConfig(name, list(statuses), anchor, description, list(aliases))


def _preset_entry(preset, name):
    for spec in preset.values():
        if name == spec.prefix or name in spec.aliases:
            return spec
    return None


def _check_aliases(types, fail):
    seen = set(types)
    for name, spec in types.items():
        for alias in spec.aliases:
            if alias in seen:
                fail(f"Type alias {alias} collides with a declared type or another alias")
            seen.add(alias)


def load_preset(name, fail=None):
    """Bundled type catalog: name -> EntityTypeConfig, in catalog order."""
    def failure(reason):
        if fail:
            fail(reason)
        raise LedgerError("ERR_CONFIG", reason, category="configuration")
    path = PRESET_DIR / f"{name}.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        failure(f"Unknown type catalog {name!r}: {exc}")
    types = data.get("types")
    if set(data) - {"types"} or not isinstance(types, dict) or not types:
        failure(f"Type catalog {name!r} must contain only a nonempty [types] table")
    parsed = {key: _parse_type(key, spec, failure) for key, spec in types.items()}
    _check_aliases(parsed, failure)
    return parsed


def reserved_names(cfg):
    """Type names and aliases a namespace key may never equal (declared plus bundled catalog)."""
    names = set(cfg.types) | set(cfg.type_aliases())
    for spec in load_preset("research").values():
        names |= {spec.prefix, *spec.aliases}
    return names


def _load_namespaces(cfg, data, fail):
    section = data.get("namespaces")
    if section is None:
        return
    if not isinstance(section, dict) or set(section) - {"default", "keys", "external"}:
        fail("namespaces supports only default, keys and external")
    reserved = reserved_names(cfg)

    def key_ok(value):
        return isinstance(value, str) and bool(NAMESPACE_KEY_RE.fullmatch(value)) and value not in reserved

    keys_data = section.get("keys", {})
    if not isinstance(keys_data, dict) or not keys_data:
        fail("namespaces.keys must declare this ledger's project key")
    ns = NamespaceConfig()
    used = set()
    for key, spec in keys_data.items():
        if not key_ok(key):
            fail(f"Namespace key {key!r} must be 1-5 uppercase letters or digits with at least one "
                 "letter, and must not equal a type name or alias")
        if isinstance(spec, str):
            spec = {"name": spec}
        if not isinstance(spec, dict) or set(spec) - {"name", "role", "former"}:
            fail(f"namespaces.keys.{key} supports only name, role and former")
        name, role, former = spec.get("name", ""), spec.get("role", ""), spec.get("former", [])
        if not isinstance(name, str) or role not in ("", "hub"):
            fail(f"namespaces.keys.{key}: name must be a string and role empty or \"hub\"")
        if (len(key) == 1) != (role == "hub"):
            fail(f"namespaces.keys.{key}: one-character keys are reserved for domain hubs "
                 "(role = \"hub\"), and a hub key has one character")
        if (not isinstance(former, list) or not all(key_ok(f) for f in former)
                or len(set(former)) != len(former)):
            fail(f"namespaces.keys.{key}.former must list distinct valid former keys")
        for value in (key, *former):
            if value in used:
                fail(f"Namespace key {value} is used twice; a former key is never reassigned")
            used.add(value)
        ns.keys[key] = NamespaceKey(key, name, role, list(former))
    default = section.get("default", "")
    if default and (len(ns.keys) != 1 or default not in ns.keys):
        fail("namespaces.default must name the single key in namespaces.keys; a ledger with several "
             "project keys has no default and stores every ID as KEY-TYPE-N")
    if not isinstance(default, str):
        fail("namespaces.default must be a string")
    ns.default = default
    external = section.get("external", [])
    if (not isinstance(external, list) or not all(key_ok(k) for k in external)
            or len(set(external)) != len(external) or used & set(external)):
        fail("namespaces.external must list distinct valid keys of other projects")
    ns.external = list(external)
    cfg.namespaces = ns


def _load_public_guard(cfg, data, fail):
    section = data.get("public_guard")
    if section is None:
        return
    allowed = {"enabled", "scope_globs", "exclude_globs", "flag_namespace_keys", "exemptions"}
    if not isinstance(section, dict) or set(section) - allowed:
        fail("Unknown public_guard field")
    guard = PublicGuardConfig()
    for key in ("enabled", "flag_namespace_keys"):
        value = section.get(key, getattr(guard, key))
        if type(value) is not bool:
            fail(f"public_guard.{key} must be boolean")
        setattr(guard, key, value)
    for key in ("scope_globs", "exclude_globs"):
        value = section.get(key, [])
        if not isinstance(value, list) or not all(_guard_glob(x) for x in value):
            fail(f"public_guard.{key} must be a string array of safe globs")
        setattr(guard, key, list(value))
    exemptions = section.get("exemptions", {})
    if not isinstance(exemptions, dict) or not all(
            _guard_glob(path) and isinstance(tokens, list) and tokens
            and all(_guard_token(t) for t in tokens) and len(set(tokens)) == len(tokens)
            for path, tokens in exemptions.items()):
        fail("public_guard.exemptions must map safe file globs to distinct literal tokens")
    guard.exemptions = {path: list(tokens) for path, tokens in exemptions.items()}
    if guard.enabled and not guard.scope_globs:
        fail("public_guard.enabled = true requires scope_globs naming the published files")
    cfg.public_guard = guard


def _load_federation(cfg, data, fail):
    section = data.get("export")
    if section is not None:
        if not isinstance(section, dict) or set(section) - {"path", "check"}:
            fail("export supports only path and check")
        export = ExportConfig(section.get("path", ".ledger/export.json"), section.get("check", False))
        if not relative_path(export.path) or not export.path.endswith(".json"):
            fail("export.path must be a safe repository-relative .json file")
        if type(export.check) is not bool:
            fail("export.check must be boolean")
        if not cfg.namespaces.configured:
            fail("[export] needs [namespaces]: an export names its project key")
        cfg.export = export
    entries = data.get("external")
    if entries is not None:
        if not isinstance(entries, list) or not entries:
            fail("external must be an array of tables: [[external]] snapshot = \"...\"")
        if not cfg.namespaces.configured:
            fail("[[external]] needs [namespaces] so that keyed references are recognised")
        seen = set()
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) - {"snapshot", "source"}:
                fail("each [[external]] supports only snapshot and source")
            snapshot, source = entry.get("snapshot"), entry.get("source", "")
            if not relative_path(snapshot) or not snapshot.endswith(".json") or snapshot in seen:
                fail("external.snapshot must be a distinct safe repository-relative .json file")
            if not isinstance(source, str) or any(ord(c) < 32 for c in source):
                fail("external.source must be a path string")
            seen.add(snapshot)
            cfg.externals.append(ExternalSnapshot(snapshot, source))
        if cfg.export.path in seen or cfg.registry_path in seen:
            fail("external.snapshot must differ from export.path and registry_path")


def _load_naming_guards(cfg, data, fail):
    """Parse the opt-in naming guards after the type vocabulary is known."""
    def table(name, allowed):
        value = data.get(name, {})
        if not isinstance(value, dict):
            fail(f"{name} must be a table")
        if set(value) - allowed:
            fail(f"Unknown {name} field")
        return value

    def globs(section, key, value):
        if not isinstance(value, list) or not all(_guard_glob(x) for x in value):
            fail(f"{section}.{key} must be a string array of safe globs")
        return list(value)

    section = table("full_name_guard", {"enabled", "scope_globs", "exclude_globs", "display_prefixes"})
    guard = FullNameGuardConfig()
    for key, value in section.items():
        if key == "enabled":
            if type(value) is not bool:
                fail("full_name_guard.enabled must be boolean")
            guard.enabled = value
        elif key == "display_prefixes":
            # Display spellings such as 任务-N map to exactly one configured type.
            if not isinstance(value, dict) or not all(
                    isinstance(prefix, str) and prefix and prefix == prefix.strip()
                    and not any(ch.isspace() or ch in "-|" for ch in prefix)
                    and prefix not in cfg.types
                    and isinstance(target, str) and target in cfg.types
                    for prefix, target in value.items()):
                fail("full_name_guard.display_prefixes must map distinct non-type prefixes "
                     "to configured types")
            guard.display_prefixes = dict(value)
        else:
            setattr(guard, key, globs("full_name_guard", key, value))
    cfg.full_name_guard = guard

    section = table("letter_label_guard", {"enabled", "scope_globs", "exclude_globs", "allowed_tokens"})
    labels = LetterLabelGuardConfig()
    for key, value in section.items():
        if key == "enabled":
            if type(value) is not bool:
                fail("letter_label_guard.enabled must be boolean")
            labels.enabled = value
        elif key == "allowed_tokens":
            labels.allowed_tokens = _allowed_label_tokens(value, fail)
        else:
            setattr(labels, key, globs("letter_label_guard", key, value))
    cfg.letter_label_guard = labels

    section = table("naming_baseline", {"path", "history_globs", "live_globs"})
    baseline = NamingBaselineConfig()
    for key, value in section.items():
        if key == "path":
            if not isinstance(value, str) or (value and not relative_path(value)):
                fail("naming_baseline.path must be empty or a safe repository-relative file")
            baseline.path = value
        else:
            setattr(baseline, key, globs("naming_baseline", key, value))
    cfg.naming_baseline = baseline
    cfg.naming_configured = any(name in data for name in ("full_name_guard", "letter_label_guard",
                                                          "naming_baseline"))

def _allowed_label_tokens(value, fail):
    """{kind: [token, ...]}: literal tokens only, each one the guard reports as that kind."""
    from .naming import reports_label  # naming imports this module; resolve at call time
    kinds = ", ".join(ALLOWABLE_LABEL_KINDS)
    if not isinstance(value, dict) or set(value) - set(ALLOWABLE_LABEL_KINDS):
        fail(f"letter_label_guard.allowed_tokens must be a table keyed by label kind ({kinds}); "
             "section pointers and step numbers cannot be allowed")
    allowed = {}
    for kind, tokens in value.items():
        if (not isinstance(tokens, list) or not tokens
                or not all(_guard_token(t) and not any(ch.isspace() for ch in t) for t in tokens)
                or len(set(tokens)) != len(tokens)):
            fail(f"letter_label_guard.allowed_tokens.{kind} must be a nonempty array of distinct "
                 "literal tokens without spaces")
        for token in tokens:
            if not reports_label(kind, token):
                fail(f"letter_label_guard.allowed_tokens.{kind}: {token!r} is not a {kind} label the "
                     "guard reports; copy the token exactly from an ERR_LETTER_LABEL reason")
        allowed[kind] = list(tokens)
    return allowed


def find_config_file(start_dir=None):
    current = (start_dir or Path.cwd()).resolve()
    for directory in (current, *current.parents):
        candidate = directory / "ledger.toml"
        if candidate.is_file():
            return candidate
        if (directory / ".git").exists():
            break
    return None
