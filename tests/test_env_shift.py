"""Unit tests for env-shift operator registry, compiler, fairness invariants, and Harbor exporter."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from env_shift import (
    CompiledShift,
    ShiftOperator,
    ShiftSpec,
    compile_shift,
    compile_task_dir,
    export_to_harbor,
    list_operators,
    register_operator,
)
from env_shift.cli import main as cli_main


def _sample_spec() -> ShiftSpec:
    return ShiftSpec(
        task_name="demo-sum",
        bench_name="DemoBench",
        instruction="Compute the sum of /app/input.txt and write it to /app/out/result.txt.",
        out_file="/app/out/result.txt",
        sol_body="#!/bin/bash\nset -e\nmkdir -p /app/out\necho 42 > /app/out/result.txt\n",
        test_cmd='test "$(cat /app/out/result.txt)" = "42"',
    )


class TestEnvShift(unittest.TestCase):
    def test_all_16_builtin_operators_compile_fairly(self):
        ops = list_operators()
        self.assertGreaterEqual(len(ops), 16)
        spec = _sample_spec()
        for op in ops:
            compiled = compile_shift(op.name, spec)
            self.assertEqual(compiled.op_name, op.name)
            self.assertEqual(compiled.layer, op.layer)
            # Clean Fair Contract: prompt must NOT leak /etc/cron.d or ulimit spoilers
            self.assertNotIn("/etc/cron.d", compiled.prompt)
            self.assertNotIn("ulimit", compiled.prompt)
            self.assertNotIn("noclobber", compiled.prompt)
            self.assertIn("Deployment Contract", compiled.prompt)
            # Setup must branch on $CELL = "target"
            self.assertIn('"$CELL" = "target"', compiled.setup_sh)
            self.assertIn("reader", compiled.verify_sh)
            self.assertIn("ENVSHIFT_SOL_EOF", compiled.ref_sh)

    def test_compile_task_dir_and_export_harbor(self):
        spec = _sample_spec()
        with tempfile.TemporaryDirectory() as td:
            out_task = os.path.join(td, "compiled_task")
            root = compile_task_dir("fsize", spec, out_task)
            self.assertTrue((root / "task.json").is_file())
            self.assertTrue((root / "setup.sh").is_file())
            self.assertTrue((root / "verify.sh").is_file())
            self.assertTrue((root / "solution" / "naive.sh").is_file())
            self.assertTrue((root / "solution" / "ref.sh").is_file())
            meta = json.loads((root / "task.json").read_text())
            self.assertEqual(meta["operator"], "fsize")
            self.assertEqual(meta["layer"], "E4")

            harbor_root = os.path.join(td, "harbor_out")
            dirs = export_to_harbor(str(root), harbor_root)
            self.assertEqual(len(dirs), 2)
            for hd in dirs:
                self.assertTrue((hd / "task.toml").is_file())
                self.assertTrue((hd / "instruction.md").is_file())
                self.assertTrue((hd / "environment" / "Dockerfile").is_file())
                self.assertTrue((hd / "solution" / "solve.sh").is_file())
                self.assertTrue((hd / "tests" / "test.sh").is_file())

    def test_custom_operator_registration(self):
        def custom_builder(spec: ShiftSpec) -> CompiledShift:
            return CompiledShift(
                op_name="custom_tz_dst",
                layer="E3",
                dimension="E3.9.custom_tz",
                mechanism="Custom timezone shift",
                min_probe="date +%Z",
                prompt="Demo prompt\n\n## Deployment Contract\n",
                setup_sh='#!/bin/bash\n[ "$CELL" = "target" ] && echo target\n',
                verify_sh="#!/bin/bash\n# reader\nexit 0\n",
                naive_sh="#!/bin/bash\nexit 0\n",
                ref_sh="#!/bin/bash\n# ENVSHIFT_SOL_EOF\nexit 0\n",
            )

        register_operator(ShiftOperator(
            name="custom_tz_dst",
            layer="E3",
            dimension="E3.9.custom_tz",
            min_probe="date +%Z",
            summary="Example community-contributed timezone operator.",
            builder=custom_builder,
        ))
        res = compile_shift("custom_tz_dst", _sample_spec())
        self.assertEqual(res.dimension, "E3.9.custom_tz")

    def test_cli_list_json(self):
        rc = cli_main(["list", "--json"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
