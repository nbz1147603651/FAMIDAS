"""Cross-section quantities. Coordinates (y, z) are in metres, z upwards."""

import ast
import math
import operator


def number(value, label):
    if isinstance(value, bool):
        raise ValueError(f"{label} 应为数值")
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} 应为数值") from None
    if not math.isfinite(out):
        raise ValueError(f"{label} 不是有限数")
    return out


def positive(value, label):
    n = number(value, label)
    if n <= 0:
        raise ValueError(f"{label} 应大于零")
    return n


def polygon_properties(rings):
    """Integrate outer rings minus holes regardless of the source vertex winding."""
    total = [0.0] * 6
    for ring in rings:
        pts = ring["points"]
        if len(pts) < 3:
            raise ValueError("截面轮廓至少需要三个点")
        sums = [0.0] * 6
        for (y1, z1), (y2, z2) in zip(pts, pts[1:] + pts[:1]):
            c = y1 * z2 - y2 * z1
            terms = [c / 2, c * (y1 + y2) / 6, c * (z1 + z2) / 6,
                     c * (z1*z1 + z1*z2 + z2*z2) / 12,
                     c * (y1*y1 + y1*y2 + y2*y2) / 12,
                     c * (2*y1*z1 + y1*z2 + y2*z1 + 2*y2*z2) / 24]
            sums = [a + b for a, b in zip(sums, terms)]
        if abs(sums[0]) < 1e-12:
            if ring.get("hole"):  # Dormant cells at a solid diaphragm can collapse.
                continue
            raise ValueError("截面外轮廓面积为零")
        direction = math.copysign(1, sums[0]) * (-1 if ring.get("hole") else 1)
        total = [a + direction*b for a, b in zip(total, sums)]
    a, sy, sz, iy0, iz0, iyz0 = total
    positive(a, "截面面积")
    return {"area_m2": a, "cy_m": sy/a, "cz_m": sz/a,
            "iy_m4": positive(iy0 - sz*sz/a, "Iy"), "iz_m4": positive(iz0 - sy*sy/a, "Iz"),
            "iyz_m4": iyz0 - sy*sz/a}


def rectangle_properties(width, height):
    b, h = positive(width, "截面宽度"), positive(height, "截面高度")
    # Saint-Venant torsion constant of a solid rectangle (odd Fourier series).
    short, long = sorted((b, h))
    series = sum(math.tanh(n*math.pi*long/(2*short))/n**5 for n in range(1, 60, 2))
    j = long*short**3/3 * (1 - 192*short*series/(math.pi**5*long))
    return {"width_m": b, "height_m": h, "area_m2": b*h, "iy_m4": b*h**3/12,
            "iz_m4": h*b**3/12, "j_m4": j, "cy_m": 0.0, "cz_m": -h/2,
            "rings": [{"hole": False, "points": [[-b/2, 0], [b/2, 0], [b/2, -h], [-b/2, -h]]}]}


_OPERATIONS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
               ast.Div: operator.truediv, ast.UAdd: operator.pos, ast.USub: operator.neg}


def section_expression(expression, parameters):
    """Evaluate only the arithmetic and variable references used by V4 coordinate sections."""
    source = str(expression).strip()
    if not source or len(source) > 400:
        raise ValueError("截面表达式为空或过长")
    try:
        tree = ast.parse(source, mode="eval").body
    except (SyntaxError, RecursionError):
        raise ValueError(f"不支持的截面表达式 {source}") from None

    def calc(n):
        if isinstance(n, ast.Name) and n.id in parameters:
            return parameters[n.id]
        if isinstance(n, ast.Constant) and type(n.value) in (float, int):
            return n.value
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "sqrt"
                and len(n.args) == 1 and not n.keywords):
            return math.sqrt(calc(n.args[0]))
        if isinstance(n, ast.BinOp) and type(n.op) in _OPERATIONS:
            return _OPERATIONS[type(n.op)](calc(n.left), calc(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPERATIONS:
            return _OPERATIONS[type(n.op)](calc(n.operand))
        raise ValueError(f"不支持的截面表达式 {source}")

    try:
        return number(calc(tree), "截面坐标")
    except (ZeroDivisionError, OverflowError):
        raise ValueError(f"截面表达式求值失败 {source}") from None
