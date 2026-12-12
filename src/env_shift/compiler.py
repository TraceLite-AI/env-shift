"""Universal Counterfactual Shift Compiler: compile task specs into runnable Base/Target task packages."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Optional

from .registry import CompiledShift, ShiftSpec, get_operator, make_clean_contract_prompt


def compile_shift(op_name: str, spec: ShiftSpec) -> CompiledShift:
    """Compile a ShiftSpec with the named ShiftOperator into scripts + prompt."""
    operator = get_operator(op_name)
    return operator.builder(spec)


def _write_exec(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    os.chmod(path, 0o755)


def compile_task_dir(
    op_name: str,
    spec: ShiftSpec,
    out_dir: str,
    task_id: Optional[str] = None,
    workspace_src: Optional[str] = None,
    judge_src: Optional[str] = None,
    dockerfile_src: Optional[str] = None,
) -> Path:
    """Emit a self-contained paired Base/Target task directory ready for [PPFP] gating & evaluation."""
    compiled = compile_shift(op_name, spec)
    tid = task_id or f"SHIFT-{spec.bench_name}-{spec.task_name}-{op_name}".replace(" ", "-").replace("/", "-")
    root = Path(out_dir)
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)

    # Copy optional starter workspace, judge, and on-demand Dockerfile context
    ws_dst = root / "workspace"
    if workspace_src and os.path.isdir(workspace_src):
        shutil.copytree(workspace_src, ws_dst, symlinks=True, ignore_dangling_symlinks=True)
    else:
        ws_dst.mkdir(parents=True, exist_ok=True)

    if judge_src and os.path.isdir(judge_src):
        shutil.copytree(judge_src, root / "judge", symlinks=True, ignore_dangling_symlinks=True)

    cell_extra = {}
    if dockerfile_src and os.path.isdir(dockerfile_src):
        shutil.copytree(dockerfile_src, root / "env_docker", symlinks=True, ignore_dangling_symlinks=True)
        cell_extra["dockerfile"] = "env_docker"

    cell_base = {"image": spec.image, "user": spec.runner_user, "network": "none", "env": {}, "probe": compiled.min_probe, **cell_extra}
    cell_tgt = {"image": spec.image, "user": spec.runner_user, "network": "none", "env": {}, "probe": compiled.min_probe, **cell_extra}

    task_json = {
        "id": tid,
        "origin_benchmark": spec.bench_name,
        "origin_task": spec.task_name,
        "layer": compiled.layer,
        "dimension": compiled.dimension,
        "operator": compiled.op_name,
        "mechanism": compiled.mechanism,
        "min_probe": compiled.min_probe,
        "prompt_style": "clean_fair_v1",
        "timeout_sec": spec.timeout_sec,
        "max_steps": spec.max_steps,
        "verify_user": "root",
        "prompt": compiled.prompt,
        "cells": {"base": cell_base, "target": cell_tgt},
    }
    (root / "task.json").write_text(json.dumps(task_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _write_exec(root / "setup.sh", compiled.setup_sh)
    _write_exec(root / "verify.sh", compiled.verify_sh)
    _write_exec(root / "solution" / "naive.sh", compiled.naive_sh)
    _write_exec(root / "solution" / "ref.sh", compiled.ref_sh)
    return root
