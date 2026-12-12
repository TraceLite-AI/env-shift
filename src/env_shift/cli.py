"""CLI entry point for env-shift."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .compiler import compile_task_dir
from .gate import run_ppfp_gate
from .harbor import export_to_harbor
from .registry import ShiftSpec, list_operators


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="env-shift",
        description="Universal Counterfactual OS Shift Compiler & [PPFP] Chaos Gate for Coding Agents.",
    )
    sub = ap.add_subparsers(dest="cmd")

    p_ls = sub.add_parser("list", help="List available shift operators")
    p_ls.add_argument("--layer", default=None, help="Filter by OS layer (E1..E4)")
    p_ls.add_argument("--json", dest="as_json", action="store_true")

    p_cp = sub.add_parser("compile", help="Compile a JSON task spec with a shift operator into a Base/Target package")
    p_cp.add_argument("--op", required=True, help="Shift operator name (see `env-shift list`)")
    p_cp.add_argument("--spec", required=True, help="Path to JSON file matching ShiftSpec fields")
    p_cp.add_argument("--out", required=True, help="Output directory for compiled paired task")
    p_cp.add_argument("--workspace", default=None, help="Optional workspace directory to bundle")
    p_cp.add_argument("--judge", default=None, help="Optional hidden judge directory to bundle")

    p_gt = sub.add_parser("gate", help="Run the 4-state [PPFP] live Docker solvability gate on a compiled task")
    p_gt.add_argument("task_dir", help="Compiled task directory containing task.json")
    p_gt.add_argument("--json", dest="as_json", action="store_true")

    p_hb = sub.add_parser("export-harbor", help="Export a compiled paired task into Harbor 0.26+ Base/Target task dirs")
    p_hb.add_argument("task_dir", help="Compiled task directory")
    p_hb.add_argument("--out", required=True, help="Output root directory for Harbor tasks")

    args = ap.parse_args(argv if argv is not None else sys.argv[1:])

    if args.cmd == "list":
        ops = list_operators(layer=args.layer)
        if args.as_json:
            print(json.dumps([
                {"name": o.name, "layer": o.layer, "dimension": o.dimension, "min_probe": o.min_probe, "summary": o.summary}
                for o in ops
            ], indent=2))
        else:
            print(f"{'Operator':14s} | {'Layer':5s} | {'Dimension':26s} | Summary")
            print("-" * 100)
            for o in ops:
                print(f"{o.name:14s} | {o.layer:5s} | {o.dimension:26s} | {o.summary}")
        return 0

    if args.cmd == "compile":
        data = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        spec = ShiftSpec(**data)
        out = compile_task_dir(args.op, spec, args.out, workspace_src=args.workspace, judge_src=args.judge)
        print(f"Compiled [{args.op}] -> {out}")
        return 0

    if args.cmd == "gate":
        res = run_ppfp_gate(args.task_dir)
        if args.as_json:
            print(json.dumps(res.to_dict(), indent=2))
        else:
            status = "ADMITTED [PPFP]" if res.admitted else f"REJECTED [{res.pattern}]"
            print(f"{res.task_id}: {status}")
            for k, r in res.runs.items():
                print(f"  {k:14s}: {'PASS' if r.passed else 'FAIL'} (rc={r.rc}, {r.wall_sec}s)")
        return 0 if res.admitted else 2

    if args.cmd == "export-harbor":
        dirs = export_to_harbor(args.task_dir, args.out)
        for d in dirs:
            print(f"Exported Harbor task -> {d}")
        return 0

    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
