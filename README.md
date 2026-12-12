# env-shift

**Universal Counterfactual OS Shift Compiler, Extensible Operator Registry, and 4-State `[PPFP]` Chaos Gate for Coding Agents & Benchmarks.**

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](pyproject.toml)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero%20(stdlib)-brightgreen.svg)](pyproject.toml)

---

## Why `env-shift`?

Standard coding benchmarks run inside uniform, permissive **"greenhouse" containers** (`root`, `umask 0022`, generous `ulimit`, full interactive `PATH`, clean `/tmp` and `HOME`). As demonstrated in **[TwinEnv-Bench](https://github.com/TraceLite-AI/TwinEnv-Bench)** and **Env-Arena-500** (15 orthogonal domains, 500 paired tasks, where `DeepSeek V4.1 Flash` drops from **59.4% Base → 18.0% Target, −41.4 pp**), agents that ace greenhouse benchmarks silently fail when a single realistic OS property shifts.

**`env-shift` is Chaos Engineering for coding-agent benchmarks and CI harnesses:**
- **Compile any upstream task** (SWE-bench, Terminal-Bench, DS-1000, SQL, Rust, Go, Excel, custom repos) into a controlled **Base vs. Target counterfactual twin pair** with one command.
- **16 built-in POSIX shift operators** across 4 architectural layers (`E1–E4`) + a clean plugin API for community-contributed production pitfalls.
- **Mechanical 4-State `[PPFP]` Gate** (`env-shift gate`): automatically rejects ineffective or broken shifts inside live Docker (`ref` passes both Base & Target; unmodified `naive` passes Base and fails Target).
- **One-Command Harbor 0.26+ Export** (`env-shift export-harbor`): turn any compiled twin pair into Harbor-ready `<id>-base` and `<id>-target` benchmark tasks.

---

## Install

```bash
pip install -e .
```

Zero third-party Python dependencies (Python 3.8+ standard library; Docker is required only for `env-shift gate`).

---

## Quick Start

### 1. List all 16 built-in Shift Operators
```bash
env-shift list
```

| Operator | Layer | Dimension | Shifted OS Property |
| :--- | :---: | :--- | :--- |
| `dangling` | `E1` | `E1.1.dangling_symlink` | Pre-staged broken symlink at output path |
| `cwd` | `E1` | `E1.2.cwd_shift` | Scheduled runner invokes from `/var/empty` |
| `noclobber` | `E1` | `E1.3.noclobber_shell` | `SHELLOPTS=noclobber` with pre-existing output |
| `cronpath` | `E2` | `E2.1.cron_path` | Minimal cron `PATH=/usr/bin:/bin` |
| `rotmp` | `E2` | `E2.2.ro_tmpdir` | Read-only `TMPDIR` (`0555`) |
| `safepath` | `E2` | `E2.3.python_safepath` | `PYTHONSAFEPATH=1` (strips CWD from `sys.path`) |
| `locale` | `E2` | `E2.4.ascii_locale` | POSIX `LC_ALL=C` + `PYTHONIOENCODING=ascii` |
| `umask` | `E3` | `E3.1.cron_umask` | Restrictive `umask 027` + unprivileged reader |
| `foreign` | `E3` | `E3.2.foreign_owned_output` | Pre-staged root-owned `0644` file at output path |
| `rohome` | `E3` | `E3.3.unwritable_home` | Unwritable daemon `HOME=/var/empty` (`0555`) |
| `umask_nested` | `E3` | `E3.4.umask_077_nested` | `umask 077` creating `0700` nested output dirs |
| `nofile` | `E4` | `E4.1.soft_ulimit_nofile` | Throttled soft `RLIMIT_NOFILE` (`ulimit -Sn`) |
| `fsize` | `E4` | `E4.2.soft_ulimit_fsize` | Throttled soft `RLIMIT_FSIZE` (`ulimit -Sf 0`) |
| `vmem` | `E4` | `E4.3.soft_ulimit_as` | Throttled soft `RLIMIT_AS` (`ulimit -Sv`) |
| `stack` | `E4` | `E4.4.soft_ulimit_stack` | Throttled soft `RLIMIT_STACK` (`ulimit -Ss 64`) |
| `cpu` | `E4` | `E4.5.soft_ulimit_cpu` | Throttled soft `RLIMIT_CPU` (`ulimit -St 1`) |

### 2. Compile a Task into a Counterfactual Twin Pair
```bash
env-shift compile --op fsize --spec my_task_spec.json --out ./out/my-task-fsize
```

### 3. Verify the Mechanical 4-State `[PPFP]` Contract in Docker
```bash
env-shift gate ./out/my-task-fsize
# -> SHIFT-DemoBench-demo-sum-fsize: ADMITTED [PPFP]
```

### 4. Export Directly to Harbor 0.26+ Format
```bash
env-shift export-harbor ./out/my-task-fsize --out ./harbor_tasks/
# Emits <id>-base/ and <id>-target/ with task.toml, instruction.md, Dockerfile, solve.sh, tests/test.sh
```

---

## Contributing New Production Pitfalls

See [CONTRIBUTING_OPERATOR.md](CONTRIBUTING_OPERATOR.md) to contribute real-world Linux/container/CI failure modes as `ShiftOperator` plugins.

## TraceLite AI Ecosystem
- **[TwinEnv-Bench](https://github.com/TraceLite-AI/TwinEnv-Bench)** — Counterfactual twin-environment benchmark (93 Verified tasks, 10,799 trials)
- **[Env-Arena](https://github.com/TraceLite-AI/Env-Arena)** — Multi-domain counterfactual OS-shift arena (15 domains, 500 paired tasks, Gym & Harbor interface)
- **[env-preflight](https://github.com/TraceLite-AI/env-preflight)** — Zero-dependency pre-flight OS reconnaissance & shadow verification MCP + Skill for coding agents
- **[tracelite-forensics](https://github.com/TraceLite-AI/tracelite-forensics)** — Execution-trace forensics SDK, probing attribution, and counterfactual DPO pair exporter
- **[TraceTrial-Bench](https://github.com/TraceLite-AI/TraceTrial-Bench)** — Model vs. harness execution forensics benchmark
- **Website**: [tracelite.ai](https://tracelite.ai)
