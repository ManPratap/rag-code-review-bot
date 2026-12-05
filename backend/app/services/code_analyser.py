"""
Structure-aware code chunking.

Naive RAG splits text every N characters. For code, that cuts functions
in half — the retriever ends up matching on half a function body with
no signature, no docstring, no idea what class it belongs to.

This module uses tree-sitter to parse the AST and chunk on function /
class / method boundaries instead, carrying file path + symbol name +
line numbers as metadata so retrieved results can be cited precisely
("similar issue found in utils/cache.js:42").

Falls back to fixed-size chunking for languages without a tree-sitter
grammar wired up (extend LANGUAGE_PARSERS to add more).
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import tree_sitter_python as tspython
import tree_sitter_javascript as tsjavascript
from tree_sitter import Language, Parser

from app.core.logger import get_logger

logger = get_logger(__name__)

PY_LANGUAGE = Language(tspython.language())
JS_LANGUAGE = Language(tsjavascript.language())

LANGUAGE_PARSERS = {
    ".py": (PY_LANGUAGE, {"function_definition", "class_definition"}),
    ".js": (JS_LANGUAGE, {"function_declaration", "class_declaration", "method_definition"}),
    ".jsx": (JS_LANGUAGE, {"function_declaration", "class_declaration", "method_definition"}),
    ".ts": (JS_LANGUAGE, {"function_declaration", "class_declaration", "method_definition"}),
    ".tsx": (JS_LANGUAGE, {"function_declaration", "class_declaration", "method_definition"}),
}

FIXED_CHUNK_SIZE = 800  # chars, fallback only
FIXED_CHUNK_OVERLAP = 100


@dataclass
class CodeChunk:
    file_path: str
    content: str
    start_line: int
    end_line: int
    symbol_name: Optional[str]
    chunk_type: str  # "function" | "class" | "fixed"


def _node_name(node, source: bytes) -> Optional[str]:
    for child in node.children:
        if child.type == "identifier":
            return source[child.start_byte:child.end_byte].decode("utf-8", errors="ignore")
    return None


def _chunk_with_tree_sitter(file_path: str, source: bytes, language: Language, node_types: set) -> list[CodeChunk]:
    parser = Parser(language)
    tree = parser.parse(source)
    chunks: list[CodeChunk] = []

    def walk(node):
        if node.type in node_types:
            text = source[node.start_byte:node.end_byte].decode("utf-8", errors="ignore")
            chunks.append(CodeChunk(
                file_path=file_path,
                content=text,
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                symbol_name=_node_name(node, source),
                chunk_type="function" if "function" in node.type or "method" in node.type else "class",
            ))
            return
        for child in node.children:
            walk(child)

    walk(tree.root_node)

    if not chunks:
        return _chunk_fixed_size(file_path, source.decode("utf-8", errors="ignore"))

    return chunks


def _chunk_fixed_size(file_path: str, text: str) -> list[CodeChunk]:
    chunks = []
    lines = text.splitlines()
    step = max(1, FIXED_CHUNK_SIZE // 40)
    i = 0
    while i < len(lines):
        chunk_lines = lines[i:i + step]
        chunks.append(CodeChunk(
            file_path=file_path,
            content="\n".join(chunk_lines),
            start_line=i + 1,
            end_line=min(i + step, len(lines)),
            symbol_name=None,
            chunk_type="fixed",
        ))
        i += step - max(1, step // 8)
    return chunks


def chunk_file(file_path: str, source_bytes: bytes) -> list[CodeChunk]:
    ext = Path(file_path).suffix.lower()
    if ext in LANGUAGE_PARSERS:
        language, node_types = LANGUAGE_PARSERS[ext]
        try:
            return _chunk_with_tree_sitter(file_path, source_bytes, language, node_types)
        except Exception as e:
            logger.warning(f"tree-sitter parse failed for {file_path}, falling back: {e}")
    return _chunk_fixed_size(file_path, source_bytes.decode("utf-8", errors="ignore"))
