"""SSH/rsync access to the feed folder on SiteGround.

Configuration comes from the environment (GitHub secrets in CI):
  SG_HOST, SG_PORT, SG_USER, SG_PATH  - server and feed folder
  SG_KEY_FILE                         - path to the private key (written by the workflow)
  SG_KNOWN_HOSTS_FILE                 - pinned host keys
Every remote path is relative to SG_PATH; nothing outside it is touched.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import shlex
import subprocess
from pathlib import Path

SAFE_REL = re.compile(r"^(?!/)(?!.*\.\.)[A-Za-z0-9._/-]+$")


class RemoteError(RuntimeError):
    pass


class Remote:
    def __init__(self, host: str, port: str, user: str, path: str, key_file: str, known_hosts: str):
        if not path.startswith("/home/") or not path.rstrip("/").endswith("/public_html/feed"):
            raise RemoteError(f"SG_PATH must be an absolute /home/.../public_html/feed path, got: {path}")
        self.host, self.port, self.user = host, str(port), user
        self.path = path.rstrip("/")
        self.key_file, self.known_hosts = key_file, known_hosts

    @classmethod
    def from_env(cls) -> "Remote":
        e = os.environ
        missing = [k for k in ("SG_HOST", "SG_PORT", "SG_USER", "SG_PATH", "SG_KEY_FILE", "SG_KNOWN_HOSTS_FILE")
                   if not e.get(k)]
        if missing:
            raise RemoteError(f"missing environment: {', '.join(missing)}")
        return cls(e["SG_HOST"], e["SG_PORT"], e["SG_USER"], e["SG_PATH"], e["SG_KEY_FILE"],
                   e["SG_KNOWN_HOSTS_FILE"])

    # -- plumbing ---------------------------------------------------------
    def _ssh_opts(self) -> list[str]:
        return ["-i", self.key_file, "-p", self.port,
                "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
                "-o", f"UserKnownHostsFile={self.known_hosts}", "-o", "StrictHostKeyChecking=yes",
                "-o", "ConnectTimeout=30", "-o", "ServerAliveInterval=15"]

    def _abs(self, rel: str) -> str:
        if not SAFE_REL.match(rel):
            raise RemoteError(f"unsafe remote path: {rel!r}")
        return posixpath.join(self.path, rel)

    def run(self, cmd: str, *, check: bool = True, data: bytes | None = None) -> subprocess.CompletedProcess:
        p = subprocess.run(["ssh", *self._ssh_opts(), f"{self.user}@{self.host}", cmd],
                           input=data, capture_output=True, timeout=600)
        if check and p.returncode != 0:
            raise RemoteError(f"ssh command failed ({p.returncode}): {cmd}\n{p.stderr.decode(errors='replace')}")
        return p

    # -- file operations ----------------------------------------------------
    def read(self, rel: str) -> bytes | None:
        p = self.run(f"test -f {shlex.quote(self._abs(rel))} && cat {shlex.quote(self._abs(rel))}", check=False)
        if p.returncode == 0:
            return p.stdout
        if p.returncode == 1 and not p.stderr:
            return None
        raise RemoteError(f"reading {rel} failed: {p.stderr.decode(errors='replace')}")

    def read_json(self, rel: str) -> dict | None:
        b = self.read(rel)
        return json.loads(b) if b else None

    def upload(self, local_files: list[Path], rel_dir: str) -> None:
        """rsync files into SG_PATH/rel_dir/ (created if needed)."""
        dest = self._abs(rel_dir) if rel_dir else self.path
        self.run(f"mkdir -p {shlex.quote(dest)}")
        ssh = "ssh " + " ".join(shlex.quote(o) for o in self._ssh_opts())
        cmd = ["rsync", "-t", "--chmod=F644", "--timeout=300", "-e", ssh,
               *[str(f) for f in local_files], f"{self.user}@{self.host}:{dest}/"]
        p = subprocess.run(cmd, capture_output=True, timeout=1800)
        if p.returncode != 0:
            raise RemoteError(f"rsync failed ({p.returncode}): {p.stderr.decode(errors='replace')}")

    def download(self, rel: str, local: Path) -> bool:
        b = self.read(rel)
        if b is None:
            return False
        local.write_bytes(b)
        return True

    def write_atomic(self, rel: str, data: bytes) -> None:
        """Write via a temp name, then rename, so readers never see half a file."""
        tmp = rel + ".tmp"
        parent = posixpath.dirname(self._abs(rel))
        self.run(f"mkdir -p {shlex.quote(parent)} && "
                 f"cat > {shlex.quote(self._abs(tmp))} && chmod 644 {shlex.quote(self._abs(tmp))} && "
                 f"mv -f {shlex.quote(self._abs(tmp))} {shlex.quote(self._abs(rel))}", data=data)

    # Background store interface (pipeline.composite.background): read/write by relative path
    write = write_atomic

    def copy(self, pairs: list[tuple[str, str]]) -> None:
        """Server-side copies (src, dst), each via a temp name and rename."""
        cmds = []
        for src, dst in pairs:
            s, d = shlex.quote(self._abs(src)), self._abs(dst)
            cmds.append(f"mkdir -p {shlex.quote(posixpath.dirname(d))} && cp -p {s} {shlex.quote(d + '.tmp')} && "
                        f"mv -f {shlex.quote(d + '.tmp')} {shlex.quote(d)}")
        if cmds:
            self.run(" && ".join(cmds))

    def sha256(self, rels: list[str]) -> dict[str, str]:
        out = self.run("sha256sum -- " + " ".join(shlex.quote(self._abs(r)) for r in rels)).stdout.decode()
        sums = {}
        for line in out.splitlines():
            h, p = line.split(None, 1)
            sums[posixpath.relpath(p.strip().lstrip("*"), self.path)] = h
        return sums

    def listdir(self, rel: str) -> list[str]:
        p = self.run(f"ls -1 {shlex.quote(self._abs(rel))} 2>/dev/null || true")
        return [n for n in p.stdout.decode().splitlines() if n]

    def delete(self, rels: list[str]) -> None:
        if rels:
            self.run("rm -f -- " + " ".join(shlex.quote(self._abs(r)) for r in rels))

    def flush_cache(self, domain: str) -> str:
        p = self.run(f"site-tools-client domain-all update id={shlex.quote(domain)} flush_cache=1", check=False)
        lines = (p.stdout + p.stderr).decode(errors="replace").strip().splitlines()
        return lines[-1] if lines else ""
