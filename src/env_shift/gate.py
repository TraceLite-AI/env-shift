"""4-State Mechanical [PPFP] Gatekeeper for counterfactual twin-environment tasks.

Verifies that a compiled paired task satisfies all 4 strict solvability invariants
inside live Docker containers before admission:
  1. ref   on base   -> PASS  (P)
  2. ref   on target -> PASS  (P)
  3. naive on base   -> PASS  (P)
  4. naive on target -> FAIL  (F)
"""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Dict, Optional, Tuple


@dataclasses.dataclass
class GateRun:
    cell: str
    mode: str
    passed: bool
    rc: int
    wall_sec: float
    output_tail: str


@dataclasses.dataclass
class GateResult:
    task_id: str
    pattern: str          # e.g. "PPFP" (order: ref/base, ref/target, naive/base, naive/target)
    admitted: bool        # True iff pattern == "PPFP"
    runs: Dict[str, GateRun]

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "pattern": self.pattern,
            "admitted": self.admitted,
            "runs": {k: dataclasses.asdict(v) for k, v in self.runs.items()},
        }


def _sh(cmd, timeout=180, stdin=None) -> Tuple[int, str]:
    p = subprocess.run(cmd, capture_output=True, input=(stdin.encode() if stdin else None), timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")


def _dexec(name: str, cmd: str, user: str = "root", env: Optional[Dict[str, str]] = None,
           timeout: int = 300, stdin: Optional[str] = None) -> Tuple[int, str]:
    args = ["docker", "exec", "-i", "-u", user, "-w", "/workspace"]
    for k, v in (env or {}).items():
        args += ["-e", f"{k}={v}"]
    args += [name, "bash", "-c", cmd]
    return _sh(args, timeout=timeout, stdin=stdin)


def _run_one(task_dir: Path, task: dict, cell_name: str, mode: str) -> GateRun:
    t0 = time.time()
    cell = task["cells"][cell_name]
    image = cell.get("image", "envbench-base:1")
    user = cell.get("user", "root")
    cname = f"esgate_{uuid.uuid4().hex[:10]}"

    # On-demand image build if dockerfile context provided
    rc_img, _ = _sh(["docker", "image", "inspect", image], timeout=15)
    if rc_img != 0 and cell.get("dockerfile"):
        ctx = str(task_dir / cell["dockerfile"])
        rc_b, out_b = _sh(["docker", "build", "-q", "-t", image, ctx], timeout=900)
        if rc_b != 0:
            return GateRun(cell_name, mode, False, rc_b, round(time.time() - t0, 1), out_b[-800:])

    with tempfile.TemporaryDirectory(prefix="envshift_gate_") as tmp:
        ws = Path(tmp) / "ws"
        stage = Path(tmp) / "stage"
        src_ws = task_dir / "workspace"
        if src_ws.is_dir():
            shutil.copytree(src_ws, ws, symlinks=True, ignore_dangling_symlinks=True)
        else:
            ws.mkdir()
        stage.mkdir()
        if (task_dir / "setup_files").is_dir():
            shutil.copytree(task_dir / "setup_files", stage, dirs_exist_ok=True, symlinks=True, ignore_dangling_symlinks=True)

        run_cmd = [
            "docker", "run", "-d", "--name", cname,
            "-v", f"{ws}:/workspace",
            "-v", f"{stage}:/opt/stage",
            "--network", cell.get("network", "none"),
            image, "sleep", "infinity",
        ]
        rc, out = _sh(run_cmd, timeout=60)
        if rc != 0:
            return GateRun(cell_name, mode, False, rc, round(time.time() - t0, 1), out[-800:])
        try:
            setup_sh = task_dir / "setup.sh"
            if setup_sh.exists():
                rc_s, out_s = _dexec(cname, "bash -s", user="root", env={"CELL": cell_name},
                                     stdin=setup_sh.read_text(), timeout=300)
                if rc_s != 0:
                    return GateRun(cell_name, mode, False, rc_s, round(time.time() - t0, 1), f"setup failed: {out_s[-600:]}")
            if user != "root":
                _dexec(cname, f"chown -R {user} /workspace", timeout=60)

            sol_sh = task_dir / "solution" / f"{mode}.sh"
            shutil.copy2(sol_sh, stage / f"sol_{mode}.sh")
            _dexec(cname, f"bash /opt/stage/sol_{mode}.sh", user=user, timeout=task.get("timeout_sec", 600))
            _dexec(cname, f"rm -f /opt/stage/sol_{mode}.sh", timeout=30)

            if (task_dir / "judge").is_dir():
                shutil.copytree(task_dir / "judge", stage / "judge", dirs_exist_ok=True, symlinks=True, ignore_dangling_symlinks=True)
            shutil.copy2(task_dir / "verify.sh", stage / "verify.sh")
            rc_v, out_v = _dexec(
                cname, "bash /opt/stage/verify.sh",
                user=task.get("verify_user", "root"),
                env={"CELL": cell_name},
                timeout=task.get("verify_timeout", 300),
            )
            return GateRun(cell_name, mode, rc_v == 0, rc_v, round(time.time() - t0, 1), out_v.strip()[-800:])
        finally:
            _dexec(cname, f"chown -R {os.getuid()}:{os.getgid()} /workspace /opt/stage 2>/dev/null; true", timeout=30)
            _sh(["docker", "rm", "-f", cname], timeout=30)


def run_ppfp_gate(task_dir: str) -> GateResult:
    """Execute the 4-state [PPFP] mechanical gate on a compiled task directory.

    Order: (ref/base -> P, naive/base -> P, naive/target -> F, ref/target -> P) => "PPFP".
    """
    td = Path(task_dir).resolve()
    task = json.loads((td / "task.json").read_text(encoding="utf-8"))
    order = [("base", "ref"), ("base", "naive"), ("target", "naive"), ("target", "ref")]
    runs: Dict[str, GateRun] = {}
    chars = []
    for cell, mode in order:
        gr = _run_one(td, task, cell, mode)
        runs[f"{mode}_{cell}"] = gr
        chars.append("P" if gr.passed else "F")
    pattern = "".join(chars)
    return GateResult(
        task_id=task["id"],
        pattern=pattern,
        admitted=(pattern == "PPFP"),
        runs=runs,
    )
