from app.services.rag_engine import retrieve_context
from app.services.vector_store import get_collections, index_repository, index_style_guide_files


def documents(repo):
    return sorted(get_collections(repo)["code_chunks"].get()["documents"])


def test_reindex_removes_old_code_and_only_embeds_what_changed(embedder, tmp_path):
    (tmp_path / "a.py").write_text("def one():\n    return 1\n")
    (tmp_path / "b.py").write_text("def two():\n    return 2\n")
    assert index_repository("me/reindex", str(tmp_path)) == 2

    embedder.embedded.clear()
    (tmp_path / "a.py").write_text("def one():\n    return 100\n")
    assert index_repository("me/reindex", str(tmp_path)) == 2
    assert embedder.embedded == ["def one():\n    return 100"]
    assert documents("me/reindex") == ["def one():\n    return 100", "def two():\n    return 2"]


def test_retrieval_uses_code_and_style_guide(embedder, tmp_path):
    (tmp_path / "pay.py").write_text("def charge_card(amount):\n    gateway.charge(amount)\n")
    (tmp_path / "other.py").write_text("def unrelated():\n    pass\n")
    (tmp_path / "CONTRIBUTING.md").write_text("Always validate amount before gateway calls.")
    index_repository("me/retrieve", str(tmp_path))
    assert index_style_guide_files("me/retrieve", str(tmp_path)) == 1

    found = retrieve_context("me/retrieve", "gateway.charge(amount)", top_k=1)
    assert found.similar_code[0]["metadata"]["file_path"] == "pay.py"
    assert "validate amount" in found.style_rules[0]["text"]
    assert found.past_comments == []


def test_minified_file_with_repeated_functions_can_be_indexed(embedder, tmp_path):
    (tmp_path / "lib.min.js").write_text("function a(){return 1}function a(){return 1}function b(){return 2}")
    assert index_repository("me/minified", str(tmp_path)) == 2
