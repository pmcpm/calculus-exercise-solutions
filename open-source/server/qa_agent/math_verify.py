"""Optional, exact local checks for *structured* coefficients. No eval/parser or model call.

This is an internal verification aid, not a seventh search tool, a general
prover, a formatter or a reason to suppress an answer. 'match' applies only
to the stated calculation, e.g. substitution does not prove a general solution.
Coefficients are in ascending powers. Rational inputs: int, '3/5' or '0.25'.
"""
from __future__ import annotations

from fractions import Fraction as F
from math import factorial
import re

_RATIONAL = re.compile(r"[+-]?\d{1,36}(?:/\d{1,36}|\.\d{1,36})?\Z", re.ASCII)


def _q(value):
    if type(value) is int and value.bit_length() <= 120:
        return F(value)
    if type(value) is str and len(value) <= 74 and _RATIONAL.fullmatch(value):
        return F(value)
    raise ValueError("expected short rational")


def _poly(values, limit=33):
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= limit:
        raise ValueError("expected bounded coefficient array")
    return [_q(v) for v in values]


def _trim(a):
    result = list(a)
    while len(result)>1 and not result[-1]:
        result.pop()
    return result


def _out(actual, expected, scope, *, scalar=False):
    actual, expected = (actual,expected) if scalar else (_trim(actual),_trim(expected))
    fmt = str if scalar else lambda x: [str(v) for v in x]
    return {"status":"match" if actual == expected else "mismatch", "scope":scope,
            "computed":fmt(actual),"claimed":fmt(expected)}


def _ode(data):
    a = _poly(data["operator"], 13)  # a_0*y + a_1*y' + ...
    if not any(a):
        raise ValueError("operator is zero")
    b = _poly(data["candidate_poly"])
    rhs, rate = _poly(data["rhs_poly"]), _q(data.get("exp_rate",0))
    result = [F(0)]*len(b)
    # If y=q(x)e^(rate*x), then y'=(q'+rate*q)e^(rate*x).
    for coefficient in a:
        result = [r + coefficient*q for r,q in zip(result,b)]
        b = [rate*q + ((k+1)*b[k+1] if k+1 < len(b) else 0) for k,q in enumerate(b)]
    return _out(result,rhs,"代回常系数微分方程；仅验证所给解满足方程")


def _integral(data):
    p = _poly(data["integrand"])
    left,right = _q(data["lower"]),_q(data["upper"])
    actual = sum(c*(right**(i+1)-left**(i+1))/(i+1) for i,c in enumerate(p))
    return _out(actual,_q(data["claimed_value"]),"有向上下限内的多项式定积分",scalar=True)


def _vieta(data):
    polynomial = _trim(_poly(data["polynomial"],17))
    if len(polynomial)<=1:
        raise ValueError("expected non-constant polynomial")
    roots = _poly(data["roots"],16)
    actual = [polynomial[-1]]
    for root in roots:
        res = [F(0)]*(len(actual)+1)
        for i,c in enumerate(actual):
            res[i]-=root*c
            res[i+1]+=c
        actual=res
    return _out(actual,polynomial,"比较按所列有理根（含重数）展开所得的全部系数")


def _basis(kind,k):
    if kind=="exp":
        return F(1,factorial(k))
    if kind=="sin":
        return F((-1)**((k-1)//2),factorial(k)) if k%2 else F(0)
    if kind=="cos":
        return F((-1)**(k//2),factorial(k)) if k%2==0 else F(0)
    if kind=="log1p":
        return F((-1)**(k+1),k) if k else F(0)
    if kind=="atan":
        return F((-1)**((k-1)//2),k) if k%2 else F(0)
    if kind=="one_over_one_minus_x":
        return F(1)
    raise ValueError("unsupported basis")


def _taylor(data):
    claimed = _poly(data["claimed_coefficients"],21)
    terms = data["terms"]  # sum c_j F_j(scale_j*x) + polynomial(x)
    if not isinstance(terms,list) or len(terms)>12:
        raise ValueError("unsupported expansion")
    poly = _poly(data.get("polynomial",[0]),21)
    actual = [poly[k] if k<len(poly) else F(0) for k in range(len(claimed))]
    for t in terms:
        if not isinstance(t,dict):
            raise ValueError("invalid term")
        c,s = _q(t.get("coefficient",1)),_q(t.get("scale",1))
        for k in range(len(actual)):
            actual[k]+=c*s**k*_basis(t["basis"],k)
    result = _out(actual,claimed,"零点展开至给定阶数的系数")
    result["through_degree"] = len(claimed)-1
    return result


_CHECKS = {"ode_exp_poly":_ode,"definite_polynomial_integral":_integral,
           "vieta_rational_roots":_vieta,"maclaurin":_taylor}


def verify_math_expr(check):
    """Pure calculation for explicit inputs only; never tries to extract math heuristically from prose."""
    if not isinstance(check,dict) or not isinstance(check.get("kind"),str) or check["kind"] not in _CHECKS:
        return {"status":"unsupported"}
    try:
        return _CHECKS[check["kind"]](check)
    except (TypeError,ValueError,KeyError,ZeroDivisionError,OverflowError):
        return {"status":"invalid_input","scope":"需要该核算类型的完整有理数参数"}
