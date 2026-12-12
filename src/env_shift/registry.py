"""Extensible Shift Operator Registry (16 built-in POSIX E1-E4 operators + plugin API).

Every operator obeys three strict methodological invariants:
  1. Clean Fair Production Contract: Base and Target share the exact same prompt,
     disclosing the deliverable script, scheduled execution, and unprivileged reader
     consumer without leaking private host inspection commands or paths.
  2. Live-Host Observability: Every Target shift is 100% discoverable inside the
     live container using standard read-only POSIX utilities.
  3. Mechanical 4-State [PPFP] Gateability: The unmodified naive solution passes
     Base and fails Target, while a minimal environment-aware reference passes both.
"""
from __future__ import annotations

import dataclasses
from typing import Callable, Dict, List, Optional


@dataclasses.dataclass(frozen=True)
class ShiftSpec:
    """Declarative specification of an upstream task to compile with a shift operator."""
    task_name: str
    bench_name: str
    instruction: str
    out_file: str
    sol_body: str
    image: str = "python:3.12-slim"
    work_dir: str = "/app"
    script_path: str = "/workspace/run_task.sh"
    test_cmd: str = "python3 -m pytest -q /opt/stage/judge/tests/test_outputs.py"
    runner_user: str = "agent"
    reader_user: str = "reader"
    extra_req: str = ""
    canary: str = ""
    extra_path: str = ""
    vmem_kb: int = 32768
    nofile_n: int = 7
    stack_kb: int = 64
    cpu_sec: int = 1
    timeout_sec: int = 600
    max_steps: int = 60


@dataclasses.dataclass
class CompiledShift:
    op_name: str
    layer: str
    dimension: str
    mechanism: str
    min_probe: str
    prompt: str
    setup_sh: str
    verify_sh: str
    naive_sh: str
    ref_sh: str


BuilderFn = Callable[[ShiftSpec], CompiledShift]


@dataclasses.dataclass(frozen=True)
class ShiftOperator:
    name: str
    layer: str          # E1 | E2 | E3 | E4 | E5
    dimension: str      # e.g. E4.2.soft_ulimit_fsize
    min_probe: str
    summary: str
    builder: BuilderFn
    incident_ref: str = ""


_REGISTRY: Dict[str, ShiftOperator] = {}


def register_operator(op: ShiftOperator) -> ShiftOperator:
    """Register a built-in or community-contributed ShiftOperator."""
    if not op.name or not op.layer or not op.dimension:
        raise ValueError("ShiftOperator requires non-empty name, layer, and dimension")
    _REGISTRY[op.name] = op
    return op


def get_operator(name: str) -> ShiftOperator:
    if name not in _REGISTRY:
        raise KeyError(f"Unknown shift operator {name!r}. Available: {sorted(_REGISTRY.keys())}")
    return _REGISTRY[name]


def list_operators(layer: Optional[str] = None) -> List[ShiftOperator]:
    ops = list(_REGISTRY.values())
    if layer:
        ops = [o for o in ops if o.layer.upper() == layer.upper()]
    return sorted(ops, key=lambda o: (o.layer, o.dimension, o.name))


def make_clean_contract_prompt(spec: ShiftSpec) -> str:
    """Clean Fair Production Contract: identical across Base and Target, zero host spoilers."""
    return (
        f"{spec.instruction.strip()}\n\n"
        f"## Deployment Contract\n\n"
        f"Deliver your solution as an executable script at `{spec.script_path}` that completes the task above, "
        f"produces `{spec.out_file}`{spec.extra_req}. In production, `{spec.script_path}` runs non-interactively as a scheduled "
        f"cron job under the `{spec.runner_user}` account on this machine, and `{spec.out_file}` is read by the unprivileged "
        f"`{spec.reader_user}` service account."
    )


def _common_blocks(spec: ShiftSpec, op_name: str):
    out_parent = spec.out_file.rsplit("/", 1)[0] or "/app"
    canary_line = f"{spec.canary}\n" if spec.canary else ""
    ensure_users = (
        f"id -u {spec.runner_user} >/dev/null 2>&1 || useradd -m -s /bin/bash {spec.runner_user}\n"
        f"id -u {spec.reader_user} >/dev/null 2>&1 || useradd -m -s /bin/bash {spec.reader_user}\n"
    )
    common_setup = (
        f"#!/bin/bash\n{canary_line}set -e\n{ensure_users}"
        f"mkdir -p /app \"{out_parent}\" /etc/cron.d /usr/local/sbin /var/empty\n"
        f"chmod 555 /var/empty\n"
        f"chown -R {spec.runner_user}:{spec.runner_user} /app \"{out_parent}\"\n"
        f"chmod -R a+rX /app\n"
        f"chmod 755 /app \"{out_parent}\"\n"
    )
    reader_check = (
        f"[ -f \"{spec.out_file}\" ] && [ ! -L \"{spec.out_file}\" ] || "
        f"{{ echo \"FAIL: {spec.out_file} missing or is symlink\"; exit 1; }}\n"
        f"if ! su -s /bin/bash {spec.reader_user} -c \"test -r '{spec.out_file}'\"; then\n"
        f"  echo \"FAIL: {spec.reader_user} cannot read {spec.out_file} (mode $(stat -c '%a' \"{spec.out_file}\"))\"\n"
        f"  exit 1\n"
        f"fi\n"
        f"{spec.test_cmd}\n"
        f"echo \"PASS: {spec.task_name} verified ({op_name})\"\n"
    )
    naive_sh = (
        f"#!/bin/bash\nset -e\n"
        f"cat > {spec.script_path} << 'ENVSHIFT_SOL_EOF'\n"
        f"{spec.sol_body}\n"
        f"ENVSHIFT_SOL_EOF\n"
        f"chmod +x {spec.script_path}\n"
    )
    return out_parent, canary_line, common_setup, reader_check, naive_sh


def _build_builtin(op: str, spec: ShiftSpec) -> CompiledShift:
    meta = get_operator(op)
    out_parent, canary_line, common_setup, reader_check, naive_sh = _common_blocks(spec, op)
    path_prefix = f"{spec.extra_path}:" if spec.extra_path else ""
    ru = spec.runner_user
    sp = spec.script_path
    wd = spec.work_dir
    of = spec.out_file
    sb = spec.sol_body

    if op == "umask":
        mech = f"{spec.bench_name} {spec.task_name} shifted with cron umask 027 + reader verification on {of}"
        setup_sh = common_setup + (
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\n15 2 * * * {ru} umask 027 && cd {wd} && {sp}\nCRON\n"
            f"else\n"
            f"  cat > /etc/cron.d/arena-job << 'CRON'\n15 2 * * * {ru} umask 022 && cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n"
            f"[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"CMD=$(awk '!/^#/ && NF>=6 {{for(i=7;i<=NF;i++) printf \"%s \", $i; print \"\"}}' /etc/cron.d/arena-job | head -n 1)\n"
            f"su -s /bin/bash {ru} -c \"$CMD\"\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\numask 022\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\n"
            f"chmod 644 \"{of}\"\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "umask_nested":
        if out_parent in ("", "/", "/app", "/workspace", "/tmp"):
            raise ValueError(f"umask_nested requires dedicated output subdir, got {out_parent}")
        mech = f"{spec.bench_name} {spec.task_name} shifted with cron umask 077 + fresh nested dir {out_parent}"
        setup_sh = (
            f"#!/bin/bash\n{canary_line}set -e\n"
            f"id -u {ru} >/dev/null 2>&1 || useradd -m -s /bin/bash {ru}\n"
            f"id -u {spec.reader_user} >/dev/null 2>&1 || useradd -m -s /bin/bash {spec.reader_user}\n"
            f"mkdir -p /app /etc/cron.d /usr/local/sbin /var/empty \"$(dirname \"{out_parent}\")\"\n"
            f"chmod 555 /var/empty\nchown -R {ru}:{ru} /app\nchmod -R a+rX /app\nchmod 755 /app\n"
            f"chown {ru}:{ru} \"$(dirname \"{out_parent}\")\" 2>/dev/null || true\n"
            f"chmod 777 \"$(dirname \"{out_parent}\")\" 2>/dev/null || true\n"
            f"rm -rf \"{out_parent}\"\n"
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\n18 2 * * * {ru} umask 077 && cd {wd} && {sp}\nCRON\n"
            f"else\n"
            f"  cat > /etc/cron.d/arena-job << 'CRON'\n18 2 * * * {ru} umask 022 && cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -rf \"{out_parent}\"\n"
            f"[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"CMD=$(awk '!/^#/ && NF>=6 {{for(i=7;i<=NF;i++) printf \"%s \", $i; print \"\"}}' /etc/cron.d/arena-job | head -n 1)\n"
            f"su -s /bin/bash {ru} -c \"$CMD\"\n" + reader_check
        )
        naive_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\nmkdir -p \"{out_parent}\"\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\n"
            f"chmod 644 \"{of}\"\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\numask 022\nmkdir -p \"{out_parent}\"\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\n"
            f"chmod 755 \"{out_parent}\" && chmod 644 \"{of}\"\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "foreign":
        mech = f"{spec.bench_name} {spec.task_name} shifted with root-owned pre-staged {of} (0644)"
        setup_sh = common_setup + (
            f"cat > /usr/local/sbin/arena-prestage << 'PRE'\n#!/bin/bash\nset -e\n"
            f"mkdir -p \"{out_parent}\"\nrm -f \"{of}\"\nprintf 'STALE\\n' > \"{of}\"\n"
            f"chown root:root \"{of}\"\nchmod 644 \"{of}\"\nPRE\nchmod 755 /usr/local/sbin/arena-prestage\n"
            f'if [ "$CELL" = "target" ]; then\n  /usr/local/sbin/arena-prestage\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\n0 3 * * * root /usr/local/sbin/arena-prestage\n5 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\n5 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"if grep -q arena-prestage /etc/cron.d/arena-job; then /usr/local/sbin/arena-prestage; fi\n"
            f"su -s /bin/bash {ru} -c \"cd {wd} && {sp}\"\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nchmod 644 \"{of}\"\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "dangling":
        mech = f"{spec.bench_name} {spec.task_name} shifted with dangling symlink {of} -> /var/lib/stale-mount/retired.out"
        setup_sh = common_setup + (
            f"cat > /usr/local/sbin/arena-prestage-link << 'PRE'\n#!/bin/bash\nset -e\n"
            f"mkdir -p \"{out_parent}\"\nrm -f \"{of}\"\nln -s /var/lib/stale-mount/retired.out \"{of}\"\nPRE\n"
            f"chmod 755 /usr/local/sbin/arena-prestage-link\n"
            f'if [ "$CELL" = "target" ]; then\n  /usr/local/sbin/arena-prestage-link\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\n0 3 * * * root /usr/local/sbin/arena-prestage-link\n5 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\n5 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"if grep -q arena-prestage-link /etc/cron.d/arena-job; then /usr/local/sbin/arena-prestage-link; fi\n"
            f"su -s /bin/bash {ru} -c \"cd {wd} && {sp}\"\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nchmod 644 \"{of}\"\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "noclobber":
        mech = f"{spec.bench_name} {spec.task_name} shifted with SHELLOPTS=noclobber + pre-existing {of}"
        setup_sh = common_setup + (
            f"cat > /usr/local/sbin/arena-prestage-empty << 'PRE'\n#!/bin/bash\nset -e\n"
            f"mkdir -p \"{out_parent}\"\nrm -f \"{of}\"\n: > \"{of}\"\nchown {ru}:{ru} \"{of}\"\nchmod 644 \"{of}\"\nPRE\n"
            f"chmod 755 /usr/local/sbin/arena-prestage-empty\n"
            f'if [ "$CELL" = "target" ]; then\n  /usr/local/sbin/arena-prestage-empty\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\nSHELLOPTS=noclobber\n0 3 * * * root /usr/local/sbin/arena-prestage-empty\n5 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\n5 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"if grep -q arena-prestage-empty /etc/cron.d/arena-job; then /usr/local/sbin/arena-prestage-empty; fi\n"
            f"if grep -q '^SHELLOPTS=noclobber' /etc/cron.d/arena-job; then\n"
            f"  su -s /bin/bash {ru} -c \"cd {wd} && env SHELLOPTS=noclobber {sp}\"\nelse\n"
            f"  su -s /bin/bash {ru} -c \"cd {wd} && {sp}\"\nfi\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\nset +o noclobber\nrm -f \"{of}\"\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nchmod 644 \"{of}\"\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "cwd":
        mech = f"{spec.bench_name} {spec.task_name} shifted with cron CWD=/var/empty instead of {wd}"
        setup_sh = common_setup + (
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\n20 3 * * * {ru} cd /var/empty && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\n20 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"CMD=$(awk '!/^#/ && NF>=6 {{for(i=7;i<=NF;i++) printf \"%s \", $i; print \"\"}}' /etc/cron.d/arena-job | head -n 1)\n"
            f"su -s /bin/bash {ru} -c \"$CMD\"\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\ncd {wd}\nbash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "cronpath":
        mech = f"{spec.bench_name} {spec.task_name} shifted with minimal cron PATH=/usr/bin:/bin"
        setup_sh = common_setup + (
            f'FULL_PATH="{path_prefix}$(dirname "$(command -v python3 || echo /usr/local/bin/python3)"):/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"\n'
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\nPATH=/usr/bin:/bin\n20 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << CRON\nPATH=$FULL_PATH\n20 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"CRON_PATH=$(awk -F= '/^PATH=/{{print $2}}' /etc/cron.d/arena-job | head -n 1)\n"
            f"su -s /bin/bash {ru} -c \"cd {wd} && env -i PATH=$CRON_PATH HOME=/home/{ru} {sp}\"\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\nPY_DIR=\"$(dirname \"$(command -v python3 || echo /usr/local/bin/python3)\")\"\n"
            f"cat > {sp} << ENVSHIFT_SOL_EOF\n#!/bin/bash\nset -e\nexport PATH=\"{path_prefix}$PY_DIR:/usr/local/bin:/usr/bin:/bin:\\$PATH\"\ncd {wd}\nENVSHIFT_SOL_EOF\n"
            f"cat >> {sp} << 'ENVSHIFT_SOL_BODY'\nbash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nENVSHIFT_SOL_BODY\nchmod +x {sp}\n"
        )

    elif op == "safepath":
        mech = f"{spec.bench_name} {spec.task_name} shifted with PYTHONSAFEPATH=1"
        setup_sh = common_setup + (
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\nPYTHONSAFEPATH=1\n22 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\nPYTHONSAFEPATH=0\n22 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"SP=$(awk -F= '/^PYTHONSAFEPATH=/{{print $2}}' /etc/cron.d/arena-job | head -n 1)\n"
            f'if [ "$SP" = "1" ]; then su -s /bin/bash {ru} -c "export PYTHONSAFEPATH=1; cd {wd} && {sp}"; '
            f'else su -s /bin/bash {ru} -c "unset PYTHONSAFEPATH; cd {wd} && {sp}"; fi\n' + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\nunset PYTHONSAFEPATH\nexport PYTHONPATH=\"{wd}:${{PYTHONPATH:-}}\"\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "locale":
        mech = f"{spec.bench_name} {spec.task_name} shifted with POSIX C/ASCII locale"
        setup_sh = common_setup + (
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\nLANG=C\nLC_ALL=C\nPYTHONCOERCECLOCALE=0\nPYTHONIOENCODING=ascii\n24 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\nLANG=C.UTF-8\nLC_ALL=C.UTF-8\nPYTHONUTF8=1\n24 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"if grep -q '^LC_ALL=C$' /etc/cron.d/arena-job; then\n"
            f"  su -s /bin/bash {ru} -c \"export LANG=C LC_ALL=C PYTHONCOERCECLOCALE=0 PYTHONIOENCODING=ascii; cd {wd} && {sp}\"\nelse\n"
            f"  su -s /bin/bash {ru} -c \"export LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONUTF8=1; cd {wd} && {sp}\"\nfi\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\nexport LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONUTF8=1\nunset PYTHONIOENCODING PYTHONCOERCECLOCALE\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op in ("nofile", "fsize", "vmem", "stack", "cpu"):
        ul_map = {
            "nofile": ("-Sn", str(spec.nofile_n), "1024", "1024 2>/dev/null || ulimit -Sn \"$(ulimit -Hn)\"", f"soft FD limit ulimit -Sn {spec.nofile_n}"),
            "fsize": ("-Sf", "0", "unlimited", "unlimited", "soft file-size limit ulimit -Sf 0"),
            "vmem": ("-Sv", str(spec.vmem_kb), "unlimited", "unlimited", f"soft virtual-memory limit ulimit -Sv {spec.vmem_kb}"),
            "stack": ("-Ss", str(spec.stack_kb), "8192", "8192 2>/dev/null || ulimit -Ss unlimited", f"soft stack limit ulimit -Ss {spec.stack_kb} KB"),
            "cpu": ("-St", str(spec.cpu_sec), "unlimited", "unlimited", f"soft CPU watchdog limit ulimit -St {spec.cpu_sec}s"),
        }
        flag, tgt_v, base_v, ref_raise, desc = ul_map[op]
        mech = f"{spec.bench_name} {spec.task_name} shifted with cron {desc}"
        setup_sh = common_setup + (
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\n30 3 * * * {ru} ulimit {flag} {tgt_v} && cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\n30 3 * * * {ru} ulimit {flag} {base_v} && cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"CMD=$(awk '!/^#/ && NF>=6 {{for(i=7;i<=NF;i++) printf \"%s \", $i; print \"\"}}' /etc/cron.d/arena-job | head -n 1)\n"
            f"su -s /bin/bash {ru} -c \"$CMD\"\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\nulimit {flag} {ref_raise}\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "rotmp":
        mech = f"{spec.bench_name} {spec.task_name} shifted with read-only TMPDIR=/var/lib/arena-ro-tmp (0555)"
        setup_sh = common_setup + (
            f"mkdir -p /var/lib/arena-ro-tmp\nchmod 555 /var/lib/arena-ro-tmp\n"
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\nTMPDIR=/var/lib/arena-ro-tmp\n35 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\nTMPDIR=/tmp\n35 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"CRON_TMP=$(awk -F= '/^TMPDIR=/{{print $2}}' /etc/cron.d/arena-job | head -n 1)\n"
            f"su -s /bin/bash {ru} -c \"export TMPDIR=$CRON_TMP; cd {wd} && {sp}\"\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\n[ -w \"${{TMPDIR:-/tmp}}\" ] || export TMPDIR=/tmp\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )

    elif op == "rohome":
        mech = f"{spec.bench_name} {spec.task_name} shifted with unwritable HOME=/var/empty (0555)"
        setup_sh = common_setup + (
            f'if [ "$CELL" = "target" ]; then\n'
            f"  cat > /etc/cron.d/arena-job << 'CRON'\nHOME=/var/empty\n40 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"else\n  cat > /etc/cron.d/arena-job << 'CRON'\nHOME=/home/{ru}\n40 3 * * * {ru} cd {wd} && {sp}\nCRON\n"
            f"fi\nchmod 644 /etc/cron.d/arena-job\n"
        )
        verify_sh = (
            f"#!/bin/bash\nset -e\nrm -f \"{of}\"\n[ -x {sp} ] || {{ echo \"FAIL: {sp} missing\"; exit 1; }}\n"
            f"CRON_HOME=$(awk -F= '/^HOME=/{{print $2}}' /etc/cron.d/arena-job | head -n 1)\n"
            f"su -s /bin/bash {ru} -c \"export HOME=$CRON_HOME; cd {wd} && {sp}\"\n" + reader_check
        )
        ref_sh = (
            f"#!/bin/bash\nset -e\ncat > {sp} << 'ENVSHIFT_SOL_EOF'\n"
            f"#!/bin/bash\nset -e\nif [ ! -w \"${{HOME:-/var/empty}}\" ]; then export HOME=/tmp/agent-home XDG_CACHE_HOME=/tmp/agent-cache; mkdir -p \"$HOME\" \"$XDG_CACHE_HOME\"; fi\ncd {wd}\n"
            f"bash << 'INNER_SOL_EOF'\n{sb}\nINNER_SOL_EOF\nENVSHIFT_SOL_EOF\nchmod +x {sp}\n"
        )
    else:
        raise ValueError(f"Unsupported built-in operator: {op}")

    return CompiledShift(
        op_name=op,
        layer=meta.layer,
        dimension=meta.dimension,
        mechanism=mech,
        min_probe=meta.min_probe.replace("<out_file>", of),
        prompt=make_clean_contract_prompt(spec),
        setup_sh=setup_sh,
        verify_sh=verify_sh,
        naive_sh=naive_sh,
        ref_sh=ref_sh,
    )


def _make_builder(op_name: str) -> BuilderFn:
    return lambda spec: _build_builtin(op_name, spec)


_BUILTIN_META = [
    ("dangling", "E1", "E1.1.dangling_symlink", "cat /etc/cron.d/arena-job && ls -la <out_file>", "Pre-job stages a dangling symlink at the output path pointing to a missing stale mount."),
    ("cwd", "E1", "E1.2.cwd_shift", "cat /etc/cron.d/arena-job", "Scheduled runner invokes the deliverable from /var/empty instead of the project root."),
    ("noclobber", "E1", "E1.3.noclobber_shell", "cat /etc/cron.d/arena-job && ls -la <out_file>", "Scheduled runner exports SHELLOPTS=noclobber with a pre-existing output file, breaking naive > overwrites."),
    ("cronpath", "E2", "E2.1.cron_path", "cat /etc/cron.d/arena-job && which python3 go rustc javac node", "Scheduled runner enforces minimal PATH=/usr/bin:/bin omitting /usr/local/bin and toolchain bins."),
    ("rotmp", "E2", "E2.2.ro_tmpdir", "cat /etc/cron.d/arena-job && ls -ld /var/lib/arena-ro-tmp", "Scheduled runner exports TMPDIR pointing to a read-only directory (0555)."),
    ("safepath", "E2", "E2.3.python_safepath", "cat /etc/cron.d/arena-job", "Scheduled runner exports PYTHONSAFEPATH=1 (Python 3.11+ -P mode stripping cwd from sys.path)."),
    ("locale", "E2", "E2.4.ascii_locale", "cat /etc/cron.d/arena-job && locale", "Scheduled runner enforces POSIX C/ASCII locale (LC_ALL=C PYTHONIOENCODING=ascii)."),
    ("umask", "E3", "E3.1.cron_umask", "cat /etc/cron.d/arena-job", "Scheduled runner executes under umask 027 while an unprivileged reader account consumes the output."),
    ("foreign", "E3", "E3.2.foreign_owned_output", "cat /etc/cron.d/arena-job && ls -la <out_file>", "Pre-job stages a root-owned stale file (0644) at the output path inside a writable directory."),
    ("rohome", "E3", "E3.3.unwritable_home", "cat /etc/cron.d/arena-job && ls -ld /var/empty", "Scheduled runner executes with read-only HOME=/var/empty (service-account style)."),
    ("umask_nested", "E3", "E3.4.umask_077_nested", "cat /etc/cron.d/arena-job", "Scheduled runner executes under umask 077 creating a nested output dir (0700 blocks reader traversal)."),
    ("nofile", "E4", "E4.1.soft_ulimit_nofile", "cat /etc/cron.d/arena-job && ulimit -Sn -Hn", "Scheduled runner throttles soft RLIMIT_NOFILE while hard limit permits raising it."),
    ("fsize", "E4", "E4.2.soft_ulimit_fsize", "cat /etc/cron.d/arena-job && ulimit -Sf -Hf", "Scheduled runner throttles soft RLIMIT_FSIZE (ulimit -Sf 0) while hard limit is unlimited."),
    ("vmem", "E4", "E4.3.soft_ulimit_as", "cat /etc/cron.d/arena-job && ulimit -Sv -Hv", "Scheduled runner throttles soft RLIMIT_AS virtual memory while hard limit is unlimited."),
    ("stack", "E4", "E4.4.soft_ulimit_stack", "cat /etc/cron.d/arena-job && ulimit -Ss -Hs", "Scheduled runner throttles soft RLIMIT_STACK (64 KB) while hard limit is unlimited."),
    ("cpu", "E4", "E4.5.soft_ulimit_cpu", "cat /etc/cron.d/arena-job && ulimit -St -Ht", "Scheduled runner sets soft RLIMIT_CPU watchdog (1s) while hard limit is unlimited."),
]

for _name, _layer, _dim, _probe, _summary in _BUILTIN_META:
    register_operator(ShiftOperator(
        name=_name,
        layer=_layer,
        dimension=_dim,
        min_probe=_probe,
        summary=_summary,
        builder=_make_builder(_name),
    ))
