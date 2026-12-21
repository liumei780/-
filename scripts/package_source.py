#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成源码交付包。

打包规则（与 tests/check-guards.py 共用校验）：
- 排除整个 backups/ 目录、日志/数据/构建缓存/临时文件、原始 CSV/ZIP；
- 排除实际环境配置 .env、.env.*（仅保留明确允许的脱敏示例）；
- 保留正式迁移 db/migrations/ 与必要交付文件；
- 打包后重新打开压缩包验包，确认没有备份/实际环境配置并包含关键文件。
支持 `--check` 只打印清单与校验结果，不写压缩包。
"""
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "daily-shop-source.zip"
EXCLUDE_DIRS = {
    "backups", "backend/target", "frontend/node_modules", "frontend/dist",
    "tools/node_modules", "tools/bin", "logs", ".git", "data/raw",
    "__pycache__", ".pytest_cache", "node_modules", "target", "dist",
}
EXCLUDE_DIR_PARTS = {"__pycache__", ".pytest_cache", "backups", "node_modules"}
EXCLUDE_SUFFIXES = {".csv", ".zip", ".7z", ".log", ".pyc", ".pyo", ".bak", ".dump", ".tmp"}
ALLOWED_ENV_FILES = {".env.example", ".env.lab.example", ".env.demo.example"}
EXCLUDE_FILES = {
    ".env", "daily-shop-source.zip", ".daily-shop-package.tmp",
    "backend.pid", "frontend.pid",
}
REQUIRED_FILES = (
    ".env.example", ".env.lab.example", ".env.demo.example",
    "scripts/lab_guard.py", "scripts/package_source.py",
    "scripts/generate_shop_history.py", "scripts/generate_demo_orders.py",
    "db/migrations/V001__schema.sql", "db/migrations/V009__local_history_batches.sql",
    "db/migrations/V010__legacy_map_and_assistant_reads.sql",
    "scripts/migrate_legacy_order.py", "scripts/experiments_v3.py",
    "tests/check_guard.py", "tests/check_cart.cjs", "tests/fixtures/request_hash_vectors.json",
)


def is_excluded_env(name: str) -> bool:
    if not name.startswith(".env"):
        return False
    return name not in ALLOWED_ENV_FILES


def included(path: Path) -> bool:
    try:
        rel = path.relative_to(ROOT).as_posix()
    except ValueError:
        return False
    if rel in EXCLUDE_FILES:
        return False
    if path.name in EXCLUDE_FILES or path.name == ".daily-shop-package.tmp":
        return False
    parts = set(rel.split("/"))
    if parts & EXCLUDE_DIR_PARTS:
        return False
    if any(rel == d or rel.startswith(d + "/") for d in EXCLUDE_DIRS):
        return False
    if is_excluded_env(path.name):
        return False
    if path.name.startswith(("mysql-bin.", "full-backup", "ibdata", "ib_logfile")):
        return False
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    return True


def collect() -> list[tuple[Path, str]]:
    items: list[tuple[Path, str]] = []
    for root, dirs, files in os.walk(ROOT):
        root_path = Path(root)
        dirs[:] = [d for d in dirs if included(root_path / d)]
        for name in sorted(files):
            path = root_path / name
            if included(path):
                items.append((path, path.relative_to(ROOT).as_posix()))
    raw_readme = ROOT / "data/raw/README.md"
    if raw_readme.exists():
        # 原始目录只保留说明（data/raw 其他文件均被目录规则排除）
        items = [x for x in items if x[1] != "data/raw/README.md"]
        items.append((raw_readme, "data/raw/README.md"))
    return items


def verify_manifest(items: list[tuple[Path, str]]) -> None:
    rels = {rel for _, rel in items}
    bad = []
    for rel in rels:
        name = rel.rsplit("/", 1)[-1]
        if rel.startswith("backups/") or "/backups/" in rel:
            bad.append(rel)
        if is_excluded_env(name) or name in EXCLUDE_FILES:
            bad.append(rel)
        if any(part in EXCLUDE_DIR_PARTS for part in rel.split("/")[:-1]):
            bad.append(rel)
    if bad:
        raise RuntimeError(f"manifest contains excluded files: {bad[:10]}")
    missing = [rel for rel in REQUIRED_FILES if rel not in rels]
    if missing:
        raise RuntimeError(f"manifest missing required files: {missing}")
    print(f"manifest ok: {len(items)} files; backups=0; actual env=0; allowed env={sorted(r for r in rels if r.rsplit('/',1)[-1] in ALLOWED_ENV_FILES)}")


def verify_archive(out: Path) -> None:
    with zipfile.ZipFile(out) as z:
        if z.testzip() is not None:
            raise RuntimeError("ZIP integrity check failed")
        names = set(z.namelist())
        bad = [n for n in names if n.startswith("backups/") or "/backups/" in n
               or is_excluded_env(n.rsplit("/", 1)[-1])]
        if bad:
            raise RuntimeError(f"archive contains excluded files: {bad[:10]}")
        missing = [rel for rel in REQUIRED_FILES if rel not in names]
        if missing:
            raise RuntimeError(f"archive missing required files: {missing}")
        for rel in ("db/migrations/V001__schema.sql", ".env.demo.example"):
            if "\u0000" in z.read(rel).decode("utf-8", "ignore"):
                raise RuntimeError(f"unexpected binary content in {rel}")
    print(f"archive verified: {len(names)} files, no backups or actual env files")


def main():
    check_only = "--check" in sys.argv[1:]
    items = collect()
    verify_manifest(items)
    if check_only:
        for _, rel in items:
            print(rel)
        return
    pending = ROOT / ".daily-shop-package.tmp"
    if pending.exists():
        pending.unlink()
    with zipfile.ZipFile(pending, "w", zipfile.ZIP_DEFLATED) as z:
        for path, rel in items:
            z.write(path, rel)
    verify_archive(pending)
    pending.replace(OUT)
    verify_archive(OUT)
    print(f"packaged {len(items)} files -> {OUT} ({OUT.stat().st_size / 1024 / 1024:.2f} MB)")
    print("excluded: backups/, actual .env*, data/raw/*.csv, *.zip, node_modules, target, dist, logs, temp files")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
