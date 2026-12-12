"""env-shift: Universal Counterfactual OS Shift Compiler & Chaos Gate for Coding Agents."""
from .registry import ShiftOperator, ShiftSpec, CompiledShift, get_operator, list_operators, register_operator
from .compiler import compile_task_dir, compile_shift, make_clean_contract_prompt
from .gate import GateResult, run_ppfp_gate
from .harbor import export_to_harbor

__all__ = [
    "ShiftOperator",
    "ShiftSpec",
    "CompiledShift",
    "GateResult",
    "get_operator",
    "list_operators",
    "register_operator",
    "compile_shift",
    "compile_task_dir",
    "make_clean_contract_prompt",
    "run_ppfp_gate",
    "export_to_harbor",
]
__version__ = "0.1.0"
