"""Deterministic AST scanner for the code-index skill.

Scans Python source and test directories (excluding caches, virtualenvs,
build artifacts, and sensitive config directories) and outputs package-level
counts, module symbols, and internal dependency edges in Markdown or JSON.
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from dataclasses import asdict, dataclass
import json
from pathlib import Path

EXCLUDED_DIRS = {
    ".venv",
    "venv",
    "build",
    "dist",
    "__pycache__",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".phase0",
    ".claude",
    "node_modules",
}


@dataclass
class ModuleInfo:
    """Extracted metadata for a single Python source module."""

    path: str
    package: str
    lines: int
    docstring: str
    classes: list[str]
    functions: list[str]
    internal_deps: list[str]


def _is_excluded(path: Path) -> bool:
    for part in path.parts:
        if part in EXCLUDED_DIRS or part.endswith(".egg-info"):
            return True
    name = path.name
    return name == ".env" or name.startswith(".env.")


def _format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = [arg.arg for arg in node.args.posonlyargs]
    args.extend(arg.arg for arg in node.args.args if arg.arg not in {"self", "cls"})
    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")
    args.extend(arg.arg for arg in node.args.kwonlyargs)
    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")
    prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
    return f"{prefix}{node.name}({', '.join(args)})"


def _extract_internal_deps(tree: ast.AST, root_pkg: str, current_pkg: str) -> list[str]:
    deps: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == root_pkg or alias.name.startswith(f"{root_pkg}."):
                    deps.add(alias.name.removeprefix(f"{root_pkg}."))
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                if node.module:
                    deps.add(f"{current_pkg}.{node.module}" if current_pkg != "(root)" else node.module)
                else:
                    deps.add(current_pkg)
            elif node.module and (
                node.module == root_pkg or node.module.startswith(f"{root_pkg}.")
            ):
                deps.add(node.module.removeprefix(f"{root_pkg}."))
    return sorted(deps)


def scan_module(file_path: Path, src_root: Path, root_pkg: str) -> ModuleInfo:
    """Parse a Python file with AST and return its structural summary."""
    source = file_path.read_text(encoding="utf-8")
    lines = len(source.splitlines())
    rel_path = file_path.relative_to(src_root).as_posix()
    parts = Path(rel_path).parts
    package = f"{parts[0]}/" if len(parts) > 1 else "(root)"

    tree = ast.parse(source, filename=str(file_path))
    raw_doc = ast.get_docstring(tree) or ""
    first_doc_line = raw_doc.splitlines()[0].strip() if raw_doc else ""

    classes: list[str] = []
    functions: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            classes.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            functions.append(_format_signature(node))

    internal_deps = _extract_internal_deps(tree, root_pkg, parts[0] if len(parts) > 1 else "(root)")
    return ModuleInfo(
        path=rel_path,
        package=package,
        lines=lines,
        docstring=first_doc_line,
        classes=classes,
        functions=functions,
        internal_deps=internal_deps,
    )


def scan_repository(project_root: Path, src_rel: str, tests_rel: str) -> dict:
    """Scan source and test directories under project_root."""
    src_root = (project_root / src_rel).resolve()
    if not src_root.exists():
        raise FileNotFoundError(f"Source directory not found: {src_root}")

    root_pkg = src_root.name
    modules: list[ModuleInfo] = []
    for py_file in sorted(src_root.rglob("*.py")):
        if _is_excluded(py_file.relative_to(project_root)):
            continue
        modules.append(scan_module(py_file, src_root, root_pkg))

    tests_root = (project_root / tests_rel).resolve()
    test_files: list[str] = []
    if tests_root.exists():
        for test_file in sorted(tests_root.rglob("test_*.py")):
            if not _is_excluded(test_file.relative_to(project_root)):
                test_files.append(test_file.relative_to(project_root).as_posix())

    pkg_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"files": 0, "lines": 0})
    pkg_edges: set[tuple[str, str]] = set()
    for mod in modules:
        pkg_stats[mod.package]["files"] += 1
        pkg_stats[mod.package]["lines"] += mod.lines
        src_pkg = mod.package.rstrip("/")
        for dep in mod.internal_deps:
            dst_pkg = dep.split(".")[0]
            if dst_pkg != src_pkg and dst_pkg != root_pkg:
                pkg_edges.add((mod.package, f"{dst_pkg}/" if dst_pkg != "(root)" else "(root)"))

    return {
        "src_root": src_rel,
        "total_source_files": len(modules),
        "total_source_lines": sum(m.lines for m in modules),
        "total_test_files": len(test_files),
        "packages": dict(sorted(pkg_stats.items())),
        "package_edges": sorted([list(edge) for edge in pkg_edges]),
        "modules": [asdict(m) for m in modules],
    }


def render_markdown(report: dict) -> str:
    """Format scan results as a concise Markdown report."""
    lines = [
        "# Codebase Scan Report",
        "",
        f"- Source root: `{report['src_root']}`",
        f"- Source files: **{report['total_source_files']}** ({report['total_source_lines']} lines)",
        f"- Test files (`test_*.py`): **{report['total_test_files']}**",
        f"- Packages: **{len(report['packages'])}**",
        f"- Package dependency edges: **{len(report['package_edges'])}**",
        "",
        "## Package Summary",
        "",
        "| Package | Files | Lines |",
        "| --- | ---: | ---: |",
    ]
    for pkg, stats in report["packages"].items():
        lines.append(f"| `{pkg}` | {stats['files']} | {stats['lines']} |")

    lines.extend(
        [
            "",
            "## Module Details",
            "",
            "| File | Lines | Classes | Public Functions | Internal Deps |",
            "| --- | ---: | --- | --- | --- |",
        ]
    )
    for mod in report["modules"]:
        cls_str = ", ".join(f"`{c}`" for c in mod["classes"]) or "-"
        fn_str = ", ".join(f"`{f}`" for f in mod["functions"][:6])
        if len(mod["functions"]) > 6:
            fn_str += f" (+{len(mod['functions']) - 6})"
        fn_str = fn_str or "-"
        dep_str = ", ".join(f"`{d}`" for d in mod["internal_deps"][:6])
        if len(mod["internal_deps"]) > 6:
            dep_str += f" (+{len(mod['internal_deps']) - 6})"
        dep_str = dep_str or "-"
        lines.append(f"| `{mod['path']}` | {mod['lines']} | {cls_str} | {fn_str} | {dep_str} |")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan Python codebase for code-index skill.")
    parser.add_argument("--root", default=".", help="Project root directory (default: .)")
    parser.add_argument("--src", default="src/baidu_automation", help="Relative source directory")
    parser.add_argument("--tests", default="tests", help="Relative tests directory")
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    args = parser.parse_args()

    report = scan_repository(Path(args.root).resolve(), args.src, args.tests)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
