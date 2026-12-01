from pathlib import Path

from app.rag.chunker import approx_tokens, chunk_markdown, load_kb

KB = Path(__file__).resolve().parents[1] / "kb"


def test_chunker_keeps_heading_metadata_and_size():
    chunks = load_kb(KB)
    assert len(chunks) > 30
    assert all(approx_tokens(c.text) <= 260 for c in chunks)
    c = next(c for c in chunks if c.chunk_id.startswith("refund-policy") and c.section == "Pro monthly plans")
    assert c.title == "Refund Policy"
    assert c.tiers == ["pro"]  # tier inferred from the heading
    assert c.embed_text.startswith("Refund Policy > Pro monthly plans")


def test_chunker_tier_comment_and_overlap():
    md = "---\ndoc_id: t\ntitle: T\ntiers: [free, pro]\n---\n## Setup\n<!-- tier: pro -->\n" + ("Word sentence here. " * 120)
    chunks = chunk_markdown(md, max_tokens=60)
    assert chunks[0].tiers == ["pro"]


def test_in_domain_query_is_confident(policy_store):
    hits, _ = policy_store.search("Can I get a refund on my Pro monthly plan?")
    assert hits[0].doc_id == "refund-policy"
    assert hits[0].score >= policy_store.threshold


def test_out_of_scope_query_below_threshold(policy_store):
    for q in ["Who won the world cup in 2022?", "how do I bake sourdough bread"]:
        hits, _ = policy_store.search(q)
        assert hits[0].score < policy_store.threshold, q


def test_tier_filter(policy_store):
    hits, _ = policy_store.search("how do I set up single sign-on", tier="enterprise")
    assert hits and all("enterprise" in h.tiers for h in hits)
