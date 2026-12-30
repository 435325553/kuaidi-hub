# -*- coding: utf-8 -*-
"""把 kuaidi-hub 部署所需文件上传到飞牛 NAS（SFTP）。

只传构建必需文件：Dockerfile / backend/app / backend/requirements.txt / frontend 源码。
排除 .venv、node_modules、__pycache__、data、docs、scripts。
"""
import os
import stat
import sys
from pathlib import Path

import paramiko

HOST = os.environ.get("NAS_HOST", "")
USER = os.environ.get("NAS_USER", "")
PASS = os.environ.get("NAS_PASS", "")
REMOTE_ROOT = os.environ.get("NAS_REMOTE_ROOT", "/opt/kuaidi-hub")

ROOT = Path(__file__).resolve().parent.parent

# (本地相对路径, 远端相对路径) 或 目录
INCLUDE_DIRS = ["backend/app", "frontend/src"]
INCLUDE_FILES = [
    "Dockerfile",
    "backend/requirements.txt",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/index.html",
    "frontend/vite.config.ts",
    "frontend/tsconfig.json",
]
SKIP_PARTS = {"__pycache__", ".pytest_cache", "node_modules", ".venv", "data", "dist"}


def ensure_dir(sftp, path: str) -> None:
    parts = path.strip("/").split("/")
    cur = ""
    for p in parts:
        cur += "/" + p
        try:
            sftp.stat(cur)
        except FileNotFoundError:
            sftp.mkdir(cur)


def upload_file(sftp, local: Path, remote: str) -> None:
    ensure_dir(sftp, os.path.dirname(remote))
    sftp.put(str(local), remote)
    print("  ↑", remote)


def prune_stale(sftp, remote_root: str, local_rels: set[str]) -> None:
    """删除远端已不存在于本地的旧文件（例如已删除的页面组件），否则 docker build 会编译到残留文件。"""
    for d in INCLUDE_DIRS:
        stack = [f"{remote_root}/{d}"]
        while stack:
            remote_dir = stack.pop()
            try:
                entries = sftp.listdir_attr(remote_dir)
            except FileNotFoundError:
                continue
            for e in entries:
                full = f"{remote_dir}/{e.filename}"
                if stat.S_ISDIR(e.st_mode):
                    if e.filename not in SKIP_PARTS:
                        stack.append(full)
                    continue
                rel = full[len(remote_root) + 1:]
                if rel not in local_rels:
                    sftp.remove(full)
                    print("  ✗ removed stale", rel)


def main() -> int:
    transport = paramiko.Transport((HOST, 22))
    transport.connect(username=USER, password=PASS)
    sftp = paramiko.SFTPClient.from_transport(transport)
    try:
        ensure_dir(sftp, REMOTE_ROOT)
        for rel in INCLUDE_FILES:
            lp = ROOT / rel
            if lp.is_file():
                upload_file(sftp, lp, f"{REMOTE_ROOT}/{rel}")
        local_rels: set[str] = set()
        for d in INCLUDE_DIRS:
            base = ROOT / d
            for lp in sorted(base.rglob("*")):
                if not lp.is_file():
                    continue
                if SKIP_PARTS & set(lp.relative_to(ROOT).parts):
                    continue
                rel = lp.relative_to(ROOT).as_posix()
                local_rels.add(rel)
                upload_file(sftp, lp, f"{REMOTE_ROOT}/{rel}")
        prune_stale(sftp, REMOTE_ROOT, local_rels)
    finally:
        sftp.close()
        transport.close()
    print("upload done ->", REMOTE_ROOT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
