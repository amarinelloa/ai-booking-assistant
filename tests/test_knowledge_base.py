from booking_assistant import knowledge_base as kb


def test_search_finds_prices():
    results = kb.search("price of an initial consultation")
    assert results and results[0]["document"] == "services.md"
    assert "75 EUR" in kb.search_knowledge_base("initial consultation price")


def test_search_never_returns_private_profiles():
    documents = {r["document"] for r in kb.search("Jordan Demo online shop launch")}
    assert "U000001.md" not in documents


def test_unknown_topic_returns_no_results():
    assert kb.search_knowledge_base("zzzz qqqq") == "No relevant information found in the knowledge base."


def test_profile_lookup_and_read():
    assert kb.find_profile_file("u000001") == "U000001.md"
    assert "Jordan Demo" in kb.read_profile("U000001.md")
    assert kb.find_profile_file("U999999") is None


def test_profile_reader_blocks_path_traversal():
    assert kb.read_profile("../services.md") is None
    assert kb.read_profile("/etc/passwd") is None
