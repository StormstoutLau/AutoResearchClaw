"""Single blueprint contract registry (P-284).

Before this module, the same blueprint facts were re-derived in several
places: symbol lists in ``codegen_evidence``, the train/data entry whitelists
in ``integration_probe`` (including the embedded probe script), and the prompt
contract block.  Any drift between those copies surfaced only at runtime.

``build_contract_registry`` parses the blueprint once into file/symbol
contracts (signature, arity, role, return shape); static validation, the
integration probe and the prompt block all read this registry instead of
keeping their own lists.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping
import re

TRAIN_ENTRY_NAMES = ("train_model", "fit_model", "train")
DATA_ENTRY_PREFIXES = ("get_", "load_", "make_", "build_")
DATA_ENTRY_SUFFIX = "dataset"
# P-393 (S-2): the probe's canonical data entry.  Other whitelisted names are
# kept for legacy blueprints, but when a declaration explicitly returns a
# DataLoader mapping it is not a probe dataset entry and must not short-circuit
# the deterministic `get_dataset` injection.
CANONICAL_DATA_ENTRY_NAME = "get_dataset"
_DATA_LOADER_RE = re.compile(r"dataloader|dict\s*\[\s*str\s*,\s*[^\]]*loader", re.I)

CONFIG_PARAM_NAMES = frozenset({
    "config", "cfg", "settings", "conf", "configuration",
})
DATASET_PARAM_NAMES = frozenset({
    "dataset", "data", "ds", "datasets", "data_bundle",
})

_SYMBOL_KEYS = ("symbols", "required_symbols", "classes", "functions")
_SIGNATURE_KEYS = ("functions", "symbols", "required_symbols")
_FILE_NAME_KEYS = ("name", "path", "filename", "file")
_RETURN_KEYS = ("returns", "return_shape", "return_type", "return")
_CONFIG_SUFFIXES = ("Config", "Settings", "Params")


def is_train_entry_name(name: str) -> bool:
    return str(name or "") in TRAIN_ENTRY_NAMES


def is_data_entry_name(name: str) -> bool:
    text = str(name or "")
    return text.startswith(DATA_ENTRY_PREFIXES) and text.endswith(
        DATA_ENTRY_SUFFIX
    )


def declaration_mentions_loader(declaration: Any) -> bool:
    """P-393 (S-2): does a blueprint function declaration expose a loader?

    A function such as ``load_dataset(cfg) -> dict[str, DataLoader]`` has a
    whitelisted name but returns a mapping of loaders, not the probe dataset
    mapping (``X`` / ``y_next``).  Only explicit declaration text is checked;
    name-only legacy declarations stay compatible.
    """
    if isinstance(declaration, Mapping):
        parts = [
            str(value)
            for key, value in declaration.items()
            if str(key) != "name" and isinstance(value, (str, int, float))
        ]
        text = " ".join(parts)
    else:
        text = str(declaration or "")
    return bool(_DATA_LOADER_RE.search(text))


def param_role(name: str) -> str:
    lowered = str(name or "").strip().lower()
    if lowered in CONFIG_PARAM_NAMES:
        return "config"
    if lowered in DATASET_PARAM_NAMES:
        return "dataset"
    return ""


def split_signature_params(text: str) -> list[str]:
    """Split a parameter list on top-level commas (respect brackets/quotes)."""
    parts: list[str] = []
    depth = 0
    quote = ""
    start = 0
    for index, char in enumerate(text):
        if quote:
            if char == quote:
                quote = ""
            continue
        if char in ("'", '"'):
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return parts


@dataclass(frozen=True)
class SignatureContract:
    """Parsed ``(config, dataset=..., *args) -> T`` declaration."""

    text: str
    positional: tuple[str, ...]
    required: int
    wildcard: bool
    returns: str = ""

    @property
    def arity(self) -> tuple[int, int]:
        return len(self.positional), self.required


def parse_signature(signature: str) -> SignatureContract | None:
    """Parse a signature string; ``None`` when no parameter list exists.

    ``wildcard`` is true when the declaration contains ``*args`` /
    ``**kwargs``: such a function accepts any call shape, so arity checks are
    skipped by consumers.
    """
    text = str(signature or "")
    start = text.find("(")
    if start < 0:
        return None
    depth = 0
    end = -1
    for index in range(start, len(text)):
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                end = index
                break
    if end < 0:
        return None
    body = text[start + 1:end].strip()
    names: list[str] = []
    required = 0
    wildcard = False
    for raw in split_signature_params(body) if body else []:
        token = raw.strip()
        if not token or token in ("/", "*"):
            continue
        if token.startswith("**") or token.startswith("*"):
            wildcard = True
            continue
        name = token.split("=", 1)[0].split(":", 1)[0].strip()
        if not name.isidentifier():
            return None
        names.append(name)
        if "=" not in token:
            required += 1
    returns = text[end + 1:].strip()
    if returns.startswith("->"):
        returns = returns[2:].strip()
    return SignatureContract(
        text=text,
        positional=tuple(names),
        required=required,
        wildcard=wildcard,
        returns=returns,
    )


@dataclass(frozen=True)
class SymbolContract:
    """One declared symbol in one blueprint file."""

    file: str
    name: str
    source_key: str
    signature: SignatureContract | None = None
    role: str = "other"
    return_shape: str = ""
    required: bool = True


@dataclass(frozen=True)
class FileContract:
    """One blueprint file and the symbols it must deliver."""

    file: str
    ordered: bool
    optional: bool
    role: str
    symbols: tuple[SymbolContract, ...] = ()

    @property
    def declared_symbols(self) -> tuple[str, ...]:
        return tuple(symbol.name for symbol in self.symbols)


@dataclass(frozen=True)
class ContractRegistry:
    """Blueprint-derived contract source of truth."""

    files: tuple[FileContract, ...]

    @property
    def symbols(self) -> tuple[SymbolContract, ...]:
        return tuple(symbol for item in self.files for symbol in item.symbols)

    def for_file(self, file_name: str) -> tuple[SymbolContract, ...]:
        wanted = _basename(file_name)
        return tuple(
            symbol for symbol in self.symbols if symbol.file == wanted
        )

    def by_role(self, role: str) -> tuple[SymbolContract, ...]:
        return tuple(symbol for symbol in self.symbols if symbol.role == role)

    @property
    def train_entries(self) -> tuple[SymbolContract, ...]:
        return self.by_role("train")

    @property
    def data_entries(self) -> tuple[SymbolContract, ...]:
        return self.by_role("data")

    def declared_symbol_pairs(
        self, *, ordered_only: bool = True,
    ) -> tuple[tuple[str, str], ...]:
        """``(file, symbol)`` pairs, matching the legacy symbol gate."""
        out: list[tuple[str, str]] = []
        for item in self.files:
            if ordered_only and not item.ordered:
                continue
            out.extend((item.file, symbol.name) for symbol in item.symbols)
        return tuple(out)

    def declared_signature_triples(
        self,
    ) -> tuple[tuple[str, str, str], ...]:
        """``(file, function, signature)`` triples that declare a signature."""
        out: list[tuple[str, str, str]] = []
        for symbol in self.symbols:
            if symbol.source_key not in _SIGNATURE_KEYS:
                continue
            if symbol.signature is None:
                continue
            out.append((symbol.file, symbol.name, symbol.signature.text))
        return tuple(out)


def _as_text(value: Any) -> str:
    return str(value).strip() if isinstance(value, (str, int, float)) else ""


def _basename(name: str) -> str:
    return str(name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()


def _file_entries(blueprint: Mapping[str, Any]) -> list[dict[str, Any]]:
    entries = blueprint.get("files")
    if isinstance(entries, dict):
        entries = [
            {**entry, "name": entry.get("name") or str(key)}
            if isinstance(entry, dict) else {"name": str(key)}
            for key, entry in entries.items()
        ]
    if not isinstance(entries, list):
        return []
    return [
        entry for entry in entries
        if isinstance(entry, dict) and entry.get("name")
    ]


def _symbol_role(name: str) -> str:
    if is_train_entry_name(name):
        return "train"
    if is_data_entry_name(name):
        return "data"
    return "other"


def _file_role(file_name: str, symbols: Iterable[SymbolContract]) -> str:
    if _basename(file_name) == "main.py":
        return "entrypoint"
    stem = _basename(file_name).rsplit(".", 1)[0]
    if stem.endswith(_CONFIG_SUFFIXES):
        return "config"
    roles = {symbol.role for symbol in symbols}
    if "train" in roles:
        return "train"
    if "data" in roles:
        return "data"
    return "module"


def _declared_symbols_for_entry(entry: Mapping[str, Any]) -> list[SymbolContract]:
    file_name = _basename(next(
        (_as_text(entry.get(key)) for key in _FILE_NAME_KEYS
         if _as_text(entry.get(key))),
        "",
    ))
    if not file_name:
        return []
    out: list[SymbolContract] = []
    for key in _SYMBOL_KEYS:
        value = entry.get(key)
        items = value if isinstance(value, (list, tuple)) else [value]
        for item in items:
            signature_text = ""
            return_shape = ""
            if isinstance(item, str):
                symbol = item.strip()
            elif isinstance(item, Mapping):
                symbol = _as_text(item.get("name"))
                signature_text = _as_text(item.get("signature"))
                return_shape = next(
                    (
                        _as_text(item.get(key2))
                        for key2 in _RETURN_KEYS
                        if _as_text(item.get(key2))
                    ),
                    "",
                )
            else:
                symbol = ""
            # Only real identifiers can be definitions (P-232/P-240).
            if not symbol or not symbol.isidentifier() or symbol == "__main__":
                continue
            signature = parse_signature(signature_text) if signature_text else None
            out.append(SymbolContract(
                file=file_name,
                name=symbol,
                source_key=key,
                signature=signature,
                role=_symbol_role(symbol),
                return_shape=return_shape or (
                    signature.returns if signature is not None else ""
                ),
                required=not bool(entry.get("optional")),
            ))
    return out


def build_contract_registry(blueprint: Mapping[str, Any]) -> ContractRegistry:
    """Derive the file/symbol contract registry from a parsed blueprint."""
    files: list[FileContract] = []
    for entry in _file_entries(blueprint):
        symbols = tuple(_declared_symbols_for_entry(entry))
        file_name = symbols[0].file if symbols else _basename(next(
            (_as_text(entry.get(key)) for key in _FILE_NAME_KEYS
             if _as_text(entry.get(key))),
            "",
        ))
        if not file_name:
            continue
        files.append(FileContract(
            file=file_name,
            ordered="generation_order" in entry,
            optional=bool(entry.get("optional")),
            role=_file_role(file_name, symbols),
            symbols=symbols,
        ))
    return ContractRegistry(files=tuple(files))
