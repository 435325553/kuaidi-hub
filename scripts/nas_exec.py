# -*- coding: utf-8 -*-
"""在飞牛 NAS 上执行命令（paramiko）。

用法:
  python scripts/nas_exec.py "docker ps -a"
  python scripts/nas_exec.py --sudo "docker ps -a"
密码通过环境变量 NAS_PASS 传入，不落文件。
"""
import os
import sys

import paramiko

HOST = os.environ.get("NAS_HOST", "")
USER = os.environ.get("NAS_USER", "")
PASS = os.environ.get("NAS_PASS", "")


def run(cmd: str, use_sudo: bool = False) -> tuple[int, str, str]:
    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cli.connect(HOST, username=USER, password=PASS, timeout=15, banner_timeout=20)
    try:
        if use_sudo:
            cmd = f"echo '{PASS}' | sudo -S bash -lc {sh_quote(cmd)}"
        stdin, stdout, stderr = cli.exec_command(cmd, timeout=1800)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        code = stdout.channel.recv_exit_status()
        return code, out, err
    finally:
        cli.close()


def sh_quote(s: str) -> str:
    return "'" + s.replace("'", "'\"'\"'") + "'"


if __name__ == "__main__":
    args = sys.argv[1:]
    sudo = False
    if args and args[0] == "--sudo":
        sudo = True
        args = args[1:]
    code, out, err = run(" ".join(args), use_sudo=sudo)
    print(out, end="")
    if err.strip():
        print("[stderr]", err, end="", file=sys.stderr)
    sys.exit(code)
