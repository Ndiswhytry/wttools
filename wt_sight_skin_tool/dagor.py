from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Iterable


@dataclass
class Block:
    name: str
    fields: dict[str, list[str]] = field(default_factory=dict)
    children: list["Block"] = field(default_factory=list)
    raw: str | None = None

    def get(self, key: str, default: str = "") -> str:
        values = self.fields.get(key)
        return values[-1] if values else default


def _strip_comments(text: str) -> str:
    """Remove // line comments and /* ... */ block comments outside quotes."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_quote = False
    while i < n:
        ch = text[i]
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_quote = not in_quote
            out.append(ch)
            i += 1
        elif not in_quote and ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
        elif not in_quote and ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def parse_blk(text: str) -> list[Block]:
    """Parse Dagor Engine text .blk into a tree of Block objects."""
    cleaned = _strip_comments(text)
    roots: list[Block] = []
    stack: list[Block | None] = [None]

    # Tokenize keeping quoted strings intact, splitting on {, }, ;, newlines
    tokens: list[str] = []
    buf: list[str] = []
    in_quote = False
    for ch in cleaned:
        if ch == '"' and (not buf or buf[-1] != "\\"):
            in_quote = not in_quote
            buf.append(ch)
        elif not in_quote and ch in "{};\n\r":
            part = "".join(buf).strip()
            if part:
                tokens.append(part)
            buf.clear()
            if ch in "{}":
                tokens.append(ch)
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        tokens.append(tail)

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "{":
            i += 1
            continue
        if tok == "}":
            if len(stack) > 1:
                stack.pop()
            i += 1
            continue

        # Lookahead for block header: `name {`
        if i + 1 < len(tokens) and tokens[i + 1] == "{":
            name = tok.rstrip(":").strip()
            block = Block(name=name)
            parent = stack[-1]
            if parent is not None:
                parent.children.append(block)
            else:
                roots.append(block)
            stack.append(block)
            i += 2
            continue

        # Field assignment: `key:type = value` or `key:type:value` or `key = value`
        if "=" in tok:
            key, val = tok.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"')
        elif ":" in tok:
            parts = tok.split(":", 2)
            if len(parts) == 3:
                key = f"{parts[0].strip()}:{parts[1].strip()}"
                val = parts[2].strip().strip('"')
            else:
                key = parts[0].strip()
                val = parts[1].strip().strip('"')
        else:
            parts = tok.split(None, 1)
            key = parts[0].strip()
            val = parts[1].strip().strip('"') if len(parts) > 1 else ""

        parent = stack[-1]
        if parent is not None:
            parent.fields.setdefault(key, []).append(val)
        else:
            # Top-level field: wrap in a synthetic root field holder
            holder = Block(name="__root_field__")
            holder.fields[key] = [val]
            roots.append(holder)
        i += 1

    return roots


def parse_blk_file(path: str | Path) -> list[Block]:
    return parse_blk(Path(path).read_text(encoding="utf-8-sig"))


def quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _format_field(key: str, value: str) -> str:
    if ":" in key:
        name, ftype = key.split(":", 1)
        if ftype == "t":
            return f"{name}:t={quote(value)}"
        return f"{name}:{ftype}={value}"
    return f"{key}={quote(value)}"


def block_to_text(block: Block, indent: int = 0) -> str:
    if block.name == "__root_field__":
        lines: list[str] = []
        for key, values in block.fields.items():
            for value in values:
                lines.append(_format_field(key, value))
        return "\n".join(lines)

    pad = " " * indent
    lines = [f"{pad}{block.name}{{"]
    for key, values in block.fields.items():
        for value in values:
            lines.append(f"{pad}  {_format_field(key, value)}")
    for child in block.children:
        lines.append(block_to_text(child, indent + 2))
    lines.append(f"{pad}}}")
    return "\n".join(lines)


def blocks_to_text(blocks: Iterable[Block]) -> str:
    return "\n".join(block_to_text(b) for b in blocks if b is not None)


def find_blocks(blocks: Iterable[Block], names: set[str]) -> list[Block]:
    found: list[Block] = []
    for block in blocks:
        if block.name in names:
            found.append(block)
        found.extend(find_blocks(block.children, names))
    return found


def parse_floats(value: str) -> list[float]:
    return [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", value)]


def update_replace_tex_in_blk(text: str, old_name: str, new_name: str) -> str:
    """Update `to:t="..."` in replace_tex blocks when texture format changes (e.g. .dds -> .tga)."""
    old_stem = Path(old_name).stem.lower()
    pattern = re.compile(
        r'(to\s*:\s*t\s*=\s*")([^"]+)(")',
        re.IGNORECASE,
    )

    def _repl(match: re.Match[str]) -> str:
        current = match.group(2)
        if Path(current).stem.lower() == old_stem or current.lower() == old_name.lower():
            return f"{match.group(1)}{new_name}{match.group(3)}"
        return match.group(0)

    return pattern.sub(_repl, text)
