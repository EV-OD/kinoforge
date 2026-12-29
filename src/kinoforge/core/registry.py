"""Tool registry: the single source of truth behind the CLI, MCP, HTTP API, SDKs and editor forms.

A tool is a typed Python function (or an external command declared by a plugin). Its JSON schema is
derived from the signature, and parameter help from ``name: text`` lines in the docstring.
"""

from __future__ import annotations

import inspect
import re
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Union, get_args, get_origin


class ToolError(Exception):
    """An expected failure with a message the caller can act on."""


@dataclass
class Tool:
    name: str
    fn: Callable[..., Any]
    description: str
    schema: dict
    category: str = "general"
    mutates: bool = True  # changes the scene: gets an undo step
    main: bool = True  # touches bpy: must run on the engine thread
    source: str = "builtin"

    def public(self) -> dict:
        return {
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "inputSchema": self.schema,
            "mutates": self.mutates,
            "source": self.source,
        }


_JSON = {str: "string", int: "integer", float: "number", bool: "boolean", dict: "object", list: "array"}


def _schema_for(tp: Any) -> dict:
    origin = get_origin(tp)
    if tp in (Any, inspect.Parameter.empty):
        return {}
    if origin is Literal:
        return {"type": "string", "enum": list(get_args(tp))}
    if origin in (Union, types.UnionType):
        opts = [_schema_for(a) for a in get_args(tp) if a is not type(None)]
        return opts[0] if len(opts) == 1 else {"anyOf": opts}
    if origin is list:
        return {"type": "array", "items": _schema_for(get_args(tp)[0])}
    if origin is dict:
        return {"type": "object"}
    return {"type": _JSON.get(tp, "string")}


def build_schema(fn: Callable) -> tuple[str, dict]:
    doc = inspect.getdoc(fn) or ""
    sig = inspect.signature(fn)
    hints = typing.get_type_hints(fn)
    help_: dict[str, str] = {}
    body = []
    for line in doc.splitlines():
        m = re.match(r"^\s*(\w+):\s+(.+)$", line)
        if m and m.group(1) in sig.parameters:
            help_[m.group(1)] = m.group(2)
        else:
            body.append(line)
    props, required = {}, []
    for name, p in sig.parameters.items():
        s = _schema_for(hints.get(name, Any))
        if name in help_:
            s["description"] = help_[name]
        if p.default is inspect.Parameter.empty:
            required.append(name)
        elif p.default is not None:
            s["default"] = p.default
        props[name] = s
    schema: dict = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = required
    return "\n".join(body).strip(), schema


def _coerce(value: Any, schema: dict, where: str) -> Any:
    """Validate and gently convert (CLI strings, ints for floats) one value."""
    if value is None or not schema:
        return value
    if "anyOf" in schema:
        err: Exception | None = None
        for s in schema["anyOf"]:
            try:
                return _coerce(value, s, where)
            except ToolError as e:
                err = e
        raise err  # type: ignore[misc]
    t = schema.get("type")
    bad = ToolError(f"{where}: expected {t}, got {value!r}")
    if t == "string":
        if not isinstance(value, str):
            raise bad
        if "enum" in schema and value not in schema["enum"]:
            for e in schema["enum"]:
                if e.lower() == value.lower():
                    return e
            raise ToolError(f"{where}: {value!r} is not one of {', '.join(schema['enum'])}")
        return value
    if t in ("integer", "number"):
        if isinstance(value, bool):
            raise bad
        try:
            f = float(value)
        except (TypeError, ValueError):
            raise bad from None
        if t == "number":
            return f
        if f != int(f):
            raise bad
        return int(f)
    if t == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ("true", "1", "yes", "on"):
            return True
        if isinstance(value, str) and value.lower() in ("false", "0", "no", "off"):
            return False
        raise bad
    if t == "array":
        if not isinstance(value, (list, tuple)):
            raise bad
        return [_coerce(v, schema.get("items", {}), f"{where}[{i}]") for i, v in enumerate(value)]
    if t == "object" and not isinstance(value, dict):
        raise bad
    return value


@dataclass
class Registry:
    tools: dict[str, Tool] = field(default_factory=dict)
    source: str = "builtin"  # attributed to tools registered while a plugin loads

    def tool(self, category: str = "general", *, name: str | None = None, mutates: bool = True, main: bool = True):
        def deco(fn: Callable) -> Callable:
            desc, schema = build_schema(fn)
            self.add(Tool(name or fn.__name__, fn, desc, schema, category, mutates, main, self.source))
            return fn

        return deco

    def add(self, t: Tool) -> None:
        old = self.tools.get(t.name)
        if old and old.source == "builtin" and t.source != "builtin":
            raise ToolError(f"Tool name '{t.name}' is built in. Pick another name.")
        self.tools[t.name] = t

    def drop_source(self, source: str) -> None:
        self.tools = {k: v for k, v in self.tools.items() if v.source != source}

    def get(self, name: str) -> Tool:
        t = self.tools.get(name) or self.tools.get(name.replace("-", "_"))
        if not t:
            import difflib

            near = difflib.get_close_matches(name, self.tools, 4, 0.4)
            raise ToolError(f"Unknown tool '{name}'." + (f" Did you mean: {', '.join(near)}?" if near else ""))
        return t

    def validate(self, t: Tool, args: dict | None) -> dict:
        args = dict(args or {})
        props = t.schema.get("properties", {})
        extra = [k for k in args if k not in props]
        if extra and t.schema.get("additionalProperties") is False:
            raise ToolError(f"{t.name}: unknown argument {', '.join(extra)}. Accepts: {', '.join(props) or 'nothing'}")
        missing = [k for k in t.schema.get("required", []) if args.get(k) is None]
        if missing:
            raise ToolError(f"{t.name}: missing required argument {', '.join(missing)}")
        return {k: _coerce(v, props.get(k, {}), f"{t.name}.{k}") for k, v in args.items() if v is not None}

    def search(self, query: str = "", category: str = "") -> list[Tool]:
        words = query.lower().split()
        out = []
        for t in self.tools.values():
            if category and t.category != category:
                continue
            hay = f"{t.name} {t.category} {t.description}".lower()
            score = sum((3 if w in t.name else 1) for w in words if w in hay)
            if not words or score:
                out.append((-score, t.category, t.name, t))
        return [x[-1] for x in sorted(out, key=lambda x: x[:3])]


registry = Registry()
tool = registry.tool
