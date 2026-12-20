"""End-to-end API tests using the mock provider (no API key, no network)."""
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient


def make_pdf(title: str, body: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 80), title, fontsize=20)
    y = 130
    page.insert_text((72, y), "1 Introduction", fontsize=13)
    for para in body:
        y += 40
        page.insert_textbox(fitz.Rect(72, y, 520, y + 36), para, fontsize=10)
    page.insert_text((72, y + 80), "References", fontsize=13)
    page.insert_textbox(fitz.Rect(72, y + 100, 520, y + 140),
                        "[1] Someone. A cited paper that must not be indexed. 2020.", fontsize=10)
    return doc.tobytes()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A clean app for each test. Set TEST_DATABASE_URL to run the suite against Postgres."""
    import os
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    for name in ("DATABASE_URL", "DATABASE_URL_POOLED", "POSTGRES_URL", "PUBLIC_MODE",
                 "BLOB_READ_WRITE_TOKEN", "BLOB_STORE_ID"):
        monkeypatch.delenv(name, raising=False)
    if os.environ.get("TEST_DATABASE_URL"):
        monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
        from app import store
        with store._session() as run:
            for table in ("chunks", "papers", "cache", "usage"):
                run(f"DELETE FROM {table}")
    from app.main import app
    return TestClient(app)


def upload(client, title, body):
    resp = client.post("/api/papers", files={"file": ("p.pdf", make_pdf(title, body), "application/pdf")})
    assert resp.status_code == 200, resp.text
    return resp.json()


PAPER_A = ["Diffusion models add Gaussian noise to data over many steps and learn to reverse it.",
           "The network is trained to predict the noise with a squared error loss."]
PAPER_B = ["A robot policy can be produced by denoising a sequence of actions given observations.",
           "Training uses the same noise prediction loss as image diffusion models."]


def test_upload_parses_title_sections_and_skips_references(client):
    paper = upload(client, "Noise Paper", PAPER_A)
    assert paper["title"] == "Noise Paper"
    assert paper["n_pages"] == 1
    from app import store
    chunks = store.chunks_for(paper["id"])
    assert len(chunks) == 2
    assert all(c["section"] == "1 Introduction" for c in chunks)
    assert not any("must not be indexed" in c["text"] for c in chunks)
    assert len(chunks[0]["bbox"]) == 4


def test_rejects_non_pdf(client):
    resp = client.post("/api/papers", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert resp.status_code == 400


def test_pdf_download_and_delete(client):
    paper = upload(client, "Noise Paper", PAPER_A)
    assert client.get(f"/api/papers/{paper['id']}/pdf").content.startswith(b"%PDF")
    assert client.delete(f"/api/papers/{paper['id']}").status_code == 200
    assert client.get("/api/papers").json() == []
    assert client.get(f"/api/papers/{paper['id']}/pdf").status_code == 404


def test_explain_and_chat_return_valid_citations(client):
    a = upload(client, "Noise Paper", PAPER_A)
    b = upload(client, "Robot Paper", PAPER_B)
    out = client.post(f"/api/papers/{a['id']}/explain", json={"text": "predict the noise", "page": 1}).json()
    assert out["citations"] and out["citations"][0]["paper_id"] == a["id"]
    assert f"[c{out['citations'][0]['id']}]" in out["text"]

    chat = client.post("/api/chat", json={"paper_ids": [a["id"], b["id"]], "question": "noise loss"}).json()
    assert chat["citations"][0]["page"] == 1


def test_flow_is_a_cited_graph_and_expandable(client):
    a = upload(client, "Noise Paper", PAPER_A)
    flow = client.get(f"/api/papers/{a['id']}/flow").json()
    ids = {n["id"] for n in flow["nodes"]}
    assert len(ids) >= 2 and flow["nodes"][0]["citation"]["paper_id"] == a["id"]
    assert {n["kind"] for n in flow["nodes"]} >= {"input", "decision", "output"}
    assert flow["edges"] and all(e["from"] in ids and e["to"] in ids for e in flow["edges"])
    assert client.get("/api/papers").json()[0]["has_flow"] is True
    sub = client.post(f"/api/papers/{a['id']}/flow/expand",
                      json={"title": flow["nodes"][0]["title"], "detail": ""}).json()
    assert sub["steps"]


def test_flow_graph_drops_bad_edges_and_falls_back_to_a_chain():
    from app.features import _graph
    data = {"nodes": [{"id": "a", "title": "A"}, {"id": "b", "title": "B", "kind": "weird"}],
            "edges": [{"from": "a", "to": "zzz"}, {"from": "a", "to": "a"}]}
    g = _graph(data, {}, {})
    assert g["edges"] == [{"from": "a", "to": "b", "label": ""}]
    assert g["nodes"][1]["kind"] == "step" and g["nodes"][0]["citation"] is None


def make_pdf_with_figure() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 80), "Figure Paper", fontsize=20)
    page.insert_textbox(fitz.Rect(72, 110, 520, 150),
                        "This paper studies a method and reports results in a plot shown below.", fontsize=10)
    page.draw_rect(fitz.Rect(100, 200, 400, 380), color=(0, 0, 1), fill=(0.9, 0.9, 1))
    page.insert_textbox(fitz.Rect(72, 390, 520, 420), "Figure 1: Accuracy against training steps.", fontsize=9)
    page.insert_textbox(fitz.Rect(72, 460, 520, 500),
                        "As Figure 1 shows, the accuracy rises quickly and then flattens out.", fontsize=10)
    return doc.tobytes()


def test_figures_are_cropped_and_used_in_the_walkthrough(client):
    resp = client.post("/api/papers", files={"file": ("f.pdf", make_pdf_with_figure(), "application/pdf")})
    pid = resp.json()["id"]
    figs = client.get(f"/api/papers/{pid}/figures").json()
    assert [f["label"] for f in figs] == ["Figure 1"]
    x0, y0, x1, y1 = figs[0]["bbox"]
    assert y0 < 205 and 375 < y1 < 390 and x0 < 105 and x1 > 395   # the box, not the caption
    assert client.get(figs[0]["image"]).content.startswith(b"\x89PNG")
    assert client.get(f"/api/papers/{pid}/figures/nope.png").status_code == 404

    out = client.get(f"/api/papers/{pid}/explained").json()
    assert len(out["sections"]) == 5 and out["key_points"][0]["citation"]["paper_id"] == pid
    assert out["sections"][0]["figures"][0]["label"] == "Figure 1"
    assert out["sections"][0]["figures"][0]["note"]
    assert out["sections"][0]["citations"] and out["other_figures"] == []

    told = client.post(f"/api/papers/{pid}/figures/figure-1/explain").json()
    assert told["text"]


def test_question_text_never_contains_citation_tags(client):
    from app import store
    a = upload(client, "Noise Paper", PAPER_A)
    store.cache_set(f"questions:{a['id']}", {"questions": ["What does the model [c84] need?"]})
    assert client.get(f"/api/papers/{a['id']}/questions").json()["questions"] == ["What does the model need?"]


def test_mindmap_and_compare_link_both_papers(client):
    a = upload(client, "Noise Paper", PAPER_A)
    b = upload(client, "Robot Paper", PAPER_B)
    ids = [a["id"], b["id"]]
    mm = client.post("/api/mindmap", json={"paper_ids": ids}).json()
    members = {m["paper_id"] for m in mm["concepts"][0]["papers"]}
    assert members == set(ids)
    assert mm["links"][0]["from_id"] == a["id"] and mm["links"][0]["to_id"] == b["id"]
    # Each citation must belong to the paper it is attached to.
    for m in mm["concepts"][0]["papers"]:
        assert m["citation"]["paper_id"] == m["paper_id"]

    table = client.post("/api/compare", json={"paper_ids": ids, "columns": ["Problem", "Loss"]}).json()
    assert table["columns"] == ["Problem", "Loss"]
    assert [r["paper_id"] for r in table["rows"]] == ids
    assert table["rows"][1]["cells"]["Loss"]["citation"]["paper_id"] == b["id"]


def test_invented_citation_tags_are_dropped():
    from app.features import _cited_text
    allowed = {7: {"id": 7, "paper_id": "p", "page": 2, "section": "", "text": "x", "bbox": [0, 0, 1, 1]}}
    out = _cited_text("Real [c7]. Fake [c999].", allowed, {"p": "T"})
    assert "[c999]" not in out["text"] and [c["id"] for c in out["citations"]] == [7]


def test_questions(client):
    a = upload(client, "Noise Paper", PAPER_A)
    assert len(client.get(f"/api/papers/{a['id']}/questions").json()["questions"]) == 3


def test_glossary_lists_terms_that_occur_in_the_paper(client):
    a = upload(client, "Noise Paper", ["The DDPM model adds noise. DDPM training predicts the noise.",
                                       "We compare DDPM against a GAN baseline on image quality."])
    out = client.get(f"/api/papers/{a['id']}/glossary").json()["terms"]
    by_term = {t["term"]: t for t in out}
    assert by_term["DDPM"]["kind"] == "acronym" and by_term["DDPM"]["citation"]["paper_id"] == a["id"]
    assert by_term["x_t"]["kind"] == "symbol" and by_term["x_t"]["latex"] == "x_t"


def test_glossary_cleans_duplicates_tags_and_bad_kinds(client, monkeypatch):
    import json as _json
    from app import features
    from app.llm.mock_provider import MockProvider
    a = upload(client, "Noise Paper", PAPER_A)
    reply = _json.dumps({"terms": [
        {"term": "Noise", "kind": "weird", "definition": "Random values [c1].", "latex": "$\\epsilon$", "cite": 999999},
        {"term": "noise", "kind": "term", "definition": "Duplicate."},
        {"term": "x", "kind": "symbol", "definition": "Too short to keep."},
    ]})
    monkeypatch.setattr(MockProvider, "complete", lambda self, *a, **k: reply)
    out = features.glossary(MockProvider(), a["id"], refresh=True)["terms"]
    assert out == [{"term": "Noise", "kind": "term", "definition": "Random values.",
                    "latex": "\\epsilon", "citation": None}]


def test_prerequisites_are_cited_and_cached(client, monkeypatch):
    from app.llm.mock_provider import MockProvider
    a = upload(client, "Noise Paper", PAPER_A)
    out = client.get(f"/api/papers/{a['id']}/prerequisites").json()["concepts"]
    assert len(out) == 3 and out[0]["citation"]["paper_id"] == a["id"]
    assert all(c["name"] and c["primer"] and c["check"] for c in out)
    # A second request must come from the cache, not another model call.
    monkeypatch.setattr(MockProvider, "complete", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    assert client.get(f"/api/papers/{a['id']}/prerequisites").json()["concepts"] == out


# ---------- public deployment: separate libraries, caps, hosted files ----------

WS_A = {"X-Workspace": "visitor-aaaaaaaa"}
WS_B = {"X-Workspace": "visitor-bbbbbbbb"}


def upload_as(client, headers, title="Noise Paper"):
    resp = client.post("/api/papers", headers=headers,
                       files={"file": ("p.pdf", make_pdf(title, PAPER_A), "application/pdf")})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_public_mode_keeps_each_visitors_library_separate(client, monkeypatch):
    monkeypatch.setenv("PUBLIC_MODE", "1")
    assert client.get("/api/papers").status_code == 400                      # no workspace id
    assert client.get("/api/papers", headers={"X-Workspace": "x"}).status_code == 400
    a = upload_as(client, WS_A)
    assert [p["id"] for p in client.get("/api/papers", headers=WS_A).json()] == [a["id"]]
    assert client.get("/api/papers", headers=WS_B).json() == []
    # Another visitor cannot read, use or delete the paper even with its id.
    assert client.get(f"/api/papers/{a['id']}/flow", headers=WS_B).status_code == 404
    assert client.get(f"/api/papers/{a['id']}/glossary", headers=WS_B).status_code == 404
    assert client.post("/api/chat", headers=WS_B, json={"paper_ids": [a["id"]], "question": "q"}).status_code == 400
    assert client.delete(f"/api/papers/{a['id']}", headers=WS_B).status_code == 404
    assert client.get(f"/api/papers/{a['id']}/flow", headers=WS_A).status_code == 200
    assert client.delete(f"/api/papers/{a['id']}", headers=WS_A).status_code == 200


def test_public_mode_caps_ai_calls_per_visitor_and_overall(client, monkeypatch):
    monkeypatch.setenv("PUBLIC_MODE", "1")
    monkeypatch.setenv("WORKSPACE_DAILY_AI_LIMIT", "2")
    a = upload_as(client, WS_A)
    assert client.get(f"/api/papers/{a['id']}/flow", headers=WS_A).status_code == 200
    assert client.get(f"/api/papers/{a['id']}/flow", headers=WS_A).status_code == 200   # cached: free
    assert client.get(f"/api/papers/{a['id']}/glossary", headers=WS_A).status_code == 200
    over = client.get(f"/api/papers/{a['id']}/explained", headers=WS_A)
    assert over.status_code == 429 and "limit" in over.json()["detail"]
    # Someone else is unaffected until the overall cap is reached.
    b = upload_as(client, WS_B)
    assert client.get(f"/api/papers/{b['id']}/flow", headers=WS_B).status_code == 200
    monkeypatch.setenv("DAILY_AI_LIMIT", "3")
    assert client.get(f"/api/papers/{b['id']}/glossary", headers=WS_B).status_code == 429


def test_public_mode_limits_papers_per_library_and_pdf_size(client, monkeypatch):
    monkeypatch.setenv("PUBLIC_MODE", "1")
    monkeypatch.setenv("MAX_PAPERS_PER_WORKSPACE", "1")
    upload_as(client, WS_A)
    again = client.post("/api/papers", headers=WS_A,
                        files={"file": ("p.pdf", make_pdf("Second", PAPER_B), "application/pdf")})
    assert again.status_code == 400 and "Remove one" in again.json()["detail"]
    monkeypatch.setenv("MAX_PDF_MB", "0")
    assert client.post("/api/papers", headers=WS_B,
                       files={"file": ("p.pdf", make_pdf("Big", PAPER_B), "application/pdf")}).status_code == 413


def test_hosted_files_go_to_the_file_store_not_disk(client, monkeypatch, tmp_path):
    from app import files
    stored, deleted = {}, []

    def fake_put(pathname, data, content_type):
        url = f"https://abc123.public.blob.vercel-storage.com/{pathname}"
        stored[url] = data
        return url

    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "test-token")
    monkeypatch.setattr(files, "put", fake_put)
    monkeypatch.setattr(files, "fetch", lambda url, max_bytes: stored[url])
    monkeypatch.setattr(files, "delete", lambda urls: deleted.extend(u for u in urls if u))

    # The browser uploads the PDF to the store first, then hands over its link.
    pdf_url = fake_put("uploads/paper.pdf", make_pdf_with_figure(), "application/pdf")
    resp = client.post("/api/papers/from-url", json={"url": pdf_url, "filename": "paper.pdf"})
    assert resp.status_code == 200, resp.text
    paper = resp.json()
    assert paper["pdf_url"] == pdf_url and paper["title"] == "Figure Paper"
    fig = client.get(f"/api/papers/{paper['id']}/figures").json()[0]
    assert fig["image"].startswith("https://abc123.public.blob.vercel-storage.com/figures/")
    assert stored[fig["image"]].startswith(b"\x89PNG")
    assert not list(tmp_path.rglob("*.pdf")) and not list(tmp_path.rglob("*.png"))   # nothing kept on disk
    assert client.post(f"/api/papers/{paper['id']}/figures/figure-1/explain").json()["text"]
    assert client.get(f"/api/papers/{paper['id']}/pdf").status_code == 404

    assert client.delete(f"/api/papers/{paper['id']}").status_code == 200
    assert set(deleted) == {pdf_url, fig["image"]}


def test_from_url_rejects_links_outside_the_file_store(client, monkeypatch):
    from app import files
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "test-token")
    monkeypatch.setattr(files, "delete", lambda urls: None)
    for bad in ("http://abc.public.blob.vercel-storage.com/x.pdf", "https://example.com/x.pdf",
                "https://169.254.169.254/latest/meta-data", "https://evil.com/.public.blob.vercel-storage.com"):
        resp = client.post("/api/papers/from-url", json={"url": bad})
        assert resp.status_code == 400 and "file store" in resp.json()["detail"], bad
    assert files.is_blob_url("https://abc123.public.blob.vercel-storage.com/papers/x.pdf")


def test_old_local_database_is_upgraded_in_place(tmp_path, monkeypatch):
    """A database created before workspaces existed keeps its papers after the upgrade."""
    import sqlite3
    from app import store
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    old = sqlite3.connect(tmp_path / "kali.db")
    old.executescript("""
        CREATE TABLE papers (id TEXT PRIMARY KEY, title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '',
            year TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '', n_pages INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL);
        INSERT INTO papers (id, title, created_at) VALUES ('old1', 'Old Paper', 1.0);
    """)
    old.commit(); old.close()
    store._ready.clear()
    papers = store.list_papers("local")
    assert [p["title"] for p in papers] == ["Old Paper"] and papers[0]["pdf_url"] == ""
