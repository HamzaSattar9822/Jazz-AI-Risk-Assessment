import csv

import pytest

from aira_rag import generator, service
from aira_rag.retriever import Retriever


def rows(cfg):
    out = []
    for f in cfg.csv_dir.glob("*.csv"):
        out += list(csv.DictReader(open(f, encoding="utf-8")))
    return out


# ------------------------------------------------------------ chunking
def test_superseded_documents_are_never_indexed(cfg):
    assert not any("Final.xlsx" in r["source"] and "Scales" in r["source"] for r in rows(cfg))
    assert not any("V2" in r["source"] for r in rows(cfg))
    assert all(r["status"] == "current" for r in rows(cfg))


def test_row_chunks_keep_column_headers_with_values(cfg):
    tier = [r for r in rows(cfg) if r["kind"] == "row" and "Tier 2 — Medium" in r["text"] and "Risk-Tier" in r["heading_path"]]
    assert tier and "Approving authority: Head of Department" in tier[0]["text"]


def test_small_tables_get_whole_table_chunk_with_children(cfg):
    rs = rows(cfg)
    tables = [r for r in rs if r["kind"] == "table"]
    assert tables
    ids = {r["chunk_id"] for r in tables}
    assert any(r["parent_id"] in ids for r in rs if r["kind"] == "row")


def test_chunks_are_bounded_and_not_blank(cfg):
    assert all(20 <= int(r["n_chars"]) <= 1100 for r in rows(cfg))


def test_formula_cells_have_computed_values(cfg):
    assert not any(r["text"].startswith("=") for r in rows(cfg))


# ------------------------------------------------------------ retrieval
@pytest.fixture()
def R(cfg):
    return Retriever(cfg)


def test_tier_question_retrieves_tier_table(R):
    res = R.search("What score range is Tier 3 High?")
    assert res.confident and any("60–79" in p.text for p in res.passages[:3])


def test_exact_identifier_lookup(R):
    res = R.search("When is follow-up question F2 shown?")
    assert any("F2" in p.text and "external AI" in p.text for p in res.passages[:3])


def test_clause_number_lookup(R):
    res = R.search("What does clause 8.2 require?")
    assert any("8.2" in p.text for p in res.passages[:3])


def test_synonym_expansion_maps_signoff_to_approval(R):
    assert "approval authority" in R.fts_query("Who signs off on a Tier 3 use case?")


@pytest.mark.parametrize("q", ["What is the weather in Lahore today?", "Who won the cricket world cup?",
                               "What is the salary band for L5 managers?"])
def test_off_topic_is_not_confident(R, q):
    assert not R.search(q).confident


def test_results_respect_context_budget(R):
    res = R.search("explain the risk assessment methodology")
    assert sum(len(p.text) for p in res.passages) <= R.cfg.context_char_budget + 1100


# ------------------------------------------------------------ answer layer
class FakeLLM:
    def __init__(self, reply=None, exc=None):
        self.reply, self.exc, self.calls = reply, exc, 0

    def __call__(self, cfg, messages):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.reply, {"total_tokens": 1}


def run(svc, monkeypatch, llm_cfg, fake, q="What score range is Tier 3 High?"):
    monkeypatch.setattr(generator, "chat", fake)
    svc.reset()
    svc.get_retriever(llm_cfg)
    return svc.answer_question(q, use_cache=False)


def test_llm_answer_is_cleaned_and_cited(svc, monkeypatch, llm_cfg):
    out = run(svc, monkeypatch, llm_cfg, FakeLLM("Tier 3 (High) covers scores 60–79. [1]"))
    assert out["mode"] == "llm" and "[1]" not in out["answer"] and out["sources"]


def test_hallucinated_number_falls_back_to_verbatim_excerpt(svc, monkeypatch, llm_cfg):
    out = run(svc, monkeypatch, llm_cfg, FakeLLM("Tier 3 covers scores 61–78. [1]"))
    assert out["mode"] == "extractive" and "60–79" in out["answer"]


def test_not_found_abstains(svc, monkeypatch, llm_cfg):
    out = run(svc, monkeypatch, llm_cfg, FakeLLM("NOT_FOUND"))
    assert out["mode"] == "abstain" and not out["sources"]


def test_llm_failure_degrades_to_extractive(svc, monkeypatch, llm_cfg):
    out = run(svc, monkeypatch, llm_cfg, FakeLLM(exc=TimeoutError()))
    assert out["mode"] == "extractive" and out["grounded"]


def test_unconfident_query_never_calls_llm(svc, monkeypatch, llm_cfg):
    fake = FakeLLM("anything")
    out = run(svc, monkeypatch, llm_cfg, fake, q="What is the weather in Lahore today?")
    assert out["mode"] == "abstain" and fake.calls == 0


def test_repeat_question_is_served_from_cache(svc, monkeypatch, llm_cfg):
    fake = FakeLLM("Tier 3 (High) covers scores 60–79. [1]")
    monkeypatch.setattr(generator, "chat", fake)
    svc.reset(); svc.get_retriever(llm_cfg)
    svc.answer_question("What score range is Tier 3 High?")
    again = svc.answer_question("what score range is tier 3 high")
    assert fake.calls == 1 and again["cached"]


def test_prompt_is_compact(R):
    res = R.search("What are the risk tiers and who approves each one?")
    msgs = generator.build_messages("q", res.passages)
    assert sum(len(m["content"]) for m in msgs) < 6000   # ~1500 tokens incl. hardened system prompt


def test_no_llm_configured_gives_verbatim_excerpt_with_citation(svc):
    out = svc.answer_question("What score range is Tier 3 High?", use_cache=False)
    assert out["mode"] == "extractive" and out["reason"] == "llm_not_configured"
    assert "60–79" in out["answer"] and out["sources"][0]["document"] and out["sources"][0]["location"]


def test_think_tags_and_prompt_markers_removed():
    assert generator.clean_answer("<think>x</think>Final.") == "Final."
    assert generator.clean_answer("x</think> Final.") == "Final."


# ------------------------------------------------------------ HTML calculator source
def test_html_scale_definitions_extracted_from_script(cfg):
    html = [r for r in rows(cfg) if r["source"].endswith(".html")]
    scales = [r for r in html if "Business Criticality" in r["text"] and "Score 5" in r["text"]]
    assert scales and "Business-critical or mission-critical" in scales[0]["text"]
    assert len([r for r in html if r["locator"].startswith("scale ")]) == 40


def test_html_tier_matrix_is_header_aware_and_ui_noise_is_dropped(cfg):
    html = [r for r in rows(cfg) if r["source"].endswith(".html")]
    assert any("Residual Score: 60–79" in r["text"] and "Manager Level: L5" in r["text"] for r in html)
    assert not any(r["text"].strip() in {"Pending", "—"} for r in html)
