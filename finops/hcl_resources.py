"""Read resources from Terraform files without running Terraform.

python-hcl2 parses the files; this module evaluates the small part of the
HCL expression language that sizing and tagging attributes use:

    literals, string templates, var.*, local.*, count.index, each.key/value,
    path.module, object and tuple literals, arithmetic, comparisons,
    conditionals, and these functions: merge lookup length lower upper concat
    contains coalesce tostring tonumber tobool min max join keys values
    toset tolist tomap try format

Local modules (source = "./..." or "../...") are followed, with their inputs,
count and for_each. Anything that is only known after apply (resource
attributes, data sources) evaluates to UNKNOWN. Evaluation is lazy: only the
attributes the cost model asks for are evaluated, and an expression outside
the subset raises HclError naming the file and attribute, so the estimate
fails loudly instead of pricing something as zero.

See docs/adr/0001-estimate-from-terraform-files.md for why this reads the
files instead of a plan.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import hcl2


class HclError(Exception):
    """An expression or configuration this reader cannot evaluate."""


class _Unknown:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "UNKNOWN"


UNKNOWN = _Unknown()
_MISSING = object()


# ---------------------------------------------------------------------------
# Expression parser (recursive descent) -> small AST of tuples
# ---------------------------------------------------------------------------


class _Parser:
    def __init__(self, text: str):
        self.s = text
        self.i = 0

    # -- low level ---------------------------------------------------------

    def ws(self) -> None:
        while self.i < len(self.s):
            c = self.s[self.i]
            if c in " \t\r\n":
                self.i += 1
            elif c == "#" or self.s.startswith("//", self.i):
                while self.i < len(self.s) and self.s[self.i] != "\n":
                    self.i += 1
            else:
                return

    def peek(self, tok: str) -> bool:
        self.ws()
        return self.s.startswith(tok, self.i)

    def eat(self, tok: str) -> bool:
        if self.peek(tok):
            self.i += len(tok)
            return True
        return False

    def expect(self, tok: str) -> None:
        if not self.eat(tok):
            raise HclError(f"expected {tok!r} at position {self.i} in {self.s!r}")

    def ident(self) -> str | None:
        self.ws()
        j = self.i
        if j < len(self.s) and (self.s[j].isalpha() or self.s[j] == "_"):
            while j < len(self.s) and (self.s[j].isalnum() or self.s[j] in "_-"):
                j += 1
            name = self.s[self.i : j]
            self.i = j
            return name
        return None

    # -- grammar -----------------------------------------------------------

    def parse(self):
        node = self.expr()
        self.ws()
        if self.i != len(self.s):
            raise HclError(f"unexpected text {self.s[self.i :]!r} in {self.s!r}")
        return node

    def expr(self):
        cond = self.binary(0)
        if self.eat("?"):
            a = self.expr()
            self.expect(":")
            b = self.expr()
            return ("cond", cond, a, b)
        return cond

    _LEVELS = [["||"], ["&&"], ["==", "!="], ["<=", ">=", "<", ">"], ["+", "-"], ["*", "/", "%"]]

    def binary(self, level: int):
        if level == len(self._LEVELS):
            return self.unary()
        left = self.binary(level + 1)
        while True:
            for op in self._LEVELS[level]:
                # "=>" and "==" must not be read as "=" or ">"; "-" must not eat "->".
                if self.peek(op) and not (op in ("<", ">") and self.s.startswith(op + "=", self.i)):
                    self.i += len(op)
                    left = ("bin", op, left, self.binary(level + 1))
                    break
            else:
                return left

    def unary(self):
        if self.peek("!") and not self.peek("!="):
            self.i += 1
            return ("not", self.unary())
        if self.eat("-"):
            return ("neg", self.unary())
        return self.postfix(self.primary())

    def postfix(self, node):
        while True:
            if self.peek(".*") or self.peek("[*]"):
                raise HclError(f"splat expressions are not supported: {self.s!r}")
            if self.eat("."):
                self.ws()
                name = self.ident()
                if name is None:
                    j = self.i
                    while j < len(self.s) and self.s[j].isdigit():
                        j += 1
                    if j == self.i:
                        raise HclError(f"bad attribute access in {self.s!r}")
                    name, self.i = int(self.s[self.i : j]), j
                node = ("get", node, ("lit", name))
            elif self.eat("["):
                key = self.expr()
                self.expect("]")
                node = ("get", node, key)
            else:
                return node

    def primary(self):
        self.ws()
        if self.i >= len(self.s):
            raise HclError(f"unexpected end of expression {self.s!r}")
        c = self.s[self.i]
        if c == '"':
            return self.template()
        if c.isdigit():
            j = self.i
            while j < len(self.s) and (self.s[j].isdigit() or self.s[j] in ".eE"):
                j += 1
            text, self.i = self.s[self.i : j], j
            return ("lit", float(text) if any(ch in text for ch in ".eE") else int(text))
        if self.eat("("):
            node = self.expr()
            self.expect(")")
            return node
        if self.eat("["):
            if self.peek("for "):
                raise HclError(f"for expressions are not supported: {self.s!r}")
            items = []
            while not self.eat("]"):
                items.append(self.expr())
                self.eat(",")
            return ("tuple", items)
        if self.eat("{"):
            if self.peek("for "):
                raise HclError(f"for expressions are not supported: {self.s!r}")
            pairs = []
            while not self.eat("}"):
                self.ws()
                if self.s[self.i] == '"':
                    key = self.template()
                elif self.eat("("):
                    key = self.expr()
                    self.expect(")")
                else:
                    name = self.ident()
                    if name is None:
                        raise HclError(f"bad object key in {self.s!r}")
                    key = ("lit", name)
                if not (self.eat("=") or self.eat(":")):
                    raise HclError(f"expected = in object in {self.s!r}")
                pairs.append((key, self.expr()))
                self.eat(",")
            return ("object", pairs)
        name = self.ident()
        if name is None:
            raise HclError(f"unexpected {c!r} in {self.s!r}")
        if name in ("true", "false"):
            return ("lit", name == "true")
        if name == "null":
            return ("lit", None)
        if self.peek("("):
            self.i += 1
            args = []
            while not self.eat(")"):
                args.append(self.expr())
                if self.eat("..."):
                    raise HclError(f"argument expansion is not supported: {self.s!r}")
                self.eat(",")
            return ("call", name, args)
        return ("ref", name)

    def template(self):
        self.expect('"')
        parts: list = []
        buf: list[str] = []
        while True:
            if self.i >= len(self.s):
                raise HclError(f"unterminated string in {self.s!r}")
            c = self.s[self.i]
            if c == '"':
                self.i += 1
                break
            if c == "\\":
                nxt = self.s[self.i + 1]
                buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "r": "\r"}.get(nxt, "\\" + nxt))
                self.i += 2
            elif self.s.startswith("$${", self.i) or self.s.startswith("%%{", self.i):
                buf.append(self.s[self.i + 1 : self.i + 3])
                self.i += 3
            elif self.s.startswith("${", self.i):
                if buf:
                    parts.append(("lit", "".join(buf)))
                    buf = []
                self.i += 2
                self.eat("~")
                parts.append(self.expr())
                self.eat("~")
                self.expect("}")
            elif self.s.startswith("%{", self.i):
                raise HclError(f"template directives are not supported: {self.s!r}")
            else:
                buf.append(c)
                self.i += 1
        if buf or not parts:
            parts.append(("lit", "".join(buf)))
        return parts[0] if len(parts) == 1 and parts[0][0] == "lit" else ("template", parts)


def parse_expression(text: str):
    return _Parser(text).parse()


def _from_hcl2(value: Any):
    """Turn a python-hcl2 value into an AST node."""
    if isinstance(value, bool) or value is None or isinstance(value, int | float):
        return ("lit", value)
    if isinstance(value, str):
        if value.startswith('"'):
            return parse_expression(value)
        if value.startswith("${") and value.endswith("}"):
            return parse_expression(value[2:-1])
        return parse_expression(value)
    if isinstance(value, list):
        return ("tuple", [_from_hcl2(v) for v in value])
    if isinstance(value, dict):
        return ("object", [(("lit", _unquote(k)), _from_hcl2(v)) for k, v in value.items() if not k.startswith("__")])
    raise HclError(f"unexpected value from parser: {value!r}")


def _unquote(name: str) -> str:
    return name[1:-1] if len(name) >= 2 and name[0] == name[-1] == '"' else name


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


def _is_unknown(*values) -> bool:
    return any(v is UNKNOWN for v in values)


def _fn_merge(*maps):
    out: dict = {}
    for m in maps:
        if m is None:
            continue
        if not isinstance(m, dict):
            raise HclError(f"merge() expects maps, got {m!r}")
        out.update(m)
    return out


def _fn_lookup(mapping, key, *default):
    if key in mapping:
        return mapping[key]
    if default:
        return default[0]
    raise HclError(f"lookup(): no key {key!r} and no default")


def _fn_format(fmt, *args):
    out, it = [], iter(args)
    i = 0
    while i < len(fmt):
        if fmt[i] == "%" and i + 1 < len(fmt):
            spec = fmt[i + 1]
            if spec == "%":
                out.append("%")
            elif spec in "sdv":
                out.append(str(next(it)))
            else:
                raise HclError(f"format verb %{spec} is not supported")
            i += 2
        else:
            out.append(fmt[i])
            i += 1
    return "".join(out)


_FUNCTIONS = {
    "merge": _fn_merge,
    "lookup": _fn_lookup,
    "length": lambda v: len(v),
    "lower": lambda s: s.lower(),
    "upper": lambda s: s.upper(),
    "concat": lambda *ls: [x for seq in ls for x in seq],
    "contains": lambda seq, v: v in seq,
    "coalesce": lambda *vs: next((v for v in vs if v not in (None, "")), None),
    "tostring": lambda v: v if isinstance(v, str) or v is None else str(v).lower() if isinstance(v, bool) else str(v),
    "tonumber": lambda v: v if isinstance(v, int | float) or v is None else (float(v) if "." in v else int(v)),
    "tobool": lambda v: v if isinstance(v, bool) or v is None else {"true": True, "false": False}[v],
    "min": lambda *vs: min(vs),
    "max": lambda *vs: max(vs),
    "join": lambda sep, seq: sep.join(seq),
    "keys": lambda m: sorted(m.keys()),
    "values": lambda m: [m[k] for k in sorted(m.keys())],
    "toset": lambda seq: sorted(set(seq), key=str),
    "tolist": lambda seq: list(seq),
    "tomap": lambda m: dict(m),
    "format": _fn_format,
    "floor": lambda v: math.floor(v),
    "ceil": lambda v: math.ceil(v),
}


@dataclass
class Scope:
    """Where an expression is evaluated: one module instance, maybe one count/each."""

    module: ModuleInstance
    count_index: int | None = None
    each_key: Any = _MISSING
    each_value: Any = _MISSING


def evaluate(node, scope: Scope):
    kind = node[0]
    if kind == "lit":
        return node[1]
    if kind == "template":
        parts = [evaluate(p, scope) for p in node[1]]
        if _is_unknown(*parts):
            return UNKNOWN
        return "".join(_to_template_str(p) for p in parts)
    if kind == "tuple":
        return [evaluate(n, scope) for n in node[1]]
    if kind == "object":
        out = {}
        for k, v in node[1]:
            key = evaluate(k, scope)
            if _is_unknown(key):
                return UNKNOWN
            out[str(key)] = evaluate(v, scope)
        return out
    if kind == "ref":
        return _resolve_root(node[1], scope)
    if kind == "get":
        base = node[1]
        # var.x, local.x, count.index, each.key ... are resolved as a pair.
        if base[0] == "ref" and base[1] in ("var", "local", "count", "each", "path"):
            key = evaluate(node[2], scope)
            return _resolve_special(base[1], key, scope)
        obj = evaluate(base, scope)
        key = evaluate(node[2], scope)
        if _is_unknown(obj, key):
            return UNKNOWN
        try:
            return obj[key] if not isinstance(obj, list) else obj[int(key)]
        except (KeyError, IndexError, TypeError) as err:
            raise HclError(f"cannot read [{key!r}] of {obj!r}") from err
    if kind == "call":
        name, args = node[1], node[2]
        if name == "try":
            for a in args:
                try:
                    return evaluate(a, scope)
                except HclError:
                    continue
            raise HclError("try(): no argument could be evaluated")
        if name not in _FUNCTIONS:
            raise HclError(f"function {name}() is not supported by the estimator")
        values = [evaluate(a, scope) for a in args]
        if _contains_unknown(values):
            return UNKNOWN
        try:
            return _FUNCTIONS[name](*values)
        except HclError:
            raise
        except Exception as err:  # wrong argument types and similar
            raise HclError(f"{name}({values!r}) failed: {err}") from err
    if kind == "cond":
        c = evaluate(node[1], scope)
        if _is_unknown(c):
            return UNKNOWN
        return evaluate(node[2] if c else node[3], scope)
    if kind == "not":
        v = evaluate(node[1], scope)
        return UNKNOWN if _is_unknown(v) else not v
    if kind == "neg":
        v = evaluate(node[1], scope)
        return UNKNOWN if _is_unknown(v) else -v
    if kind == "bin":
        return _binary(node[1], evaluate(node[2], scope), evaluate(node[3], scope))
    raise HclError(f"unknown node {kind}")


def _contains_unknown(value) -> bool:
    if value is UNKNOWN:
        return True
    if isinstance(value, list):
        return any(_contains_unknown(v) for v in value)
    if isinstance(value, dict):
        return any(_contains_unknown(v) for v in value.values())
    return False


def _to_template_str(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if value is None or isinstance(value, dict | list):
        raise HclError(f"cannot use {value!r} in a string template")
    return str(value)


def _binary(op: str, a, b):
    if op in ("&&", "||"):
        if _is_unknown(a, b):
            return UNKNOWN
        return (a and b) if op == "&&" else (a or b)
    if _is_unknown(a, b):
        return UNKNOWN
    try:
        result = {
            "==": lambda: a == b,
            "!=": lambda: a != b,
            "<": lambda: a < b,
            ">": lambda: a > b,
            "<=": lambda: a <= b,
            ">=": lambda: a >= b,
            "+": lambda: a + b,
            "-": lambda: a - b,
            "*": lambda: a * b,
            "/": lambda: a / b,
            "%": lambda: a % b,
        }[op]()
    except TypeError as err:
        raise HclError(f"{a!r} {op} {b!r}: {err}") from err
    if isinstance(result, float) and result.is_integer() and op != "/":
        return int(result)
    return result


def _resolve_root(name: str, scope: Scope):
    # Bare names: resource types, module, data. All only known after apply.
    if name in ("module", "data") or "_" in name:
        return UNKNOWN
    raise HclError(f"unknown reference {name!r}")


def _resolve_special(kind: str, key, scope: Scope):
    mod = scope.module
    if kind == "var":
        return mod.variable(key)
    if kind == "local":
        return mod.local(key)
    if kind == "count":
        if key != "index" or scope.count_index is None:
            raise HclError("count.index used outside a resource with count")
        return scope.count_index
    if kind == "each":
        value = scope.each_key if key == "key" else scope.each_value if key == "value" else _MISSING
        if value is _MISSING:
            raise HclError("each.key / each.value used outside a resource with for_each")
        return value
    if kind == "path":
        return str(mod.directory) if key == "module" else str(mod.root_dir)
    raise HclError(f"unknown reference {kind}.{key}")


# ---------------------------------------------------------------------------
# Modules and resources
# ---------------------------------------------------------------------------


@dataclass
class Block:
    """A resource (or nested) block body, evaluated lazily."""

    body: dict
    scope: Scope
    where: str

    def has(self, name: str) -> bool:
        return name in self.body

    def attr(self, name: str, default: Any = _MISSING):
        if name not in self.body:
            if default is _MISSING:
                raise HclError(f"{self.where}: attribute {name!r} is not set")
            return default
        try:
            return evaluate(_from_hcl2(self.body[name]), self.scope)
        except HclError as err:
            raise HclError(f"{self.where}.{name}: {err}") from err

    def known(self, name: str, default: Any = _MISSING):
        """Like attr(), but the value must be known before apply."""
        value = self.attr(name, default)
        if _contains_unknown(value):
            raise HclError(f"{self.where}.{name} is only known after apply; the estimator needs a value from code")
        return value

    def blocks(self, name: str) -> list[Block]:
        raw = self.body.get(name, [])
        if isinstance(raw, dict):
            raw = [raw]
        return [Block(b, self.scope, f"{self.where}.{name}") for b in raw if isinstance(b, dict)]


@dataclass
class Resource:
    address: str
    type: str
    name: str
    block: Block
    file: str

    @property
    def count_known(self) -> bool:
        """False when count or for_each is only known after apply."""
        return not self.address.endswith("[*]")


@dataclass
class ModuleInstance:
    directory: Path
    root_dir: Path
    address: str  # "" for root, "module.a" or 'module.a["x"]' ...
    inputs: dict[str, Any] = field(default_factory=dict)  # name -> (node, scope) or plain value
    _files: list[tuple[str, dict]] = field(default_factory=list)
    _vars: dict[str, dict] = field(default_factory=dict)
    _locals: dict[str, Any] = field(default_factory=dict)
    _var_cache: dict[str, Any] = field(default_factory=dict)
    _local_cache: dict[str, Any] = field(default_factory=dict)
    _evaluating: set = field(default_factory=set)

    def load(self) -> ModuleInstance:
        for path in sorted(self.directory.glob("*.tf")):
            try:
                with path.open(encoding="utf-8") as fh:
                    data = hcl2.load(fh)
            except Exception as err:  # python-hcl2 raises lark errors
                raise HclError(f"{path}: cannot parse: {err}") from err
            self._files.append((path.name, data))
            for var_block in data.get("variable", []):
                for name, body in var_block.items():
                    if not name.startswith("__"):
                        self._vars[_unquote(name)] = body
            for local_block in data.get("locals", []):
                for name, value in local_block.items():
                    if not name.startswith("__"):
                        self._locals[name] = value
        return self

    # -- values ------------------------------------------------------------

    def variable(self, name: str):
        if name in self._var_cache:
            return self._var_cache[name]
        if name not in self._vars:
            raise HclError(f"{self.label}: variable {name!r} is not declared")
        if name in self.inputs:
            value = self.inputs[name]
            if isinstance(value, tuple) and len(value) == 2 and isinstance(value[1], Scope):
                value = evaluate(value[0], value[1])
        elif "default" in self._vars[name]:
            value = evaluate(_from_hcl2(self._vars[name]["default"]), Scope(self))
        else:
            raise HclError(f"{self.label}: variable {name!r} has no value and no default")
        self._var_cache[name] = value
        return value

    def local(self, name: str):
        if name in self._local_cache:
            return self._local_cache[name]
        if name not in self._locals:
            raise HclError(f"{self.label}: local {name!r} is not defined")
        if name in self._evaluating:
            raise HclError(f"{self.label}: local {name!r} refers to itself")
        self._evaluating.add(name)
        try:
            value = evaluate(_from_hcl2(self._locals[name]), Scope(self))
        except HclError as err:
            raise HclError(f"{self.label}: local.{name}: {err}") from err
        finally:
            self._evaluating.discard(name)
        self._local_cache[name] = value
        return value

    @property
    def label(self) -> str:
        return self.address or "root module"

    # -- expansion ---------------------------------------------------------

    def _expand(self, body: dict, where: str):
        """Yield (key suffix, Scope) for each instance of a block with count/for_each."""
        base = Scope(self)
        if "count" in body:
            count = Block(body, base, where).attr("count")
            if count is UNKNOWN:
                # Known only after apply (e.g. length of a module output).
                # Kept as one entry; the cost model refuses to price it.
                yield "[*]", Scope(self, count_index=UNKNOWN)
                return
            if not isinstance(count, int | float) or count < 0:
                raise HclError(f"{where}.count must be a whole number, got {count!r}")
            for i in range(int(count)):
                yield f"[{i}]", Scope(self, count_index=i)
        elif "for_each" in body:
            items = Block(body, base, where).attr("for_each")
            if _contains_unknown(items):
                yield "[*]", Scope(self, each_key=UNKNOWN, each_value=UNKNOWN)
                return
            pairs = items.items() if isinstance(items, dict) else ((v, v) for v in items)
            for k, v in sorted(pairs, key=lambda kv: str(kv[0])):
                yield f'["{k}"]', Scope(self, each_key=k, each_value=v)
        else:
            yield "", base

    def resources(self) -> list[Resource]:
        out: list[Resource] = []
        prefix = f"{self.address}." if self.address else ""
        for filename, data in self._files:
            for res_block in data.get("resource", []):
                for rtype, named in res_block.items():
                    if rtype.startswith("__"):
                        continue
                    for rname, body in named.items():
                        if rname.startswith("__"):
                            continue
                        rtype_, rname_ = _unquote(rtype), _unquote(rname)
                        where = f"{prefix}{rtype_}.{rname_}"
                        for suffix, scope in self._expand(body, where):
                            out.append(
                                Resource(
                                    address=f"{where}{suffix}",
                                    type=rtype_,
                                    name=rname_,
                                    block=Block(body, scope, f"{where}{suffix}"),
                                    file=str(self.directory / filename),
                                )
                            )
            for mod_block in data.get("module", []):
                for mname, body in mod_block.items():
                    if mname.startswith("__"):
                        continue
                    mname_ = _unquote(mname)
                    where = f"{prefix}module.{mname_}"
                    source = Block(body, Scope(self), where).known("source")
                    if not str(source).startswith(("./", "../")):
                        raise HclError(f"{where}: only local module sources are supported, got {source!r}")
                    child_dir = (self.directory / source).resolve()
                    for suffix, scope in self._expand(body, where):
                        inputs = {
                            k: (_from_hcl2(v), scope)
                            for k, v in body.items()
                            if k not in ("source", "count", "for_each", "providers", "depends_on", "version")
                            and not k.startswith("__")
                        }
                        child = ModuleInstance(child_dir, self.root_dir, f"{where}{suffix}", inputs).load()
                        out.extend(child.resources())
        return out


def load_resources(directory: str | Path, variables: dict[str, Any] | None = None) -> list[Resource]:
    """All resource instances of the root module in `directory` and its local modules.

    A directory without .tf files (for example the base branch before the
    first Terraform commit) has no resources.
    """
    root = Path(directory).resolve()
    if not root.is_dir() or not any(root.glob("*.tf")):
        return []
    module = ModuleInstance(root, root, "", dict(variables or {})).load()
    return module.resources()


def load_tfvars(path: str | Path) -> dict[str, Any]:
    """Values from a .tfvars file (constants only)."""
    with Path(path).open(encoding="utf-8") as fh:
        data = hcl2.load(fh)
    dummy = ModuleInstance(Path(path).parent, Path(path).parent, "tfvars")
    return {k: evaluate(_from_hcl2(v), Scope(dummy)) for k, v in data.items() if not k.startswith("__")}
