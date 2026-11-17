from app.parser import (
    SupportedLanguage,
    extract_symbols,
    parse_source,
)
from app.retrieval.chunking import CodeChunk, chunk_source


def get_symbols(source: bytes, language: SupportedLanguage):
    tree = parse_source(source, language)
    return extract_symbols(tree.root_node, language.value)


def test_top_level_function_produces_one_chunk() -> None:
    source = b'def greet(name: str) -> str:\n    return f"Hello {name}"\n'
    symbols = get_symbols(source, SupportedLanguage.PYTHON)

    chunks = chunk_source(
        source=source,
        file_path="app/greetings.py",
        language="python",
        symbols=symbols,
    )

    assert len(chunks) == 1

    chunk = chunks[0]
    symbol = symbols[0]

    assert isinstance(chunk, CodeChunk)
    assert chunk.file_path == "app/greetings.py"
    assert chunk.language == "python"
    assert chunk.content == source[symbol.start_byte : symbol.end_byte].decode()
    assert chunk.start_byte == symbol.start_byte
    assert chunk.end_byte == symbol.end_byte
    assert chunk.start_line == symbol.start_line
    assert chunk.end_line == symbol.end_line
    assert chunk.symbol_name == "greet"
    assert chunk.symbol_kind == "function"
    assert chunk.parent_name is None


def test_class_methods_produce_separate_chunks() -> None:
    source = b"""
class User:
    def get_name(self):
        return "name"

    def get_email(self):
        return "email"
"""
    symbols = get_symbols(source, SupportedLanguage.PYTHON)

    chunks = chunk_source(
        source=source,
        file_path="app/models.py",
        language="python",
        symbols=symbols,
    )

    assert len(chunks) == 2
    assert [chunk.symbol_name for chunk in chunks] == [
        "get_name",
        "get_email",
    ]
    assert all(chunk.parent_name == "User" for chunk in chunks)
    assert all(chunk.symbol_kind == "function" for chunk in chunks)


def test_class_with_methods_does_not_produce_full_class_chunk() -> None:
    source = b"""
class User:
    def get_name(self):
        return "name"
"""
    symbols = get_symbols(source, SupportedLanguage.PYTHON)

    chunks = chunk_source(
        source=source,
        file_path="app/models.py",
        language="python",
        symbols=symbols,
    )

    assert len(chunks) == 1
    assert chunks[0].symbol_name == "get_name"
    assert chunks[0].parent_name == "User"
    assert chunks[0].content.strip().startswith("def get_name")


def test_class_without_methods_produces_one_chunk() -> None:
    source = b"""
class User:
    name: str
    age: int
"""
    symbols = get_symbols(source, SupportedLanguage.PYTHON)

    chunks = chunk_source(
        source=source,
        file_path="app/models.py",
        language="python",
        symbols=symbols,
    )

    assert len(chunks) == 1

    chunk = chunks[0]
    symbol = symbols[0]

    assert chunk.symbol_name == "User"
    assert chunk.symbol_kind == "class"
    assert chunk.parent_name is None
    assert chunk.content == source[symbol.start_byte : symbol.end_byte].decode()


def test_interface_produces_one_chunk() -> None:
    source = b"""
interface User {
    id: number;
    name: string;
}
"""
    symbols = get_symbols(source, SupportedLanguage.TYPESCRIPT)

    chunks = chunk_source(
        source=source,
        file_path="src/types.ts",
        language="typescript",
        symbols=symbols,
    )

    assert len(chunks) == 1

    chunk = chunks[0]
    symbol = symbols[0]

    assert chunk.symbol_name == "User"
    assert chunk.symbol_kind == "interface"
    assert chunk.content == source[symbol.start_byte : symbol.end_byte].decode()


def test_chunks_are_returned_in_source_order() -> None:
    source = b"""
def first():
    pass

class User:
    def get_name(self):
        return "name"

def last():
    pass
"""
    symbols = get_symbols(source, SupportedLanguage.PYTHON)

    chunks = chunk_source(
        source=source,
        file_path="app/example.py",
        language="python",
        symbols=symbols,
    )

    assert [chunk.symbol_name for chunk in chunks] == [
        "first",
        "get_name",
        "last",
    ]

    assert [chunk.start_byte for chunk in chunks] == sorted(chunk.start_byte for chunk in chunks)


def test_empty_symbol_list_produces_no_chunks() -> None:
    source = b"# This file contains no symbols.\n"

    chunks = chunk_source(
        source=source,
        file_path="app/empty.py",
        language="python",
        symbols=[],
    )

    assert chunks == []


def test_javascript_class_methods_produce_separate_chunks() -> None:
    source = b"""
class User {
    getName() {
        return "name";
    }

    getEmail() {
        return "email";
    }
}
"""
    symbols = get_symbols(source, SupportedLanguage.JAVASCRIPT)

    chunks = chunk_source(
        source=source,
        file_path="src/user.js",
        language="javascript",
        symbols=symbols,
    )

    assert [chunk.symbol_name for chunk in chunks] == [
        "getName",
        "getEmail",
    ]
    assert all(chunk.parent_name == "User" for chunk in chunks)


def test_typescript_class_methods_produce_separate_chunks() -> None:
    source = b"""
class UserService {
    getUser(id: number): User {
        return createUser(id);
    }

    deleteUser(id: number): void {
        console.log(id);
    }
}
"""
    symbols = get_symbols(source, SupportedLanguage.TYPESCRIPT)

    chunks = chunk_source(
        source=source,
        file_path="src/user.ts",
        language="typescript",
        symbols=symbols,
    )

    assert [chunk.symbol_name for chunk in chunks] == [
        "getUser",
        "deleteUser",
    ]
    assert all(chunk.parent_name == "UserService" for chunk in chunks)


def test_nested_function_remains_inside_parent_function_chunk() -> None:
    source = b"""
def process():
    def validate():
        return True

    return validate()
"""
    symbols = get_symbols(source, SupportedLanguage.PYTHON)

    chunks = chunk_source(
        source=source,
        file_path="app/processing.py",
        language="python",
        symbols=symbols,
    )

    assert len(chunks) == 1
    assert chunks[0].symbol_name == "process"
    assert "def validate():" in chunks[0].content
    assert chunks[0].parent_name is None
