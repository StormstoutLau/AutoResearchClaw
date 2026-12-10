"""Experiment code validation: syntax, security, and import checks.

This module provides pre-execution validation for LLM-generated experiment
code.  It catches common issues *before* running code in the sandbox,
enabling automated repair via LLM re-generation.
"""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class ValidationIssue:
    """A single validation finding."""

    severity: str  # "error" | "warning"
    category: str  # "syntax" | "security" | "import" | "style"
    message: str
    line: int | None = None
    col: int | None = None


@dataclass
class CodeValidation:
    """Aggregated validation result for a code snippet."""

    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    def summary(self) -> str:
        errs = len(self.errors)
        warns = len(self.warnings)
        if errs == 0 and warns == 0:
            return "Code validation passed."
        parts: list[str] = []
        if errs:
            parts.append(f"{errs} error(s)")
        if warns:
            parts.append(f"{warns} warning(s)")
        return "Code validation: " + ", ".join(parts)


# ---------------------------------------------------------------------------
# Dangerous call patterns (security scan)
# ---------------------------------------------------------------------------

# Fully-qualified call names that are forbidden in experiment code.
DANGEROUS_CALLS: frozenset[str] = frozenset(
    {
        "os.system",
        "os.popen",
        "os.exec",
        "os.execl",
        "os.execle",
        "os.execlp",
        "os.execlpe",
        "os.execv",
        "os.execve",
        "os.execvp",
        "os.execvpe",
        "os.remove",
        "os.unlink",
        "os.rmdir",
        "os.removedirs",
        "subprocess.call",
        "subprocess.run",
        "subprocess.Popen",
        "subprocess.check_call",
        "subprocess.check_output",
        "shutil.rmtree",
    }
)

# Bare built-in names that should never appear in experiment code.
DANGEROUS_BUILTINS: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "__import__",
    }
)

# Modules that should not be imported at all.
BANNED_MODULES: frozenset[str] = frozenset(
    {
        "subprocess",
        "shutil",
        "socket",
        "http",
        "urllib",
        "requests",
        "ftplib",
        "smtplib",
        "ctypes",
        "signal",
    }
)

# Packages considered safe / always available in experiment sandbox.
SAFE_STDLIB: frozenset[str] = frozenset(
    {
        "abc",
        "ast",
        "bisect",
        "builtins",
        "collections",
        "contextlib",
        "copy",
        "csv",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "functools",
        "glob",
        "gzip",
        "hashlib",
        "heapq",
        "io",
        "itertools",
        "json",
        "logging",
        "math",
        "operator",
        "os",  # os itself is ok, certain calls aren't
        "pathlib",
        "pickle",
        "pprint",
        "random",
        "re",
        "statistics",
        "string",
        "struct",
        "sys",
        "tempfile",
        "textwrap",
        "time",
        "traceback",
        "typing",
        "unittest",
        "uuid",
        "warnings",
        "zipfile",
    }
)

COMMON_SCIENCE: frozenset[str] = frozenset(
    {
        "numpy",
        "np",
        "pandas",
        "pd",
        "scipy",
        "sklearn",
        "matplotlib",
        "plt",
        "seaborn",
        "torch",
        "tensorflow",
        "tf",
        "jax",
        "transformers",
        "datasets",
        "tqdm",
        "yaml",
        "pyyaml",
        "rich",
        # LLM training stack
        "peft",
        "trl",
        "accelerate",
        "bitsandbytes",
        "sentencepiece",
        "tokenizers",
        "safetensors",
        "evaluate",
        "rouge_score",
        # Runtime-injected by the experiment harness
        "experiment_harness",
    }
)


# ---------------------------------------------------------------------------
# AST visitor for security checks
# ---------------------------------------------------------------------------


class _SecurityVisitor(ast.NodeVisitor):
    """Walk AST to detect dangerous calls and imports."""

    def __init__(self) -> None:
        self.issues: list[ValidationIssue] = []

    # -- function calls --

    def visit_Call(self, node: ast.Call) -> None:
        name = _resolve_call_name(node.func)
        if name in DANGEROUS_BUILTINS:
            self.issues.append(
                ValidationIssue(
                    severity="error",
                    category="security",
                    message=f"Dangerous built-in call: {name}()",
                    line=node.lineno,
                    col=node.col_offset,
                )
            )
        elif name in DANGEROUS_CALLS:
            self.issues.append(
                ValidationIssue(
                    severity="error",
                    category="security",
                    message=f"Dangerous call: {name}()",
                    line=node.lineno,
                    col=node.col_offset,
                )
            )
        self.generic_visit(node)

    # -- import statements --

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            top = alias.name.split(".")[0]
            if top in BANNED_MODULES:
                self.issues.append(
                    ValidationIssue(
                        severity="error",
                        category="security",
                        message=f"Banned module import: {alias.name}",
                        line=node.lineno,
                    )
                )
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module:
            top = node.module.split(".")[0]
            if top in BANNED_MODULES:
                self.issues.append(
                    ValidationIssue(
                        severity="error",
                        category="security",
                        message=f"Banned module import: from {node.module}",
                        line=node.lineno,
                    )
                )
        self.generic_visit(node)


def _resolve_call_name(node: ast.expr) -> str:
    """Best-effort name resolution for a Call node's func."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _resolve_call_name(node.value)
        if prefix:
            return f"{prefix}.{node.attr}"
        return node.attr
    return ""


# ---------------------------------------------------------------------------
# Import extractor
# ---------------------------------------------------------------------------


def extract_imports(code: str) -> set[str]:
    """Return top-level module names imported by *code*.

    Returns an empty set if the code can't be parsed.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()

    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".")[0])
    return modules


# ---------------------------------------------------------------------------
# Public validation functions
# ---------------------------------------------------------------------------


def validate_syntax(code: str) -> CodeValidation:
    """Check *code* parses and compiles as valid Python (P-268).

    ``ast.parse`` alone accepts constructs the compiler rejects — notably a
    ``from __future__`` import that is not at the beginning of the file
    (a model-echoed filename line pushes it down).  ``compile`` is still a
    pure syntax check: the code is not executed.
    """
    result = CodeValidation()
    try:
        ast.parse(code)
        compile(str(code), "<generated>", "exec")
    except SyntaxError as exc:
        result.issues.append(
            ValidationIssue(
                severity="error",
                category="syntax",
                message=str(exc.msg) if exc.msg else str(exc),
                line=exc.lineno,
                col=exc.offset,
            )
        )
    return result


def validate_security(code: str) -> CodeValidation:
    """Scan *code* AST for dangerous calls and imports."""
    result = CodeValidation()
    try:
        tree = ast.parse(code)
    except SyntaxError:
        # If can't parse, skip security — syntax check will catch it.
        return result
    visitor = _SecurityVisitor()
    visitor.visit(tree)
    result.issues.extend(visitor.issues)
    return result


def validate_imports(
    code: str,
    available: set[str] | None = None,
) -> CodeValidation:
    """Check that all imported modules are available.

    *available* defaults to ``SAFE_STDLIB | COMMON_SCIENCE`` plus any
    modules already in ``sys.modules``.
    """
    result = CodeValidation()
    if available is None:
        available = set(SAFE_STDLIB) | set(COMMON_SCIENCE) | set(sys.modules.keys())

    imports = extract_imports(code)
    for mod in sorted(imports):
        if mod not in available:
            result.issues.append(
                ValidationIssue(
                    severity="warning",
                    category="import",
                    message=f"Module '{mod}' may not be available in sandbox",
                )
            )
    return result


# ---------------------------------------------------------------------------
# Logic checks (P-292)
# ---------------------------------------------------------------------------


def _function_scope_nodes(
    body: list[ast.stmt],
) -> list[ast.AST]:
    """Return nodes of *body* without descending into nested scopes."""
    nodes: list[ast.AST] = []
    stack: list[ast.AST] = list(body)
    while stack:
        node = stack.pop()
        nodes.append(node)
        for child in ast.iter_child_nodes(node):
            if isinstance(
                child,
                (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda),
            ):
                continue
            stack.append(child)
    return nodes


def validate_parameter_clobber(code: str) -> CodeValidation:
    """Flag required parameters overwritten by a constant before use (P-292).

    The B-station run (2026-12-05) generated ``_as_numpy`` with a stray
    ``value = None`` as an unconditional statement; every monitor then received
    ``array([None])``, ``score()`` returned a single zero, and the probe failed
    with a constant score far away from the defect.  A required parameter that
    is unconditionally replaced by a literal and then used again is almost
    always this bug.
    """
    result = CodeValidation()
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return result

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        positional = list(node.args.posonlyargs) + list(node.args.args)
        defaults = len(node.args.defaults)
        required = positional[: len(positional) - defaults] if defaults else positional
        if not required:
            continue
        required_names = {arg.arg for arg in required}
        scoped = _function_scope_nodes(node.body)
        reads: dict[str, list[int]] = {}
        for child in scoped:
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
                reads.setdefault(child.id, []).append(child.lineno)
        for stmt in node.body:
            target: ast.expr | None = None
            value: ast.expr | None = None
            if (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                target, value = stmt.targets[0], stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                target, value = stmt.target, stmt.value
            if not isinstance(target, ast.Name) or not isinstance(value, ast.Constant):
                continue
            if target.id not in required_names:
                continue
            if not any(line > stmt.lineno for line in reads.get(target.id, ())):
                continue
            result.issues.append(
                ValidationIssue(
                    severity="error",
                    category="logic",
                    message=(
                        f"parameter '{target.id}' is unconditionally replaced "
                        "by a constant and then used again; keep the incoming "
                        "value and convert/normalise it instead"
                    ),
                    line=stmt.lineno,
                    col=stmt.col_offset,
                )
            )
    return result


_MAPPING_BASES = frozenset(
    {
        "dict",
        "Mapping",
        "MutableMapping",
        "OrderedDict",
        "defaultdict",
        "UserDict",
    }
)


def _class_base_names(cls: ast.ClassDef) -> set[str]:
    names: set[str] = set()
    for base in cls.bases:
        if isinstance(base, ast.Name):
            names.add(base.id)
        elif isinstance(base, ast.Attribute):
            names.add(base.attr)
        elif isinstance(base, ast.Subscript):
            inner = base.value
            if isinstance(inner, ast.Name):
                names.add(inner.id)
            elif isinstance(inner, ast.Attribute):
                names.add(inner.attr)
    return names


def _defines_mapping_protocol(cls: ast.ClassDef) -> bool:
    methods = {
        node.name
        for node in cls.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    return {"__getitem__", "__iter__", "__len__"} <= methods


def validate_data_entry_return(code: str) -> CodeValidation:
    """Flag data-entry functions that return a local non-mapping type (P-293).

    The B-station run (2026-12-05) had ``get_dataset() -> Dataset`` where
    ``Dataset`` was a local dataclass with attributes but no mapping protocol;
    the probe calls ``dataset["X"]`` and failed at ``dataset_shape`` only after
    the previous repair round had succeeded.
    """
    result = CodeValidation()
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return result

    classes = {
        node.name: node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
    }
    mapping_classes = {
        name
        for name, cls in classes.items()
        if (_class_base_names(cls) & _MAPPING_BASES)
        or _defines_mapping_protocol(cls)
    }

    def _bad(name: str) -> bool:
        return bool(name) and name in classes and name not in mapping_classes

    from researchclaw.pipeline.contract_registry import is_data_entry_name

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not is_data_entry_name(node.name):
            continue
        returned = ""
        annotation = node.returns
        if isinstance(annotation, ast.Name):
            returned = annotation.id
        elif isinstance(annotation, ast.Attribute):
            returned = annotation.attr
        elif isinstance(annotation, ast.Constant) and isinstance(
            annotation.value, str
        ):
            returned = annotation.value.strip()
        if not _bad(returned):
            returned = ""
            for child in ast.walk(node):
                if not isinstance(child, ast.Return) or not isinstance(
                    child.value, ast.Call
                ):
                    continue
                func = child.value.func
                name = (
                    func.id
                    if isinstance(func, ast.Name)
                    else func.attr
                    if isinstance(func, ast.Attribute)
                    else ""
                )
                if _bad(name):
                    returned = name
                    break
        if not returned:
            continue
        result.issues.append(
            ValidationIssue(
                severity="error",
                category="logic",
                message=(
                    f"data entry '{node.name}' returns '{returned}', which is "
                    "not a dict/Mapping; return a mapping with 'X' and "
                    "'y_next' keys (the probe reads dataset['X'])"
                ),
                line=node.lineno,
                col=node.col_offset,
            )
        )
    return result


def validate_code(
    code: str,
    *,
    available_packages: set[str] | None = None,
    skip_security: bool = False,
    skip_imports: bool = False,
) -> CodeValidation:
    """Run all validations and return a combined :class:`CodeValidation`.

    1. Syntax check (always)
    2. Security scan (unless *skip_security*)
    3. Import availability (unless *skip_imports*)
    4. Logic checks (P-292 parameter clobber, P-293 data-entry return type)
    """
    combined = CodeValidation()

    # 1. Syntax
    syntax = validate_syntax(code)
    combined.issues.extend(syntax.issues)
    if not syntax.ok:
        # No point running further checks if code doesn't parse
        return combined

    # 2. Security
    if not skip_security:
        security = validate_security(code)
        combined.issues.extend(security.issues)

    # 3. Import availability
    if not skip_imports:
        imp = validate_imports(code, available=available_packages)
        combined.issues.extend(imp.issues)

    # 4. Logic
    logic = validate_parameter_clobber(code)
    combined.issues.extend(logic.issues)
    entry = validate_data_entry_return(code)
    combined.issues.extend(entry.issues)

    return combined


# ---------------------------------------------------------------------------
# Error description helper (for LLM repair prompt)
# ---------------------------------------------------------------------------


def format_issues_for_llm(validation: CodeValidation) -> str:
    """Format validation issues as a concise error report for LLM repair."""
    if validation.ok and not validation.warnings:
        return "No issues found."
    lines: list[str] = []
    for issue in validation.issues:
        loc = f"line {issue.line}" if issue.line else "unknown location"
        lines.append(
            f"- [{issue.severity.upper()}] ({issue.category}) {issue.message} @ {loc}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Code complexity and quality checks (R10-Fix6)
# ---------------------------------------------------------------------------


def check_code_complexity(code: str) -> list[str]:
    """Check whether generated experiment code is too simplistic.

    Returns a list of warning strings.  Empty list means no quality concerns.
    """
    warnings: list[str] = []

    # Count non-blank, non-comment, non-import lines
    effective_lines = [
        l
        for l in code.splitlines()
        if l.strip()
        and not l.strip().startswith("#")
        and not l.strip().startswith(("import ", "from "))
    ]

    if len(effective_lines) < 10:
        warnings.append(
            f"Code has only {len(effective_lines)} effective lines "
            f"(excluding blanks/comments/imports) — likely too simple for "
            f"a research experiment"
        )

    # Check for trivially short functions/methods
    try:
        tree = ast.parse(code)
        func_count = 0
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                func_count += 1
        if func_count == 0 and len(effective_lines) > 5:
            warnings.append(
                "Code has no function definitions — research experiments "
                "should be structured with reusable functions"
            )
    except SyntaxError:
        pass

    # Check for hardcoded metrics (a common LLM failure mode)
    import re

    hardcoded_patterns = [
        (r"print\(['\"].*:\s*0\.\d+['\"]\)", "print statement with hardcoded metric value"),
        (r"metric.*=\s*0\.\d{2,}", "hardcoded metric assignment"),
    ]
    for pattern, desc in hardcoded_patterns:
        if re.search(pattern, code):
            warnings.append(f"Possible hardcoded metric: {desc}")

    # Check for trivial computation patterns
    trivial_patterns = [
        ("sum(x**2)", "trivial sum-of-squares computation"),
        ("np.sum(x**2)", "trivial sum-of-squares computation"),
        ("0.3 + idx * 0.03", "formulaic/simulated metric generation"),
    ]
    for pattern, desc in trivial_patterns:
        if pattern in code:
            warnings.append(f"Trivial computation detected: {desc}")

    return warnings


# ---------------------------------------------------------------------------
# Deep code quality analysis (Phase 1 / P1.1 + P1.2)
# ---------------------------------------------------------------------------


def check_class_quality(all_files: dict[str, str]) -> list[str]:
    """Analyze class implementations across all experiment files.

    Detects:
    - Empty or trivial class inheritance (class B(A): pass)
    - Classes with too few methods (< 2 non-dunder)
    - Duplicate class bodies (identical forward/train logic across variants)
    - nn.Module created inside forward() instead of __init__()
    """
    warnings: list[str] = []

    class_info: dict[str, dict[str, Any]] = {}

    for fname, code in all_files.items():
        if not fname.endswith(".py"):
            continue
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue

            cls_name = node.name
            methods: list[str] = []
            method_sources: dict[str, str] = {}
            has_forward_new_module = False
            body_lines = 0

            for item in ast.walk(node):
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    methods.append(item.name)
                    # Approximate method body size
                    m_start = item.lineno
                    m_end = item.end_lineno or item.lineno
                    body_len = m_end - m_start
                    method_sources[item.name] = f"{fname}:{m_start}-{m_end}"

                    # Check for nn.Module creation inside forward()
                    if item.name in ("forward", "__call__"):
                        for sub in ast.walk(item):
                            if isinstance(sub, ast.Call):
                                call_name = _resolve_call_name(sub.func)
                                if call_name.startswith("nn.") and call_name != "nn.Module":
                                    has_forward_new_module = True

            # Count effective body lines
            code_lines = code.splitlines()
            if node.end_lineno and node.lineno:
                cls_body = code_lines[node.lineno - 1 : node.end_lineno]
                body_lines = sum(
                    1 for l in cls_body
                    if l.strip() and not l.strip().startswith("#")
                    and not l.strip().startswith(("import ", "from "))
                )

            non_dunder = [m for m in methods if not m.startswith("__")]

            has_explicit_bases = bool(node.bases)

            class_info[f"{fname}:{cls_name}"] = {
                "methods": methods,
                "non_dunder": non_dunder,
                "body_lines": body_lines,
                "file": fname,
                "has_forward_new_module": has_forward_new_module,
                "class_name": cls_name,
                "has_explicit_bases": has_explicit_bases,
            }

            # --- Check 1: Empty or trivial class ---
            if body_lines <= 2:
                warnings.append(
                    f"[{fname}] Class '{cls_name}' has only {body_lines} body lines "
                    f"— likely an empty or trivial subclass (class B(A): pass)"
                )

            # --- Check 2: Too few methods for an algorithm class ---
            if (
                body_lines > 5
                and len(non_dunder) < 2
                and not has_explicit_bases
            ):
                warnings.append(
                    f"[{fname}] Class '{cls_name}' has only {len(non_dunder)} "
                    f"non-dunder method(s) — algorithm classes should have at "
                    f"least __init__ + one core method (forward/train_step/predict)"
                )

            # --- Check 3: nn.Module created in forward() ---
            if has_forward_new_module:
                warnings.append(
                    f"[{fname}] Class '{cls_name}' creates nn.Module (nn.Linear etc.) "
                    f"inside forward() — these modules are unregistered and untrained. "
                    f"Move to __init__() and register as submodules."
                )

    # --- Check 4: Duplicate class names across files ---
    duplicated_class_names: set[str] = set()
    classes_by_name: dict[str, list[dict[str, Any]]] = {}
    for info in class_info.values():
        classes_by_name.setdefault(str(info["class_name"]), []).append(info)

    for cls_name, entries in classes_by_name.items():
        non_trivial = [entry for entry in entries if int(entry["body_lines"]) > 5]
        files = sorted({str(entry["file"]) for entry in non_trivial})
        if len(files) >= 2:
            duplicated_class_names.add(cls_name)
            warnings.append(
                f"Class '{cls_name}' is defined in multiple files "
                f"({', '.join(files)}). Keep each algorithm/helper class in one "
                f"canonical module and import it elsewhere instead of duplicating "
                f"the definition."
            )

    # --- Check 5: Duplicate class implementations ---
    # Compare class body hashes to find copy-paste variants
    class_names = list(class_info.keys())
    for i, name_a in enumerate(class_names):
        info_a = class_info[name_a]
        for name_b in class_names[i + 1:]:
            info_b = class_info[name_b]
            if (
                str(info_a["class_name"]) == str(info_b["class_name"])
                and str(info_a["class_name"]) in duplicated_class_names
            ):
                continue
            if (
                info_a["body_lines"] > 5
                and info_b["body_lines"] > 5
                and info_a["non_dunder"] == info_b["non_dunder"]
                and abs(info_a["body_lines"] - info_b["body_lines"]) <= 2
            ):
                # Same methods, same body size — likely duplicates
                warnings.append(
                    f"Classes '{name_a.split(':')[1]}' and '{name_b.split(':')[1]}' "
                    f"have identical method signatures and similar body sizes "
                    f"({info_a['body_lines']} vs {info_b['body_lines']} lines) — "
                    f"may be copy-paste variants with no real algorithmic difference"
                )

    # --- Check 6: Ablation subclasses must override with different logic ---
    # Parse inheritance relationships and compare method ASTs
    for fname_code, code in all_files.items():
        if not fname_code.endswith(".py"):
            continue
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue

        # Build {class_name: ClassDef} map for this file
        file_classes: dict[str, ast.ClassDef] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                file_classes[node.name] = node

        for cls_name, cls_node in file_classes.items():
            # Check if this class inherits from another class in the same file
            for base in cls_node.bases:
                base_name = None
                if isinstance(base, ast.Name):
                    base_name = base.id
                elif isinstance(base, ast.Attribute):
                    base_name = base.attr
                if not base_name or base_name not in file_classes:
                    continue

                parent_node = file_classes[base_name]
                # Get method bodies as AST dumps for comparison
                child_methods = {
                    m.name: ast.dump(m)
                    for m in cls_node.body
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and not m.name.startswith("__")
                }
                parent_methods = {
                    m.name: ast.dump(m)
                    for m in parent_node.body
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and not m.name.startswith("__")
                }

                if not child_methods:
                    # Already caught by Check 1 (empty class)
                    continue

                # Check if all overridden methods have identical AST to parent
                identical_count = 0
                override_count = 0
                for method_name, method_dump in child_methods.items():
                    if method_name in parent_methods:
                        override_count += 1
                        if method_dump == parent_methods[method_name]:
                            identical_count += 1

                if override_count > 0 and identical_count == override_count:
                    warnings.append(
                        f"[{fname_code}] Class '{cls_name}' inherits from "
                        f"'{base_name}' and overrides {override_count} method(s), "
                        f"but ALL overridden methods have identical AST to parent "
                        f"— this is NOT a real ablation. Methods must differ."
                    )
                elif override_count == 0 and len(child_methods) > 0:
                    # Has methods but none override parent — might be fine
                    # (new methods that parent doesn't have)
                    pass

                # --- Check 7: Ablation subclass must override >=1 parent method ---
                _lname = cls_name.lower()
                if ("ablation" in _lname or "no_" in _lname or "without" in _lname):
                    parent_non_dunder = {
                        m.name
                        for m in parent_node.body
                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and not m.name.startswith("__")
                    }
                    child_overrides = set(child_methods.keys()) & parent_non_dunder
                    if not child_overrides and parent_non_dunder:
                        warnings.append(
                            f"[{fname_code}] Ablation class '{cls_name}' inherits "
                            f"from '{base_name}' but does NOT override any of its "
                            f"methods ({', '.join(sorted(parent_non_dunder))}). "
                            f"An ablation MUST override the method that removes "
                            f"the ablated component."
                        )

    return warnings


def _stmt_range(stmts: list[ast.stmt], fallback: int) -> tuple[int, int]:
    """Source range of a statement list (empty bodies collapse to *fallback*)."""
    if not stmts:
        return fallback, fallback
    start = min(getattr(stmt, "lineno", fallback) for stmt in stmts)
    end = max(
        getattr(stmt, "end_lineno", None) or getattr(stmt, "lineno", fallback)
        for stmt in stmts
    )
    return start, end


def _collect_branch_bindings(
    stmts: list[ast.stmt],
    if_line: int,
    branch_range: tuple[int, int],
    result: dict[str, list[tuple[int, int, int]]],
) -> None:
    """Record assignments made directly in one if/else branch.

    Nested ifs are collected with their own branch range so an outer ``if``
    does not make a nested assignment look unconditional.
    """
    for stmt in stmts:
        if isinstance(stmt, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            for target in _extract_assign_targets(stmt):
                result.setdefault(target, []).append(
                    (branch_range[0], branch_range[1], if_line)
                )
        elif isinstance(stmt, ast.If):
            _collect_branch_bindings(
                stmt.body,
                stmt.lineno,
                _stmt_range(stmt.body, stmt.lineno),
                result,
            )
            _collect_branch_bindings(
                stmt.orelse,
                stmt.lineno,
                _stmt_range(stmt.orelse, stmt.lineno),
                result,
            )


def _branch_assigns_all(stmts: list[ast.stmt], var: str) -> bool:
    """True when every path through *stmts* assigns *var*."""
    for stmt in stmts:
        if isinstance(stmt, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            if var in _extract_assign_targets(stmt):
                return True
        elif isinstance(stmt, ast.If):
            if (
                stmt.orelse
                and _branch_assigns_all(stmt.body, var)
                and _branch_assigns_all(stmt.orelse, var)
            ):
                return True
    return False


def _all_store_names(node: ast.AST) -> set[str]:
    return {
        sub.id
        for sub in ast.walk(node)
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store)
    }


def _function_parameters(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> set[str]:
    """P-344: every name bound by the function signature.

    Parameters are bound before the body runs, so a conditional assignment
    inside the body can never make them UnboundLocalError candidates.
    """
    args = fn_node.args
    names = {
        arg.arg
        for arg in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)
    }
    if args.vararg is not None:
        names.add(args.vararg.arg)
    if args.kwarg is not None:
        names.add(args.kwarg.arg)
    return names


def _conditional_scoping_risks(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[tuple[str, int, int, int]]:
    """Return ``(var, first_assign_line, use_line, if_line)`` risks.

    A use is risky only when it is outside every branch that assigns the
    variable and no complete if/else guarantees the binding.  This is the
    shared detector for warnings and ``auto_fix_unbound_locals``.
    """
    parameters = _function_parameters(fn_node)
    outer_bound: set[str] = set()
    conditional: dict[str, list[tuple[int, int, int]]] = {}
    safe_after: dict[str, int] = {}
    for child in fn_node.body:
        if isinstance(child, ast.If):
            _collect_branch_bindings(
                child.body,
                child.lineno,
                _stmt_range(child.body, child.lineno),
                conditional,
            )
            _collect_branch_bindings(
                child.orelse,
                child.lineno,
                _stmt_range(child.orelse, child.lineno),
                conditional,
            )
            for var in _all_store_names(child):
                if _branch_assigns_all([child], var):
                    end = getattr(child, "end_lineno", None) or child.lineno
                    safe_after[var] = max(safe_after.get(var, 0), end)
        else:
            for var in _all_store_names(child):
                outer_bound.add(var)
            for var in _extract_assign_targets(child):
                end = getattr(child, "end_lineno", None) or child.lineno
                safe_after[var] = max(safe_after.get(var, 0), end)

    risks: list[tuple[str, int, int, int]] = []
    for var, bindings in conditional.items():
        if var in outer_bound or var in parameters:
            continue
        first_line = min(item[0] for item in bindings)
        guaranteed = safe_after.get(var, 0)
        for later in ast.walk(fn_node):
            if not (
                isinstance(later, ast.Name)
                and later.id == var
                and isinstance(later.ctx, ast.Load)
            ):
                continue
            line = later.lineno
            if line <= first_line:
                continue
            if guaranteed and line > guaranteed:
                continue
            if any(start <= line <= end for start, end, _ in bindings):
                continue
            risks.append(
                (var, first_line, line, min(item[2] for item in bindings))
            )
            break
    return risks


def check_variable_scoping(code: str, fname: str = "main.py") -> list[str]:
    """Detect common variable scoping bugs in experiment code.

    Catches the pattern where a variable is defined inside an if-branch
    but used outside that branch (UnboundLocalError at runtime).
    """
    warnings: list[str] = []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return warnings

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for var, assign_line, use_line, _ in _conditional_scoping_risks(node):
            warnings.append(
                f"[{fname}:{assign_line}] Variable '{var}' is assigned "
                f"only inside an if-branch but used at line "
                f"{use_line} — will cause UnboundLocalError "
                "if the branch is not taken"
            )

    return warnings


def _parameter_reset_statements(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.Assign]:
    """P-344: direct-body ``Param = None`` statements that clobber a parameter."""
    parameters = _function_parameters(fn_node)
    resets: list[ast.Assign] = []
    for stmt in fn_node.body:
        if not isinstance(stmt, ast.Assign):
            continue
        if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
            continue
        name = stmt.targets[0].id
        if name not in parameters:
            continue
        if not isinstance(stmt.value, ast.Constant) or stmt.value.value is not None:
            continue
        resets.append(stmt)
    return resets


def check_parameter_resets(code: str, fname: str = "main.py") -> list[str]:
    """P-344: flag a parameter overwritten with ``None`` inside its function.

    ``def f(X=None, **kwargs): X = None; ... kwargs.get("X")`` discards the
    caller's value: a keyword argument binds to the parameter, never to
    ``**kwargs``, so the fallback can never see it.  The p343 scoping codemod
    inserted exactly this line because parameters were misread as unbound
    locals, turning a working monitor into an always-raising one.
    """
    warnings: list[str] = []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return warnings

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for stmt in _parameter_reset_statements(node):
            name = stmt.targets[0].id  # type: ignore[attr-defined]
            warnings.append(
                f"[{fname}:{stmt.lineno}] Parameter '{name}' is reset to None "
                "before use — the caller's value is always discarded "
                "(parameter_reset_none)"
            )

    return warnings


def fix_parameter_resets(code: str) -> tuple[str, int]:
    """P-344: delete ``Param = None`` statements that clobber a parameter.

    Only statements that occupy their own lines are removed; a same-line
    compound statement is left to the model.  The result must still parse,
    and a function whose body would become empty is left untouched.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, 0

    lines = code.splitlines(keepends=True)
    doomed: set[int] = set()
    removed = 0
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        resets = _parameter_reset_statements(node)
        if not resets or len(resets) == len(node.body):
            continue
        for stmt in resets:
            start = stmt.lineno
            end = getattr(stmt, "end_lineno", None) or stmt.lineno
            name = stmt.targets[0].id  # type: ignore[attr-defined]
            segment = "".join(lines[start - 1 : end]).strip()
            if segment != f"{name} = None":
                continue
            doomed.update(range(start, end + 1))
            removed += 1

    if not removed:
        return code, 0

    fixed = "".join(line for i, line in enumerate(lines, 1) if i not in doomed)
    try:
        ast.parse(fixed)
    except SyntaxError:
        return code, 0
    return fixed, removed


def _is_torch_autograd_grad(call: ast.Call) -> bool:
    """True for ``torch.autograd.grad(...)``."""
    func = call.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "grad"
        and isinstance(func.value, ast.Attribute)
        and func.value.attr == "autograd"
    )


def _grad_input_nodes(call: ast.Call) -> list[ast.AST]:
    """Return the ``inputs`` argument nodes of a ``torch.autograd.grad`` call."""
    if not _is_torch_autograd_grad(call):
        return []
    if len(call.args) >= 2:
        return [call.args[1]]
    for keyword in call.keywords:
        if keyword.arg == "inputs":
            return [keyword.value]
    return []


def _call_attr_name(call: ast.Call) -> str:
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _stacked_return_positions(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> dict[int, tuple[ast.Call, int]]:
    """Map return-tuple index to ``(torch.stack(...) call, line)``."""
    positions: dict[int, tuple[ast.Call, int]] = {}
    for node in ast.walk(fn_node):
        if not isinstance(node, ast.Return) or not isinstance(node.value, ast.Tuple):
            continue
        for index, element in enumerate(node.value.elts):
            if not isinstance(element, ast.Call):
                continue
            func = element.func
            if not (isinstance(func, ast.Attribute) and func.attr == "stack"):
                continue
            positions.setdefault(index, (element, element.lineno))
    return positions


def _adjoint_grad_risks(code: str) -> list[tuple[str, int, int]]:
    """Return ``(name, stack_line, grad_line)`` risks.

    p344's ``models.py`` returned ``torch.stack(hs, dim=1)`` from ``_run`` and
    then asked ``torch.autograd.grad(loss, h)``.  The stack is a new node that
    the loss never consumed (the loss used the per-step tensors), so autograd
    reports the input as unused.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []

    functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef | None] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # An ambiguous duplicate name is left to the model.
            functions[node.name] = None if node.name in functions else node

    risks: list[tuple[str, int, int]] = []
    seen: set[tuple[str, int, int]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        fn_node = functions.get(_call_attr_name(node.value))
        if fn_node is None:
            continue
        stacked = _stacked_return_positions(fn_node)
        if not stacked:
            continue
        bound: dict[str, int] = {}
        for target in node.targets:
            if not isinstance(target, (ast.Tuple, ast.List)):
                continue
            for index, element in enumerate(target.elts):
                if index in stacked and isinstance(element, ast.Name):
                    bound[element.id] = stacked[index][1]
        if not bound:
            continue
        for grad in ast.walk(tree):
            if not isinstance(grad, ast.Call):
                continue
            for input_node in _grad_input_nodes(grad):
                candidates = (
                    list(input_node.elts)
                    if isinstance(input_node, (ast.Tuple, ast.List))
                    else [input_node]
                )
                for candidate in candidates:
                    if not isinstance(candidate, ast.Name):
                        continue
                    stack_line = bound.get(candidate.id)
                    if stack_line is None:
                        continue
                    key = (candidate.id, stack_line, grad.lineno)
                    if key in seen:
                        continue
                    seen.add(key)
                    risks.append(key)
    return risks


def check_adjoint_grad_stacked_input(
    code: str, fname: str = "models.py",
) -> list[str]:
    """P-345: flag ``autograd.grad`` on a stacked copy that loss never used."""
    warnings: list[str] = []
    for name, stack_line, grad_line in _adjoint_grad_risks(code):
        warnings.append(
            f"[{fname}:{grad_line}] autograd.grad differentiates '{name}', which "
            f"is a torch.stack copy returned at line {stack_line} "
            "(adjoint_grad_stacked_input). The loss uses the per-step tensors, "
            "so this copy is not on its graph path. Recompute the predictions "
            "from the stacked hidden state (for example "
            "`pred = self.out(h).squeeze(-1)`) or differentiate a tensor the "
            "loss directly uses; `allow_unused=True` is not a fix."
        )
    return warnings


def _extract_assign_targets(node: ast.AST) -> list[str]:
    """Extract variable names from assignment targets."""
    names: list[str] = []
    if isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name):
                names.append(target.id)
    elif isinstance(node, ast.AugAssign):
        if isinstance(node.target, ast.Name):
            names.append(node.target.id)
    elif isinstance(node, ast.AnnAssign):
        if isinstance(node.target, ast.Name):
            names.append(node.target.id)
    return names


def auto_fix_unbound_locals(code: str) -> tuple[str, int]:
    """Programmatically fix UnboundLocalError patterns.

    For each variable assigned only inside an if-branch but used later,
    insert ``var = None`` before the if-statement.

    Returns (fixed_code, num_fixes).
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, 0

    lines = code.splitlines(keepends=True)
    insertions: dict[int, list[str]] = {}  # lineno -> lines to insert before

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for var, _assign_line, _use_line, if_line in _conditional_scoping_risks(node):
            # Determine indentation of the controlling if-statement
            if if_line <= len(lines):
                if_text = lines[if_line - 1]
                indent = if_text[: len(if_text) - len(if_text.lstrip())]
            else:
                indent = "    "
            insertions.setdefault(if_line, [])
            fix_line = f"{indent}{var} = None\n"
            if fix_line not in insertions[if_line]:
                insertions[if_line].append(fix_line)

    if not insertions:
        return code, 0

    # Apply insertions in reverse line order to keep line numbers stable
    num_fixes = sum(len(v) for v in insertions.values())
    for lineno in sorted(insertions, reverse=True):
        idx = lineno - 1
        for fix_line in reversed(insertions[lineno]):
            lines.insert(idx, fix_line)

    return "".join(lines), num_fixes


def check_api_correctness(code: str, fname: str = "main.py") -> list[str]:
    """Detect common API misuse patterns.

    Catches:
    - np.erf() (should be scipy.special.erf)
    - nn.Linear/nn.Conv2d inside forward() (unregistered module)
    - random.seed() without numpy.random.seed() (incomplete seeding)
    - NumPy 2.0 removed APIs (.ptp(), np.bool, etc.)
    """
    import re as _re

    warnings: list[str] = []

    lines = code.splitlines()
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue

        # np.erf doesn't exist
        if _re.search(r"\bnp\.erf\b", stripped):
            warnings.append(
                f"[{fname}:{i}] np.erf() does not exist — use "
                f"scipy.special.erf() or math.erf() instead"
            )

        # NumPy 2.0 removed ndarray methods
        if _re.search(r"\.ptp\s*\(", stripped):
            warnings.append(
                f"[{fname}:{i}] ndarray.ptp() was removed in NumPy 2.0 — "
                f"use np.ptp(arr) or arr.max() - arr.min() instead"
            )

        # NumPy 2.0 removed type aliases
        for old_alias in ("np.bool", "np.int", "np.float", "np.complex",
                          "np.object", "np.str"):
            pattern = _re.escape(old_alias) + r"(?![_\w\d])"
            if _re.search(pattern, stripped):
                warnings.append(
                    f"[{fname}:{i}] {old_alias} was removed in NumPy 2.0 — "
                    f"use {old_alias}_ or Python builtin instead"
                )

        # np.random.RandomState with hardcoded seed in a function called multiple times
        if _re.search(r"RandomState\(\s*\d+\s*\)", stripped) and "def " not in stripped:
            warnings.append(
                f"[{fname}:{i}] Hardcoded RandomState seed inside a loop/function "
                f"may produce identical results across calls — pass seed as parameter"
            )

    # --- Import-usage mismatch detection ---
    # Detect `from X import Y` followed by `X.Y(...)` — guaranteed NameError
    import_from_map: dict[str, set[str]] = {}  # module -> {names}
    import_module_set: set[str] = set()  # modules imported with `import X`
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        m = _re.match(r"from\s+([\w.]+)\s+import\s+(.+)", stripped)
        if m:
            mod = m.group(1)
            names = {n.strip().split(" as ")[-1].strip()
                     for n in m.group(2).split(",")}
            import_from_map.setdefault(mod, set()).update(names)
        elif _re.match(r"import\s+([\w.]+)", stripped) and "from" not in stripped:
            m2 = _re.match(r"import\s+([\w.]+)", stripped)
            if m2:
                import_module_set.add(m2.group(1).split(".")[0])

    # Now scan for qualified calls to modules that were only from-imported
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        for mod, _names in import_from_map.items():
            top_mod = mod.split(".")[0]
            # Only flag if the module was NOT also imported via `import X`
            if top_mod in import_module_set:
                continue
            # Check for `module.name(...)` usage when `name` was from-imported
            for name in _names:
                pattern = _re.escape(f"{mod}.{name}") + r"\s*\("
                if _re.search(pattern, stripped):
                    warnings.append(
                        f"[{fname}:{i}] Import-usage mismatch: '{name}' was imported "
                        f"via `from {mod} import {name}` but called as `{mod}.{name}()` "
                        f"— this will raise NameError. Use `{name}()` directly."
                    )

    return warnings


def check_undefined_calls(code: str, fname: str = "main.py") -> list[str]:
    """Detect calls to undefined functions/names in experiment code.

    Catches the pattern where a function is called but never defined or imported,
    which would cause NameError at runtime.
    """
    warnings: list[str] = []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return warnings

    # Common builtins that are always available
    builtins = {
        "print", "len", "range", "enumerate", "zip", "map", "filter", "sorted",
        "list", "dict", "set", "tuple", "str", "int", "float", "bool", "bytes",
        "type", "isinstance", "issubclass", "hasattr", "getattr", "setattr",
        "delattr", "callable", "iter", "next", "reversed", "slice", "super",
        "property", "staticmethod", "classmethod", "abs", "all", "any", "bin",
        "chr", "ord", "hex", "oct", "pow", "round", "sum", "min", "max", "open",
        "input", "repr", "hash", "id", "dir", "vars", "globals", "locals",
        "format", "ascii", "object", "Exception", "ValueError", "TypeError",
        "KeyError", "IndexError", "AttributeError", "RuntimeError", "StopIteration",
        "NotImplementedError", "AssertionError", "ImportError", "FileNotFoundError",
        "OSError", "IOError", "ZeroDivisionError", "OverflowError", "MemoryError",
        "RecursionError", "SystemExit", "KeyboardInterrupt", "GeneratorExit",
        "BaseException", "Warning", "DeprecationWarning", "UserWarning",
        "FutureWarning", "PendingDeprecationWarning", "SyntaxWarning",
        "RuntimeWarning", "ResourceWarning", "BytesWarning", "UnicodeWarning",
        "breakpoint", "memoryview", "bytearray", "frozenset", "complex",
        "divmod", "eval", "exec", "compile", "__import__", "help", "exit", "quit",
    }

    # Collect all defined names in the module
    defined_names: set[str] = set()

    for node in ast.walk(tree):
        # Function definitions
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defined_names.add(node.name)
        # Class definitions
        elif isinstance(node, ast.ClassDef):
            defined_names.add(node.name)
        # Imports
        elif isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname if alias.asname else alias.name.split(".")[0]
                defined_names.add(name)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                name = alias.asname if alias.asname else alias.name
                if name != "*":
                    defined_names.add(name)
        # Assignments (including comprehensions)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    defined_names.add(target.id)
                elif isinstance(target, ast.Tuple):
                    for elt in target.elts:
                        if isinstance(elt, ast.Name):
                            defined_names.add(elt.id)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name):
                defined_names.add(node.target.id)
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name):
                defined_names.add(node.target.id)
        # For loop targets
        elif isinstance(node, ast.For):
            if isinstance(node.target, ast.Name):
                defined_names.add(node.target.id)
            elif isinstance(node.target, ast.Tuple):
                for elt in node.target.elts:
                    if isinstance(elt, ast.Name):
                        defined_names.add(elt.id)
        # With statement targets
        elif isinstance(node, ast.With):
            for item in node.items:
                if item.optional_vars and isinstance(item.optional_vars, ast.Name):
                    defined_names.add(item.optional_vars.id)
        # Exception handlers
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                defined_names.add(node.name)
        # Named expressions (walrus operator)
        elif isinstance(node, ast.NamedExpr):
            if isinstance(node.target, ast.Name):
                defined_names.add(node.target.id)

    # Also collect function parameters
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for arg in node.args.args:
                defined_names.add(arg.arg)
            for arg in node.args.posonlyargs:
                defined_names.add(arg.arg)
            for arg in node.args.kwonlyargs:
                defined_names.add(arg.arg)
            if node.args.vararg:
                defined_names.add(node.args.vararg.arg)
            if node.args.kwarg:
                defined_names.add(node.args.kwarg.arg)

    # Now find all function calls to bare names (not attributes like obj.method())
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            # Only check bare name calls, not attribute calls (obj.method())
            if isinstance(node.func, ast.Name):
                call_name = node.func.id
                if (
                    call_name not in defined_names
                    and call_name not in builtins
                ):
                    warnings.append(
                        f"[{fname}:{node.lineno}] Call to undefined function "
                        f"'{call_name}()' — this will raise NameError at runtime. "
                        f"Either define the function or remove the call."
                    )

    return warnings


def check_filename_collisions(
    files: dict[str, str], declared_files: set[str] | None = None,
) -> list[str]:
    """BUG-202: Detect local .py filenames that shadow pip/stdlib packages.

    The LLM commonly generates ``config.py``, ``models.py``, etc. which get
    shadowed by pip-installed packages (e.g. ``pip install config``).  The
    result is an import crash at runtime.

    P-297: a blueprint-declared filename cannot be renamed — the pipeline
    rejects undeclared files and the other modules import the declared name,
    so following the rename advice lands a half-applied import change.  Those
    files are skipped here; only undeclared stragglers keep the warning.
    """
    # Filenames (without .py) that are known to collide with pip/stdlib packages.
    _SHADOW_RISK: set[str] = {
        # pip packages frequently installed as transitive deps
        "config", "test", "tests", "types", "typing_extensions",
        # stdlib modules the LLM might accidentally shadow
        "io", "logging", "json", "time", "random", "copy", "math",
        "os", "sys", "collections", "functools", "abc", "re",
        "statistics", "signal", "pickle", "itertools",
        "string", "tokenize", "token", "email", "calendar",
        "numbers", "operator", "queue", "code", "profile",
    }
    declared = set(declared_files or ())
    warnings: list[str] = []
    for fname in files:
        if fname in declared:
            continue
        stem = fname.removesuffix(".py") if fname.endswith(".py") else None
        if stem and stem in _SHADOW_RISK:
            warnings.append(
                f"[{fname}] Filename shadows stdlib/pip package '{stem}'. "
                f"Rename to e.g. '{stem}_config.py' or 'experiment_{stem}.py' "
                f"to avoid import collisions at runtime."
            )
    return warnings


def deep_validate_files(
    files: dict[str, str],
    declared_files: set[str] | None = None,
) -> list[str]:
    """Run all deep quality checks across all experiment files.

    ``declared_files`` are blueprint-mandated names; filename-collision advice
    is suppressed for them (P-297).  Returns a list of warning strings.
    """
    warnings: list[str] = []
    warnings.extend(check_class_quality(files))
    warnings.extend(check_filename_collisions(files, declared_files))
    for fname, code in files.items():
        if not fname.endswith(".py"):
            continue
        warnings.extend(check_variable_scoping(code, fname))
        warnings.extend(check_parameter_resets(code, fname))
        warnings.extend(check_adjoint_grad_stacked_input(code, fname))
        warnings.extend(check_api_correctness(code, fname))
        warnings.extend(check_undefined_calls(code, fname))
    return warnings
