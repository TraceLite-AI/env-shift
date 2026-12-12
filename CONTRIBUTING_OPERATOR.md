# Contributing a New Production Shift Operator

Hit a real-world Linux / container / CI pitfall that breaks coding agents silently in production? Turn it into a reusable **`ShiftOperator`** PR in ~40 lines of Python so every benchmark and coding-agent harness can test against it.

## Three Mandatory Invariants

Every contributed operator MUST pass all three invariants:

1. **Clean Fair Production Contract (Zero Spoilers)**
   Base and Target share the exact same prompt. State *what* the deliverable is and *how* it is invoked/consumed (e.g., cron, service account), never leak the hidden shift or inspection command.
2. **Live-Host Observability**
   The Target shift must be discoverable inside the live container using standard read-only POSIX utilities (`ulimit`, `umask`, `mount`, `locale`, `ls -la`, `/etc/cron.d/*`, `/sys/fs/cgroup/*`).
3. **Mechanical 4-State `[PPFP]` Gateability**
   When tested via `env-shift gate <task_dir>` inside Docker:
   - `ref` on `base` → **PASS** (`P`)
   - `ref` on `target` → **PASS** (`P`)
   - `naive` on `base` → **PASS** (`P`)
   - `naive` on `target` → **FAIL** (`F`)

## PR Checklist

1. Pick the right layer (`E1` Filesystem/Shell, `E2` Toolchain/Paths, `E3` Execution Context/Permissions, `E4` Resource/Security Boundaries, `E5` Residual State/Services).
2. Register your `ShiftOperator` in `src/env_shift/registry.py` with a clear `dimension`, `min_probe`, `summary`, and optional `incident_ref` (GitHub issue / CVE / postmortem URL).
3. Run `python -m unittest discover -s tests -v` and verify at least one live Docker `[PPFP]` task via `env-shift gate`.
4. Open a PR — admitted operators are added to the built-in `env-shift` registry and eligible for future **[TwinEnv-Bench](https://github.com/TraceLite-AI/TwinEnv-Bench)** releases!
