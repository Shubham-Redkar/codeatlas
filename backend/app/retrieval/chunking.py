from dataclasses import dataclass

from ..parser import Symbol, SymbolKind


@dataclass(frozen=True, slots=True)
class CodeChunk:
    """A source-code chunk associated with an extracted symbol."""

    file_path: str
    language: str
    content: str
    start_byte: int
    end_byte: int
    start_line: int
    end_line: int
    symbol_name: str
    symbol_kind: str
    parent_name: str | None = None


def chunk_source(
    source: bytes,
    file_path: str,
    language: str,
    symbols: list[Symbol],
) -> list[CodeChunk]:
    """Create source-code chunks from extracted symbols."""

    if not symbols:
        return []

    function_symbols = [symbol for symbol in symbols if symbol.kind == SymbolKind.FUNCTION]

    symbols_with_methods = {
        symbol.parent_name for symbol in function_symbols if symbol.parent_name is not None
    }

    chunks: list[CodeChunk] = []

    for symbol in symbols:
        if symbol.kind == SymbolKind.CLASS and symbol.name in symbols_with_methods:
            continue

        if symbol.kind not in {
            SymbolKind.CLASS,
            SymbolKind.INTERFACE,
            SymbolKind.FUNCTION,
        }:
            continue

        if symbol.kind == SymbolKind.FUNCTION:
            is_nested = any(
                parent.start_byte <= symbol.start_byte
                and parent.end_byte >= symbol.end_byte
                and (parent.start_byte < symbol.start_byte or parent.end_byte > symbol.end_byte)
                for parent in function_symbols
            )

            if is_nested:
                continue

        content = source[symbol.start_byte : symbol.end_byte].decode("utf-8")

        chunks.append(
            CodeChunk(
                file_path=file_path,
                language=language,
                content=content,
                start_byte=symbol.start_byte,
                end_byte=symbol.end_byte,
                start_line=symbol.start_line,
                end_line=symbol.end_line,
                symbol_name=symbol.name,
                symbol_kind=symbol.kind.value,
                parent_name=symbol.parent_name,
            )
        )

    return sorted(chunks, key=lambda chunk: chunk.start_byte)
