"""Local calculator and converter. Strict, bounded arithmetic; no eval or I/O."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from decimal import Decimal, DecimalException, localcontext, ROUND_HALF_EVEN

MAX_INPUT = 160
MAX_NODES = 64
MAX_DEPTH = 20
MAX_EXPONENT = 100
MAX_MAGNITUDE = 1000
NUMBER = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z")
CONVERT = re.compile(r"^\s*([+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?)\s*(.+?)\s*(?:\s+to\s+|\s+в\s+|->|→)\s*(.+?)\s*$", re.IGNORECASE)
CONSTANTS = {"pi": Decimal("3.1415926535897932384626433832795"),
             "e": Decimal("2.7182818284590452353602874713527")}


def checked(value):
    if not value.is_finite() or (value and abs(value.adjusted()) > MAX_MAGNITUDE):
        raise ValueError("Число выходит за допустимый диапазон.")
    return value


def evaluate(expression):
    if not isinstance(expression,str) or not expression.strip():
        raise ValueError("Введите выражение.")
    if len(expression) > MAX_INPUT:
        raise ValueError("Выражение слишком длинное.")
    source = expression.strip().replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**").replace(",", ".")
    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        raise ValueError("Проверьте выражение.") from None
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise ValueError("Выражение слишком сложное.")

    def visit(node, depth=0):
        if depth > MAX_DEPTH:
            raise ValueError("Слишком глубокое выражение.")
        if isinstance(node, ast.Constant) and type(node.value) in (int,float):
            token = ast.get_source_segment(source,node)
            if not token or not NUMBER.fullmatch(token):
                raise ValueError("Поддерживаются только десятичные числа.")
            return checked(Decimal(token))
        if isinstance(node, ast.Name) and node.id in CONSTANTS:
            return CONSTANTS[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            value = visit(node.operand,depth+1)
            return checked(-value if isinstance(node.op,ast.USub) else value)
        if isinstance(node,ast.BinOp):
            a,b = visit(node.left,depth+1),visit(node.right,depth+1)
            if isinstance(node.op,ast.Add): value=a+b
            elif isinstance(node.op,ast.Sub): value=a-b
            elif isinstance(node.op,ast.Mult): value=a*b
            elif isinstance(node.op,ast.Div): value=a/b
            elif isinstance(node.op,ast.Mod): value=a%b
            elif isinstance(node.op,ast.Pow):
                if abs(b)>MAX_EXPONENT:
                    raise ValueError("Степень ограничена диапазоном −100…100.")
                value=a**b
            else:
                raise ValueError("Операция не поддерживается.")
            return checked(value)
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and len(node.args)==1 and not node.keywords:
            name=node.func.id
            if name in ("sqrt","abs","round"):
                value=visit(node.args[0],depth+1)
                if name=="sqrt": return checked(value.sqrt())
                if name=="abs": return abs(value)
                return value.to_integral_value(rounding=ROUND_HALF_EVEN)
        raise ValueError("Недопустимый элемент выражения.")

    try:
        with localcontext() as ctx:
            ctx.prec=32; ctx.Emax=MAX_MAGNITUDE;ctx.Emin=-MAX_MAGNITUDE
            return checked(visit(tree.body))
    except DecimalException:
        raise ValueError("Недопустимое арифметическое действие (например, деление на ноль).") from None


@dataclass(frozen=True)
class Unit:
    dimension: str
    symbol: str
    factor: Decimal


UNITS={}

def _register(dimension, symbol, factor, *aliases):
    unit=Unit(dimension,symbol,Decimal(factor))
    for alias in (symbol,*aliases):
        UNITS[alias.casefold().replace(" ","")]=unit

# SI units, exact international definitions where available. PSI factor is rounded to 15 digits.
_register("length","mm","0.001","мм")
_register("length","cm","0.01","см")
_register("length","m","1","м")
_register("length","km","1000","км")
_register("length","in","0.0254","inch","дюйм")
_register("length","ft","0.3048","foot","фут")
_register("length","mi","1609.344","mile","миля")
_register("mass","g","0.001","г")
_register("mass","kg","1","кг")
_register("mass","t","1000","т")
_register("mass","lb","0.45359237","lbs","фунт")
_register("mass","oz","0.028349523125","унция")
_register("pressure","Pa","1","па")
_register("pressure","kPa","1000","кпа")
_register("pressure","MPa","1000000","мпа")
_register("pressure","bar","100000","бар")
_register("pressure","psi","6894.75729316836")
_register("pressure","atm","101325","атм")
_register("speed","m/s","1","м/с")
# Convert via km/h as base to keep the 3.6 ratio exact using Decimal division in conversion below.
_register("speed","km/h","1","км/ч","kph","kmh")
_register("speed","mph","1.609344","ми/ч")
_register("volume","ml","0.001","мл")
_register("volume","l","1","л","liter","litre")
_register("volume","m3","1000","м3","м³","m³")
_register("volume","gal_us","3.785411784","usgal")
for i,symbol in enumerate(("B","KB","MB","GB","TB")):
    russian=("байт","кб","мб","гб","тб")[i]
    _register("data",symbol,str(1000**i),russian)
for i,symbol in enumerate(("KiB","MiB","GiB","TiB"),1):
    russian=("киб","миб","гиб","тиб")[i-1]
    _register("data",symbol,str(1024**i),russian)
_register("temperature","°C","1","c","ц","°с")
_register("temperature","°F","1","f","ф","°ф")
_register("temperature","K","1","к","kelvin")


def _unit(raw):
    found=UNITS.get(raw.casefold().replace(" ",""))
    if not found:
        raise ValueError("Неизвестная единица измерения.")
    return found


def convert(expression):
    if not expression.strip():
        raise ValueError("Введите число, единицу и направление перевода.")
    if len(expression)>MAX_INPUT:
        raise ValueError("Запрос слишком длинный.")
    match=CONVERT.fullmatch(expression)
    if not match:
        raise ValueError("Формат: 25 psi to bar или 25 psi в bar.")
    raw,source,target=match.groups()
    u1,u2=_unit(source),_unit(target)
    if u1.dimension!=u2.dimension:
        raise ValueError("Нельзя переводить единицы разных величин.")
    try:
        with localcontext() as ctx:
            ctx.prec=32;ctx.Emax=MAX_MAGNITUDE;ctx.Emin=-MAX_MAGNITUDE
            x=checked(Decimal(raw.replace(",",".")))
            if u1.dimension=="temperature":
                # Validate against explicit absolute-zero boundaries prior to affine conversion.
                minimum={"°C":Decimal("-273.15"),"°F":Decimal("-459.67"),"K":Decimal(0)}[u1.symbol]
                if x<minimum: raise ValueError("Температура ниже абсолютного нуля.")
                c=x if u1.symbol=="°C" else ((x-32)*5/9 if u1.symbol=="°F" else x-Decimal("273.15"))
                y=c if u2.symbol=="°C" else (c*9/5+32 if u2.symbol=="°F" else c+Decimal("273.15"))
            elif u1.dimension=="speed":
                y=x*(Decimal("3.6") if u1.symbol=="m/s" else u1.factor)/(Decimal("3.6") if u2.symbol=="m/s" else u2.factor)
            else:
                y=x*u1.factor/u2.factor
            return checked(y),u2.symbol
    except DecimalException:
        raise ValueError("Число выходит за допустимый диапазон.") from None


def format_number(value):
    if not value:
        return "0"
    # 12 significant digits, consistent display/copy and bounded output length.
    with localcontext() as ctx:
        ctx.prec=12;ctx.Emax=MAX_MAGNITUDE+1;ctx.Emin=-MAX_MAGNITUDE-12
        value=(+value).normalize()
        if -6<=value.adjusted()<12:
            return format(value,"f")
        return format(value,"E").replace("E+","e+").replace("E-","e-")


@dataclass(frozen=True)
class ToolResult:
    title: str
    value: str = ""
    copy_text: str = ""
    detail: str = ""
    error: str = ""


def query_tool(query):
    raw=query.strip()
    head,sep,tail=raw.partition(":")
    if raw.startswith("=") or (sep and head.strip().casefold() in ("calc","счет","счёт","кальк")):
        expr=raw[1:].strip() if raw.startswith("=") else tail.strip()
        helptext="Пример: = (1500*15/100) · sqrt(81) · 2^8 · % — остаток"
        if not expr: return ToolResult("Калькулятор",detail=helptext)
        try:
            output=format_number(evaluate(expr))
            return ToolResult("Калькулятор",output,output,"Enter — копировать результат · округление до 12 значащих цифр")
        except (ValueError,DecimalException) as exc:
            return ToolResult("Калькулятор",detail=helptext,error=str(exc))
    if sep and head.strip().casefold() in ("conv","convert","конв","перевод"):
        expression=tail.strip()
        helptext="Пример: conv: 25 psi to bar · conv: 70 км/ч в м/с"
        if not expression: return ToolResult("Конвертер",detail=helptext)
        try:
            value,symbol=convert(expression); output=format_number(value)+" "+symbol
            return ToolResult("Конвертер",output,output,"Enter — копировать результат · округление до 12 значащих цифр")
        except (ValueError,DecimalException) as exc:
            return ToolResult("Конвертер",detail=helptext,error=str(exc))
    return None
