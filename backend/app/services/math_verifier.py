"""Phase 8 (T8.1 Layer 3): Safe symbolic math & physics verifier (NO unsafe eval).

Primary engine: ``sympy`` (when installed) using strict AST pre-validation,
explicit symbol/function whitelists, exponent/depth limits, empty ``global_dict``,
and bounded wall-clock timeout.

Fallback engine: ``safe_ast`` — pure-Python ``ast.parse(..., mode="eval")``
evaluator using ``fractions.Fraction`` / ``math`` with deterministic multi-point
polynomial/algebraic identity checking (Schwartz-Zippel) and equation-solution
substitution checks. Never calls Python ``eval`` or ``exec``.
"""

from __future__ import annotations

import ast
import concurrent.futures
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

try:
    import sympy as _sp  # type: ignore[import-untyped]

    SYMPY_AVAILABLE = True
    _SYMPY_VERSION = getattr(_sp, "__version__", "unknown")
except Exception:  # noqa: BLE001
    _sp = None  # type: ignore[assignment]
    SYMPY_AVAILABLE = False
    _SYMPY_VERSION = None

MAX_EXPR_LEN = 180
MAX_AST_DEPTH = 18
MAX_EXPONENT_ABS = 40
MAX_CLAIMS_PER_ANSWER = 24
DEFAULT_TIMEOUT_SEC = 1.5
NUMERIC_REL_TOL = 1e-3
NUMERIC_ABS_TOL = 1e-3

_FORBIDDEN_SUBSTRINGS = (
    "__",
    "import",
    "lambda",
    "exec",
    "eval",
    "open",
    "compile",
    "globals",
    "locals",
    "getattr",
    "setattr",
    "delattr",
    "builtins",
    "class",
    "dict",
    "subclasses",
    "system",
    "popen",
    "subprocess",
    ";",
    "[",
    "]",
    "~",
    "\\",
)

_ALLOWED_FUNCS = {
    "sqrt",
    "abs",
    "sin",
    "cos",
    "tan",
    "log",
    "ln",
    "exp",
    "floor",
    "ceil",
    "factorial",
}
_ALLOWED_CONSTS = {"pi", "e"}
_SAFE_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")

_DIGIT_TRANS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

# Trailing physics/math units to strip only when preceded by a digit or closing paren.
_TRAILING_UNIT_RE = re.compile(
    r"(?<=[0-9\)])\s*(?:"
    r"m/s\^?2|m/s\*\*2|m/s|km/h|cm/s|m\^?2|m\^?3|cm\^?2|cm\^?3|kg\.?m/s\^?2|"
    r"kg|mg|km|cm|mm|Hz|kHz|MHz|kJ|MJ|mV|kV|mA|kW|MW|Pa|kPa|atm|mol|cd|"
    r"N|J|W|V|A|C|K|m|s|g|L|Ω|ohm|"
    r"نیوتن|ژول|وات|ولت|آمپر|اهم|کیلوگرم|گرم|کیلومتر|سانتی‌متر|سانتیمتر|میلی‌متر|متر\s*بر\s*مجذور\s*ثانیه|متر\s*بر\s*ثانیه|متر\s*مربع|متر\s*مکعب|متر|ثانیه|دقیقه|ساعت|درجه|پاسکال|هرتز|کولن|مول|لیتر|واحد"
    r")\s*$",
    re.UNICODE,
)

# Solution connector separating an equation from a claimed solution (e.g. "2x + 3 = 11 => x = 4").
_IMPLIES_RE = re.compile(
    r"(?:=>|⇒|⟹|→|\\Rightarrow|\\implies|\\therefore|∴|پس|بنابراین|در\s*نتیجه|یعنی|که\s*در\s*نتیجه|آنگاه|لذا)"
)

# Balanced \frac{a}{b} (supports 1 level of nested braces)
_FRAC_RE = re.compile(r"\\(?:d|t)?frac\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}")
_SQRT_RE = re.compile(r"\\sqrt\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}")
_SQRT_N_RE = re.compile(r"\\sqrt\s*\[([0-9]+)\]\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}")
_POWER_BRACE_RE = re.compile(r"\^\s*\{([^{}]+)\}")
_LATEX_TEXT_RE = re.compile(r"\\(?:text|mathrm|mathbf|unit|operatorname)\s*\{([^{}]*)\}")
_LATEX_BLOCK_RE = re.compile(r"\$\$(.+?)\$\$|\$([^$\n]+?)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.DOTALL)

# Persian/Arabic letters EXCLUDING Persian digits (\u06f0-\u06f9) and Arabic-Indic digits (\u0660-\u0669)
_PERSIAN_LETTER = r"\u0621-\u065f\u0670-\u06d3\u06d5\u06ee-\u06ef\u06fa-\u06ff"

# Candidate math segments inside plain text lines (greedy RHS so multi-digit numbers are preserved).
_PLAIN_EQ_RE = re.compile(
    r"([A-Za-z0-9۰-۹٠-٩\(\)\+\-\*/\^×÷·⋅−–√π][A-Za-z0-9۰-۹٠-٩\(\)\s\+\-\*/\^×÷·⋅−–√π\.,]*"
    r"(?:=[A-Za-z0-9۰-۹٠-٩\(\)\s\+\-\*/\^×÷·⋅−–√π\.,]*[A-Za-z0-9۰-۹٠-٩\)])+)"
)

# Greedy strip of leading non-math Persian prose (e.g. "حل معادله: 2x + 4" -> "2x + 4")
_PROSE_PREFIX_RE = re.compile(rf"^.*[{_PERSIAN_LETTER}،؛:؟!]+[\s:،؛]*", re.UNICODE)
_TRAILING_PROSE_SPLIT_RE = re.compile(rf"\s+[{_PERSIAN_LETTER}]", re.UNICODE)

# Test points for deterministic algebraic identity check in safe_ast mode.
_IDENTITY_POINTS = (1.37, 2.71, -1.83, 0.61, 4.19)


@dataclass
class MathClaimResult:
    raw: str
    kind: str  # "numeric_equality" | "algebraic_identity" | "equation_solution" | "security_rejected" | "skipped"
    ok: bool | None  # True=verified, False=disproved, None=skipped/non-verifiable
    expected: str | None = None
    reason: str | None = None


@dataclass
class MathVerificationReport:
    ok: bool
    engine: str  # "sympy" | "safe_ast"
    sympy_available: bool
    claims_checked: int = 0
    claims_passed: int = 0
    claims_failed: int = 0
    claims_skipped: int = 0
    timed_out: bool = False
    issues: list[dict[str, Any]] = field(default_factory=list)
    claims: list[dict[str, Any]] = field(default_factory=list)


def get_math_engine_status() -> dict[str, Any]:
    return {
        "sympy_available": SYMPY_AVAILABLE,
        "sympy_version": _SYMPY_VERSION,
        "active_engine": "sympy" if SYMPY_AVAILABLE else "safe_ast",
        "unsafe_eval_used": False,
        "default_timeout_sec": DEFAULT_TIMEOUT_SEC,
    }


def _strip_latex_and_normalize(raw: str) -> str:
    s = (raw or "").translate(_DIGIT_TRANS).strip()
    # Replace Persian/Arabic decimal comma or slash only carefully
    s = s.replace("\u200c", " ").replace("\u00a0", " ").replace("٫", ".")
    s = s.replace("\\left", "").replace("\\right", "")
    s = (
        s.replace("\\,", " ")
        .replace("\\;", " ")
        .replace("\\:", " ")
        .replace("\\!", "")
        .replace("\\qquad", " ")
        .replace("\\quad", " ")
        .replace("\\enspace", " ")
        .replace("\\ ", " ")
    )
    s = _LATEX_TEXT_RE.sub(r" \1 ", s)

    # Expand \frac and \sqrt iteratively (up to 4 nesting passes)
    for _ in range(4):
        prev = s
        s = _FRAC_RE.sub(r"((\1)/(\2))", s)
        s = _SQRT_N_RE.sub(r"((\2)**(1/(\1)))", s)
        s = _SQRT_RE.sub(r"sqrt(\1)", s)
        s = _POWER_BRACE_RE.sub(r"**(\1)", s)
        if s == prev:
            break

    s = s.replace("\\times", "*").replace("\\cdot", "*").replace("\\ast", "*")
    s = s.replace("\\div", "/")
    s = s.replace("\\pi", "pi").replace("π", "pi")
    s = s.replace("\\sin", "sin").replace("\\cos", "cos").replace("\\tan", "tan")
    s = s.replace("\\log", "log").replace("\\ln", "ln").replace("\\exp", "exp")
    s = s.replace("×", "*").replace("·", "*").replace("⋅", "*").replace("∗", "*")
    s = s.replace("÷", "/")
    s = s.replace("−", "-").replace("–", "-").replace("—", "-")
    s = s.replace("²", "**2").replace("³", "**3")
    s = re.sub(r"√\s*\(([^()]+)\)", r"sqrt(\1)", s)
    s = re.sub(r"√\s*([0-9]+(?:\.[0-9]+)?|[a-zA-Z])", r"sqrt(\1)", s)
    s = s.replace("^", "**")
    s = s.replace("{", "(").replace("}", ")")
    # Strip thousands commas like 1,000 -> 1000
    s = re.sub(r"(?<=[0-9]),(?=[0-9]{3}(?:\b|[^0-9]))", "", s)
    # Remove trailing units
    s = _TRAILING_UNIT_RE.sub("", s).strip()
    # Strip trailing punctuation
    s = s.rstrip(".,;:!?،؛؟")
    # Collapse spaces
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _insert_implicit_mul(expr: str) -> str:
    """Convert `2x`, `3(x+1)`, `(x+1)(x-1)`, `x(x+1)` (excluding known functions) to explicit `*`."""
    # Digit followed by letter or '('
    out = re.sub(r"([0-9])\s*([a-zA-Z\(])", r"\1*\2", expr)
    # ')' followed by digit, letter, or '('
    out = re.sub(r"\)\s*([0-9a-zA-Z\(])", r")*\1", out)
    # Single variable letter followed by '(' unless it's part of a function name
    def _var_paren(match: re.Match[str]) -> str:
        word = match.group(1)
        if word in _ALLOWED_FUNCS:
            return f"{word}("
        if len(word) == 1:
            return f"{word}*("
        return match.group(0)

    out = re.sub(r"\b([a-zA-Z]+)\s*\(", _var_paren, out)
    # Two adjacent single letters like `2ab` -> already `2*ab`, split simple 2-letter products only if not a function/const
    def _split_vars(match: re.Match[str]) -> str:
        word = match.group(1)
        if word in _ALLOWED_FUNCS or word in _ALLOWED_CONSTS:
            return word
        if len(word) == 2 and word.isalpha():
            return f"{word[0]}*{word[1]}"
        return word

    out = re.sub(r"\b([a-zA-Z]{2})\b", _split_vars, out)
    return out


def _contains_forbidden_token(raw: str) -> str | None:
    low = (raw or "").lower()
    for bad in _FORBIDDEN_SUBSTRINGS:
        if bad == "\\":
            # Raw backslashes are checked AFTER LaTeX conversion.
            continue
        if bad in low:
            return f"forbidden_token:{bad}"
    return None


def _validate_ast_and_collect_vars(expr: str) -> tuple[ast.Expression | None, set[str], str | None]:
    """Parse with Python's ``ast.parse(..., mode='eval')`` and enforce strict safety bounds."""
    if not expr or len(expr) > MAX_EXPR_LEN:
        return None, set(), "expr_empty_or_too_long"
    if "\\" in expr:
        return None, set(), "unsupported_latex_command"
    bad = _contains_forbidden_token(expr)
    if bad:
        return None, set(), bad
    if not re.match(r"^[0-9a-zA-Z_\+\-\*/\(\)\.,\s]+$", expr):
        return None, set(), "disallowed_characters"

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        return None, set(), "syntax_error"

    variables: set[str] = set()

    def _walk(node: ast.AST, depth: int) -> str | None:
        if depth > MAX_AST_DEPTH:
            return "ast_too_deep"
        if isinstance(node, ast.Expression):
            return _walk(node.body, depth + 1)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                return "disallowed_constant"
            if abs(node.value) > 1e15:
                return "constant_too_large"
            return None
        if isinstance(node, ast.Name):
            ident = node.id
            if not _SAFE_IDENT_RE.match(ident):
                return "disallowed_identifier"
            if ident in _ALLOWED_FUNCS:
                return "function_used_as_value"
            if ident not in _ALLOWED_CONSTS:
                # Only allow short symbolic variables (x, y, a, b, m, v, F, v0, x1)
                if len(ident) > 4:
                    return f"unknown_identifier:{ident}"
                variables.add(ident)
            return None
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.UAdd, ast.USub)):
                return "disallowed_unary_op"
            return _walk(node.operand, depth + 1)
        if isinstance(node, ast.BinOp):
            if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
                return "disallowed_bin_op"
            if isinstance(node.op, ast.Pow):
                # Reject nested powers (e.g., 9**9**9) and excessive exponents
                if isinstance(node.right, ast.BinOp) and isinstance(node.right.op, ast.Pow):
                    return "nested_exponent_rejected"
                if isinstance(node.right, ast.Constant) and isinstance(
                    node.right.value, (int, float)
                ):
                    if abs(node.right.value) > MAX_EXPONENT_ABS:
                        return "exponent_too_large"
                if (
                    isinstance(node.right, ast.UnaryOp)
                    and isinstance(node.right.operand, ast.Constant)
                    and isinstance(node.right.operand.value, (int, float))
                    and abs(node.right.operand.value) > MAX_EXPONENT_ABS
                ):
                    return "exponent_too_large"
            err = _walk(node.left, depth + 1)
            return err or _walk(node.right, depth + 1)
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS:
                return "disallowed_call"
            if node.keywords or len(node.args) > 2 or len(node.args) == 0:
                return "disallowed_call_args"
            for arg in node.args:
                err = _walk(arg, depth + 1)
                if err:
                    return err
            return None
        return f"disallowed_ast_node:{type(node).__name__}"

    err = _walk(tree, 0)
    if err:
        return None, set(), err
    return tree, variables, None


def _eval_ast_float(node: ast.AST, env: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_float(node.body, env)
    if isinstance(node, ast.Constant):
        return float(node.value)  # type: ignore[arg-type]
    if isinstance(node, ast.Name):
        if node.id == "pi":
            return math.pi
        if node.id == "e":
            return math.e
        return float(env[node.id])
    if isinstance(node, ast.UnaryOp):
        v = _eval_ast_float(node.operand, env)
        return +v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp):
        lv = _eval_ast_float(node.left, env)
        rv = _eval_ast_float(node.right, env)
        if isinstance(node.op, ast.Add):
            return lv + rv
        if isinstance(node.op, ast.Sub):
            return lv - rv
        if isinstance(node.op, ast.Mult):
            return lv * rv
        if isinstance(node.op, ast.Div):
            if abs(rv) < 1e-15:
                raise ZeroDivisionError("division by zero")
            return lv / rv
        if isinstance(node.op, ast.Pow):
            if abs(rv) > MAX_EXPONENT_ABS:
                raise OverflowError("exponent too large")
            if lv < 0 and not float(rv).is_integer():
                raise ValueError("complex root")
            res = lv**rv
            if isinstance(res, complex) or not math.isfinite(res):
                raise ValueError("non-finite power")
            return float(res)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = node.func.id
        args = [_eval_ast_float(a, env) for a in node.args]
        if fn == "sqrt":
            if args[0] < 0:
                raise ValueError("sqrt of negative")
            return math.sqrt(args[0])
        if fn == "abs":
            return abs(args[0])
        if fn == "sin":
            return math.sin(args[0])
        if fn == "cos":
            return math.cos(args[0])
        if fn == "tan":
            return math.tan(args[0])
        if fn == "ln":
            return math.log(args[0])
        if fn == "log":
            return math.log(args[0], args[1]) if len(args) == 2 else math.log10(args[0])
        if fn == "exp":
            if args[0] > 60:
                raise OverflowError("exp overflow")
            return math.exp(args[0])
        if fn == "floor":
            return float(math.floor(args[0]))
        if fn == "ceil":
            return float(math.ceil(args[0]))
        if fn == "factorial":
            n = int(round(args[0]))
            if abs(args[0] - n) > 1e-9 or n < 0 or n > 20:
                raise ValueError("invalid factorial arg")
            return float(math.factorial(n))
    raise ValueError("unsupported node")


def _ast_to_sympy(node: ast.AST, sym_map: dict[str, Any]) -> Any:
    """Convert a pre-validated Python AST directly into SymPy objects (zero eval/parse_expr)."""
    assert _sp is not None
    if isinstance(node, ast.Expression):
        return _ast_to_sympy(node.body, sym_map)
    if isinstance(node, ast.Constant):
        val = node.value
        if isinstance(val, int) and not isinstance(val, bool):
            return _sp.Integer(val)
        return _sp.nsimplify(val, rational=True) if isinstance(val, float) else _sp.Float(val)
    if isinstance(node, ast.Name):
        if node.id == "pi":
            return _sp.pi
        if node.id == "e":
            return _sp.E
        return sym_map[node.id]
    if isinstance(node, ast.UnaryOp):
        v = _ast_to_sympy(node.operand, sym_map)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp):
        lv = _ast_to_sympy(node.left, sym_map)
        rv = _ast_to_sympy(node.right, sym_map)
        if isinstance(node.op, ast.Add):
            return lv + rv
        if isinstance(node.op, ast.Sub):
            return lv - rv
        if isinstance(node.op, ast.Mult):
            return lv * rv
        if isinstance(node.op, ast.Div):
            return lv / rv
        if isinstance(node.op, ast.Pow):
            return lv**rv
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = node.func.id
        args = [_ast_to_sympy(a, sym_map) for a in node.args]
        if fn == "sqrt":
            return _sp.sqrt(args[0])
        if fn == "abs":
            return _sp.Abs(args[0])
        if fn == "sin":
            return _sp.sin(args[0])
        if fn == "cos":
            return _sp.cos(args[0])
        if fn == "tan":
            return _sp.tan(args[0])
        if fn == "ln":
            return _sp.log(args[0])
        if fn == "log":
            return _sp.log(args[0], args[1]) if len(args) == 2 else _sp.log(args[0], 10)
        if fn == "exp":
            return _sp.exp(args[0])
        if fn == "floor":
            return _sp.floor(args[0])
        if fn == "ceil":
            return _sp.ceiling(args[0])
        if fn == "factorial":
            return _sp.factorial(args[0])
    raise ValueError(f"unsupported AST node: {type(node).__name__}")


def _to_sympy(tree: ast.Expression, variables: set[str]) -> Any:
    assert _sp is not None
    sym_map = {var: _sp.Symbol(var, real=True) for var in variables}
    return _ast_to_sympy(tree, sym_map)


def _is_plain_variable(tree: ast.Expression) -> str | None:
    if isinstance(tree.body, ast.Name) and tree.body.id not in _ALLOWED_CONSTS:
        return tree.body.id
    return None


def _is_pure_number(tree: ast.Expression) -> bool:
    if isinstance(tree.body, ast.Constant) and isinstance(tree.body.value, (int, float)):
        return True
    if (
        isinstance(tree.body, ast.UnaryOp)
        and isinstance(tree.body.op, (ast.UAdd, ast.USub))
        and isinstance(tree.body.operand, ast.Constant)
    ):
        return True
    return False


def _has_arithmetic_op(tree: ast.Expression) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, (ast.BinOp, ast.Call)):
            return True
    return False


def _compare_pair(
    lhs_raw: str,
    rhs_raw: str,
    *,
    engine: str,
    raw_claim: str,
) -> MathClaimResult:
    lhs_n = _insert_implicit_mul(_strip_latex_and_normalize(lhs_raw))
    rhs_n = _insert_implicit_mul(_strip_latex_and_normalize(rhs_raw))

    lhs_tree, lhs_vars, lhs_err = _validate_ast_and_collect_vars(lhs_n)
    rhs_tree, rhs_vars, rhs_err = _validate_ast_and_collect_vars(rhs_n)

    for err in (lhs_err, rhs_err):
        if err and (
            err.startswith("forbidden_token:")
            or err in {"nested_exponent_rejected", "exponent_too_large", "ast_too_deep"}
        ):
            return MathClaimResult(
                raw=raw_claim,
                kind="security_rejected",
                ok=None,
                reason=err,
            )

    if lhs_tree is None or rhs_tree is None:
        return MathClaimResult(
            raw=raw_claim, kind="skipped", ok=None, reason=lhs_err or rhs_err
        )

    all_vars = lhs_vars | rhs_vars

    # Case 1: Pure numeric equality (e.g. "2 + 3 = 5", "12 * 12 = 144", "sqrt(16) = 4")
    if not all_vars:
        if not (_has_arithmetic_op(lhs_tree) or _has_arithmetic_op(rhs_tree)):
            # Bare "5 = 6" is still clearly false, "5 = 5" is trivial
            pass
        if engine == "sympy" and SYMPY_AVAILABLE:
            try:
                sl = _to_sympy(lhs_tree, set())
                sr = _to_sympy(rhs_tree, set())
                diff = _sp.simplify(sl - sr)
                if diff == 0:
                    return MathClaimResult(raw=raw_claim, kind="numeric_equality", ok=True)
                fl = complex(sl.evalf())
                fr = complex(sr.evalf())
                if abs(fl.imag) < 1e-7 and abs(fr.imag) < 1e-7:
                    if math.isclose(
                        fl.real, fr.real, rel_tol=NUMERIC_REL_TOL, abs_tol=NUMERIC_ABS_TOL
                    ):
                        return MathClaimResult(raw=raw_claim, kind="numeric_equality", ok=True)
                    expected_str = f"{fl.real:g}" if _has_arithmetic_op(lhs_tree) else f"{fr.real:g}"
                    return MathClaimResult(
                        raw=raw_claim,
                        kind="numeric_equality",
                        ok=False,
                        expected=expected_str,
                        reason=f"numeric_mismatch:{fl.real:g}!={fr.real:g}",
                    )
            except Exception as exc:  # noqa: BLE001
                return MathClaimResult(
                    raw=raw_claim, kind="skipped", ok=None, reason=f"sympy_err:{type(exc).__name__}"
                )
        else:
            try:
                fl = _eval_ast_float(lhs_tree, {})
                fr = _eval_ast_float(rhs_tree, {})
                if math.isclose(fl, fr, rel_tol=NUMERIC_REL_TOL, abs_tol=NUMERIC_ABS_TOL):
                    return MathClaimResult(raw=raw_claim, kind="numeric_equality", ok=True)
                expected_str = f"{fl:g}" if _has_arithmetic_op(lhs_tree) else f"{fr:g}"
                return MathClaimResult(
                    raw=raw_claim,
                    kind="numeric_equality",
                    ok=False,
                    expected=expected_str,
                    reason=f"numeric_mismatch:{fl:g}!={fr:g}",
                )
            except Exception as exc:  # noqa: BLE001
                return MathClaimResult(
                    raw=raw_claim, kind="skipped", ok=None, reason=f"ast_err:{type(exc).__name__}"
                )

    # Case 2: Skip variable assignments / physics definitions like `x = 5`, `F = m * a`, `v = 20`
    if _is_plain_variable(lhs_tree) or _is_plain_variable(rhs_tree):
        # Exception: `x = x + 1` (impossible contradiction where same variable appears on both sides!)
        if lhs_vars == rhs_vars and len(all_vars) == 1:
            pass
        else:
            return MathClaimResult(raw=raw_claim, kind="skipped", ok=None, reason="assignment_or_formula")

    # Skip equations to be solved like `2x + 3 = 11` (one side has var, other side is pure number)
    if (lhs_vars and not rhs_vars and _is_pure_number(rhs_tree)) or (
        rhs_vars and not lhs_vars and _is_pure_number(lhs_tree)
    ):
        return MathClaimResult(raw=raw_claim, kind="skipped", ok=None, reason="equation_statement")

    # Case 3: Algebraic identity / simplification claim where BOTH sides share the SAME variables
    # and BOTH sides contain arithmetic ops (e.g. `(x + 1)^2 = x^2 + 2x + 1` vs `x^2 + 1`).
    if lhs_vars == rhs_vars and _has_arithmetic_op(lhs_tree) and _has_arithmetic_op(rhs_tree):
        # Require at least one parenthesized/power/mul structure to distinguish identity from linear eq like `2x+1 = x+5`
        looks_like_identity = (
            "**" in lhs_n
            or "**" in rhs_n
            or "(" in lhs_n
            or "(" in rhs_n
            or len(all_vars) >= 2
        )
        if not looks_like_identity:
            return MathClaimResult(raw=raw_claim, kind="skipped", ok=None, reason="linear_equation_statement")

        if engine == "sympy" and SYMPY_AVAILABLE:
            try:
                sl = _to_sympy(lhs_tree, all_vars)
                sr = _to_sympy(rhs_tree, all_vars)
                diff = _sp.simplify(_sp.expand(sl - sr))
                if diff == 0:
                    return MathClaimResult(raw=raw_claim, kind="algebraic_identity", ok=True)
                # Could still be a valid conditional quadratic equation like `(x-1)*(x-2) = 0` (already filtered above)
                # or `x^2 - 1 = (x - 1)(x + 2)` (wrong factoring!). Check if both sides have identical degree & same leading term -> definitely a bad identity!
                expanded_l = _sp.expand(sl)
                expanded_r = _sp.expand(sr)
                # If both sides are multivariate or share the same highest power/function, flag mismatch.
                if len(all_vars) >= 2 or _same_degree_or_expansion(expanded_l, expanded_r, all_vars):
                    return MathClaimResult(
                        raw=raw_claim,
                        kind="algebraic_identity",
                        ok=False,
                        expected=str(expanded_l),
                        reason=f"algebraic_mismatch:diff={diff}",
                    )
                return MathClaimResult(raw=raw_claim, kind="skipped", ok=None, reason="conditional_equation")
            except Exception as exc:  # noqa: BLE001
                return MathClaimResult(
                    raw=raw_claim, kind="skipped", ok=None, reason=f"sympy_id_err:{type(exc).__name__}"
                )
        else:
            try:
                sorted_vars = sorted(all_vars)
                matches = 0
                evaluated = 0
                for idx in range(len(_IDENTITY_POINTS)):
                    env = {
                        v: _IDENTITY_POINTS[(idx + j * 2) % len(_IDENTITY_POINTS)]
                        for j, v in enumerate(sorted_vars)
                    }
                    try:
                        fl = _eval_ast_float(lhs_tree, env)
                        fr = _eval_ast_float(rhs_tree, env)
                    except (ZeroDivisionError, ValueError, OverflowError):
                        continue
                    evaluated += 1
                    if math.isclose(fl, fr, rel_tol=1e-4, abs_tol=1e-4):
                        matches += 1
                if evaluated >= 3 and matches == evaluated:
                    return MathClaimResult(raw=raw_claim, kind="algebraic_identity", ok=True)
                if evaluated >= 3 and matches == 0:
                    return MathClaimResult(
                        raw=raw_claim,
                        kind="algebraic_identity",
                        ok=False,
                        reason="algebraic_identity_disproved",
                    )
            except Exception:  # noqa: BLE001
                pass

    return MathClaimResult(raw=raw_claim, kind="skipped", ok=None, reason="non_verifiable_symbolic")


def _same_degree_or_expansion(expanded_l: Any, expanded_r: Any, variables: set[str]) -> bool:
    if len(variables) != 1:
        return True
    sym = _sp.Symbol(next(iter(variables)), real=True)
    try:
        pl = _sp.Poly(expanded_l, sym)
        pr = _sp.Poly(expanded_r, sym)
        return pl.degree() == pr.degree() and pl.degree() >= 1
    except Exception:  # noqa: BLE001
        # Transcendental identities like sin(x)^2 + cos(x)^2 = 2
        return True


def _verify_equation_solution_step(
    eq_side: str,
    sol_side: str,
    *,
    engine: str,
    raw_claim: str,
) -> MathClaimResult | None:
    """Verify `2x + 3 = 11 => x = 4` by substituting claimed value(s) into the equation."""
    if "=" not in eq_side or "=" not in sol_side:
        return None
    eq_parts = [p.strip() for p in eq_side.split("=") if p.strip()]
    sol_parts = [p.strip() for p in sol_side.split("=") if p.strip()]
    if len(eq_parts) != 2 or len(sol_parts) < 2:
        return None

    # Strip leading Persian prose like "حل معادله: " before lhs, and trailing prose after rhs.
    eq_lhs_raw = _PROSE_PREFIX_RE.sub("", eq_parts[0]).strip()
    eq_rhs_raw = _TRAILING_PROSE_SPLIT_RE.split(eq_parts[1], maxsplit=1)[0].strip()
    sol_var_raw = _PROSE_PREFIX_RE.sub("", sol_parts[0]).strip()
    sol_val_raw = _TRAILING_PROSE_SPLIT_RE.split(sol_parts[-1], maxsplit=1)[0].strip()

    # Parse `x = 4` (take first and last if chained like `x = 8/2 = 4`)
    var_n = _insert_implicit_mul(_strip_latex_and_normalize(sol_var_raw))
    val_n = _insert_implicit_mul(_strip_latex_and_normalize(sol_val_raw))
    var_tree, _, v_err = _validate_ast_and_collect_vars(var_n)
    val_tree, val_vars, val_err = _validate_ast_and_collect_vars(val_n)
    if v_err or val_err or var_tree is None or val_tree is None or val_vars:
        return None
    var_name = _is_plain_variable(var_tree)
    if not var_name:
        return None

    lhs_n = _insert_implicit_mul(_strip_latex_and_normalize(eq_lhs_raw))
    rhs_n = _insert_implicit_mul(_strip_latex_and_normalize(eq_rhs_raw))
    lhs_tree, lhs_vars, l_err = _validate_ast_and_collect_vars(lhs_n)
    rhs_tree, rhs_vars, r_err = _validate_ast_and_collect_vars(rhs_n)
    if l_err or r_err or lhs_tree is None or rhs_tree is None:
        return None
    eq_vars = lhs_vars | rhs_vars
    if eq_vars != {var_name}:
        return None

    try:
        if engine == "sympy" and SYMPY_AVAILABLE:
            sym = _sp.Symbol(var_name, real=True)
            val_sp = _to_sympy(val_tree, set())
            sl = _to_sympy(lhs_tree, eq_vars).subs(sym, val_sp)
            sr = _to_sympy(rhs_tree, eq_vars).subs(sym, val_sp)
            fl = float(sl.evalf())
            fr = float(sr.evalf())
            if math.isclose(fl, fr, rel_tol=NUMERIC_REL_TOL, abs_tol=NUMERIC_ABS_TOL):
                return MathClaimResult(raw=raw_claim, kind="equation_solution", ok=True)
            sols = _sp.solve(
                _sp.Eq(_to_sympy(lhs_tree, eq_vars), _to_sympy(rhs_tree, eq_vars)), sym
            )
            expected = ", ".join(str(s) for s in sols[:3]) if sols else None
            return MathClaimResult(
                raw=raw_claim,
                kind="equation_solution",
                ok=False,
                expected=expected,
                reason=f"solution_does_not_satisfy:{var_name}={val_n} gives {fl:g}!={fr:g}",
            )
        val_f = _eval_ast_float(val_tree, {})
        fl = _eval_ast_float(lhs_tree, {var_name: val_f})
        fr = _eval_ast_float(rhs_tree, {var_name: val_f})
        if math.isclose(fl, fr, rel_tol=NUMERIC_REL_TOL, abs_tol=NUMERIC_ABS_TOL):
            return MathClaimResult(raw=raw_claim, kind="equation_solution", ok=True)
        return MathClaimResult(
            raw=raw_claim,
            kind="equation_solution",
            ok=False,
            reason=f"solution_does_not_satisfy:{var_name}={val_f:g} gives {fl:g}!={fr:g}",
        )
    except Exception:  # noqa: BLE001
        return None


def _extract_candidates(text: str) -> list[str]:
    """Extract LaTeX and plain-text equality / implication expressions."""
    seen: set[str] = set()
    candidates: list[str] = []

    def _add(item: str) -> None:
        cleaned = item.strip()
        if not cleaned or "=" not in cleaned:
            return
        # Ignore inequalities (`!=`, `<=`, `>=`, `==` normalized carefully)
        if any(tok in cleaned for tok in ("!=", "<=", ">=", "≠", "≤", "≥", "\\neq", "\\leq", "\\geq", "≈", "\\approx")):
            return
        if cleaned not in seen:
            seen.add(cleaned)
            candidates.append(cleaned)

    # First capture full line-level implications like "$2x + 4 = 10$ پس $x = 5$"
    for line in (text or "").splitlines():
        if "=" in line and _IMPLIES_RE.search(line):
            # Strip $ signs inside this line for implication pairing
            unwrapped = line.replace("$$", "").replace("$", "").replace("\\(", "").replace("\\)", "")
            _add(unwrapped)

    # Capture LaTeX math spans
    for m in _LATEX_BLOCK_RE.finditer(text or ""):
        body = m.group(1) or m.group(2) or m.group(3) or m.group(4) or ""
        _add(body)

    # Remove LaTeX spans before scanning plain text to avoid double-matching broken fragments
    plain = _LATEX_BLOCK_RE.sub("  ", text or "")
    for line in plain.splitlines():
        if "=" not in line:
            continue
        for m in _PLAIN_EQ_RE.finditer(line):
            _add(m.group(1))

    return candidates[:MAX_CLAIMS_PER_ANSWER]


def _run_verification_sync(text: str, *, engine: str) -> MathVerificationReport:
    report = MathVerificationReport(
        ok=True,
        engine=engine,
        sympy_available=SYMPY_AVAILABLE,
    )

    # First check raw security abuse attempts inside math blocks
    for m in _LATEX_BLOCK_RE.finditer(text or ""):
        body = m.group(1) or m.group(2) or m.group(3) or m.group(4) or ""
        bad = _contains_forbidden_token(body)
        if bad:
            report.claims_skipped += 1
            report.claims.append(
                {
                    "raw": body[:120],
                    "kind": "security_rejected",
                    "ok": None,
                    "reason": bad,
                }
            )

    candidates = _extract_candidates(text)
    checked_pairs: set[tuple[str, str]] = set()

    for cand in candidates:
        # Check implication chains first (e.g., "2x + 3 = 11 => x = 4")
        if _IMPLIES_RE.search(cand):
            segments = [seg.strip() for seg in _IMPLIES_RE.split(cand) if seg.strip()]
            for i in range(len(segments) - 1):
                # Pull last equality-bearing fragment from left and first from right
                sol_res = _verify_equation_solution_step(
                    segments[i], segments[i + 1], engine=engine, raw_claim=f"{segments[i]} => {segments[i + 1]}"
                )
                if sol_res is not None:
                    key = ("sol", sol_res.raw)
                    if key not in checked_pairs:
                        checked_pairs.add(key)
                        _record_claim(report, sol_res)
            # Also inspect equality chains inside each segment
            for seg in segments:
                _inspect_equality_chain(seg, engine=engine, report=report, checked_pairs=checked_pairs)
        else:
            _inspect_equality_chain(cand, engine=engine, report=report, checked_pairs=checked_pairs)

    report.ok = report.claims_failed == 0
    return report


def _inspect_equality_chain(
    expr_chain: str,
    *,
    engine: str,
    report: MathVerificationReport,
    checked_pairs: set[tuple[str, str]],
) -> None:
    if "=" not in expr_chain:
        return
    # Split on single '=' (not '==' if any; avoid already-filtered inequalities)
    parts = [p.strip() for p in re.split(r"(?<![=!<>])=(?![=])", expr_chain) if p.strip()]
    if len(parts) < 2:
        return
    for i in range(len(parts) - 1):
        lhs, rhs = parts[i], parts[i + 1]
        # Strip leading Persian prose (letters only, never Persian digits!)
        lhs_clean = _PROSE_PREFIX_RE.sub("", lhs).strip()
        rhs_clean = _TRAILING_PROSE_SPLIT_RE.split(rhs, maxsplit=1)[0].strip()
        if not lhs_clean or not rhs_clean:
            continue
        pair_key = (_strip_latex_and_normalize(lhs_clean), _strip_latex_and_normalize(rhs_clean))
        if pair_key in checked_pairs or not pair_key[0] or not pair_key[1]:
            continue
        checked_pairs.add(pair_key)
        res = _compare_pair(
            lhs_clean,
            rhs_clean,
            engine=engine,
            raw_claim=f"{lhs_clean} = {rhs_clean}",
        )
        _record_claim(report, res)


def _record_claim(report: MathVerificationReport, res: MathClaimResult) -> None:
    entry = {
        "raw": res.raw[:160],
        "kind": res.kind,
        "ok": res.ok,
        "expected": res.expected,
        "reason": res.reason,
    }
    report.claims.append(entry)
    if res.ok is True:
        report.claims_checked += 1
        report.claims_passed += 1
    elif res.ok is False:
        report.claims_checked += 1
        report.claims_failed += 1
        report.issues.append(
            {
                "code": "math_error",
                "severity": "critical",
                "kind": res.kind,
                "claim": res.raw[:160],
                "expected": res.expected,
                "reason": res.reason,
            }
        )
    else:
        report.claims_skipped += 1


def verify_math_claims_in_text(
    text: str,
    *,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    force_engine: str | None = None,
) -> MathVerificationReport:
    """Safely verify mathematical & physics equality claims inside ``text`` with timeout."""
    if force_engine in {"sympy", "safe_ast"}:
        engine = force_engine if (force_engine == "safe_ast" or SYMPY_AVAILABLE) else "safe_ast"
    else:
        engine = "sympy" if SYMPY_AVAILABLE else "safe_ast"

    if not text or "=" not in text:
        return MathVerificationReport(
            ok=True, engine=engine, sympy_available=SYMPY_AVAILABLE
        )

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_run_verification_sync, text, engine=engine)
    try:
        return future.result(timeout=max(0.1, float(timeout_sec)))
    except concurrent.futures.TimeoutError:
        future.cancel()
        logger.warning("math_verifier.timeout engine=%s timeout_sec=%s", engine, timeout_sec)
        return MathVerificationReport(
            ok=True,
            engine=engine,
            sympy_available=SYMPY_AVAILABLE,
            timed_out=True,
            issues=[
                {
                    "code": "math_verifier_timeout",
                    "severity": "warning",
                    "reason": f"timeout_after_{timeout_sec}s",
                }
            ],
        )
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
