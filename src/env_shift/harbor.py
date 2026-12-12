"""Export compiled Base/Target paired tasks into Harbor 0.26+ dataset task layout."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import List


def export_to_harbor(task_dir: str, out_root: str) -> List[Path]:
    """Convert a paired Base/Target task_dir into 2 Harbor tasks: `<id>-base/` and `<id>-target/`."""
    td = Path(task_dir).resolve()
    task = json.loads((td / "task.json").read_text(encoding="utf-8"))
    tid = task["id"]
    exported: List[Path] = []

    for cell in ("base", "target"):
        cell_cfg = task["cells"][cell]
        image = cell_cfg.get("image", "envbench-base:1")
        hdir = Path(out_root) / f"{tid}-{cell}"
        if hdir.exists():
            shutil.rmtree(hdir)
        (hdir / "environment").mkdir(parents=True)
        (hdir / "solution").mkdir(parents=True)
        (hdir / "tests").mkdir(parents=True)

        # task.toml (Harbor 0.26 format)
        toml_txt = (
            'version = "1.0"\n\n'
            "[metadata]\n"
            f'author_name = "TraceLite AI"\n'
            f'category = "{task.get("layer", "E1")}-{task.get("dimension", "shift")}"\n'
            f'tags = ["env-shift", "{task.get("operator", "shift")}", "{cell}", "{task.get("origin_benchmark", "custom")}"]\n\n'
            "[verifier]\n"
            f'timeout_sec = {float(task.get("verify_timeout", 300))}\n\n'
            "[agent]\n"
            f'timeout_sec = {float(task.get("timeout_sec", 600))}\n\n'
            "[environment]\n"
            "build_timeout_sec = 600.0\n"
            "cpus = 2\n"
            "memory_mb = 4096\n"
            "storage_mb = 10240\n"
        )
        (hdir / "task.toml").write_text(toml_txt, encoding="utf-8")
        (hdir / "instruction.md").write_text(task["prompt"].strip() + "\n", encoding="utf-8")

        # Environment Dockerfile wrapping the base image + setup.sh baked for this cell
        if (td / "workspace").is_dir():
            shutil.copytree(td / "workspace", hdir / "environment" / "workspace", symlinks=True, ignore_dangling_symlinks=True)
        shutil.copy2(td / "setup.sh", hdir / "environment" / "setup.sh")
        df_txt = (
            f"FROM {image}\n"
            "WORKDIR /workspace\n"
            "COPY workspace/ /workspace/\n"
            "COPY setup.sh /tmp/envshift_setup.sh\n"
            f"RUN CELL={cell} bash /tmp/envshift_setup.sh && rm -f /tmp/envshift_setup.sh\n"
        )
        (hdir / "environment" / "Dockerfile").write_text(df_txt, encoding="utf-8")

        # Oracle solution (ref.sh)
        sol_dst = hdir / "solution" / "solve.sh"
        shutil.copy2(td / "solution" / "ref.sh", sol_dst)
        os.chmod(sol_dst, 0o755)

        # Verifier test.sh wrapping verify.sh -> /logs/verifier/reward.txt
        if (td / "judge").is_dir():
            shutil.copytree(td / "judge", hdir / "tests" / "judge", symlinks=True, ignore_dangling_symlinks=True)
        shutil.copy2(td / "verify.sh", hdir / "tests" / "verify.sh")
        test_sh = (
            "#!/bin/bash\nset -u\n"
            "mkdir -p /opt/stage /logs/verifier\n"
            "[ -d /tests/judge ] && cp -a /tests/judge /opt/stage/judge\n"
            f"if CELL={cell} bash /tests/verify.sh; then\n"
            "  echo 1 > /logs/verifier/reward.txt\n  exit 0\nelse\n"
            "  echo 0 > /logs/verifier/reward.txt\n  exit 1\nfi\n"
        )
        t_dst = hdir / "tests" / "test.sh"
        t_dst.write_text(test_sh, encoding="utf-8")
        os.chmod(t_dst, 0o755)
        exported.append(hdir)

    return exported
