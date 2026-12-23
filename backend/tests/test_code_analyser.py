from app.services.code_analyser import chunk_file


def test_python_is_split_on_functions_and_classes():
    source = b"import os\n\ndef first():\n    return 1\n\nclass Box:\n    def get(self):\n        return 2\n"
    chunks = chunk_file("a.py", source)
    assert [(c.symbol_name, c.chunk_type, c.start_line, c.end_line) for c in chunks] == [
        ("first", "function", 3, 4),
        ("Box", "class", 6, 8),
    ]
    assert chunks[0].content == "def first():\n    return 1"


def test_javascript_functions_are_found():
    chunks = chunk_file("a.js", b"function add(a, b) {\n  return a + b\n}\n")
    assert [(c.symbol_name, c.start_line, c.end_line) for c in chunks] == [("add", 1, 3)]


def test_unknown_language_falls_back_to_overlapping_windows():
    source = "\n".join(f"line {n}" for n in range(1, 51)).encode()
    chunks = chunk_file("a.go", source)
    covered = {n for c in chunks for n in range(c.start_line, c.end_line + 1)}
    assert covered == set(range(1, 51))
    assert chunks[1].start_line <= chunks[0].end_line


def test_empty_file_has_no_chunks():
    assert chunk_file("a.py", b"") == []
