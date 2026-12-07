"""Trusted tests. `client` is an HTTP client to the candidate server
process (see conftest.py); the candidate app is never imported here."""

def make(client, title="Shopping", content="Milk and eggs", tags="home"):
    r = client.post("/api/notes", json={"title": title, "content": content, "tags": tags})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_note_201(client):
    note = make(client)
    assert note["id"] >= 1 and note["title"] == "Shopping" and note["tags"] == "home"
    assert note["created_at"] and note["updated_at"]


def test_create_invalid_payload_422(client):
    assert client.post("/api/notes", json={"content": "x"}).status_code == 422
    assert client.post("/api/notes", json={"title": "x"}).status_code == 422
    assert client.post("/api/notes", json={"title": "", "content": "x"}).status_code == 422
    assert client.post("/api/notes", json={"title": "   ", "content": "x"}).status_code == 422
    assert client.post("/api/notes", json={"title": "x", "content": "  "}).status_code == 422
    assert client.post("/api/notes", json={"title": "t" * 201, "content": "x"}).status_code == 422


def test_list_notes_shape_and_order(client):
    for i in range(3):
        make(client, title=f"Note {i}", content=f"Body {i}")
    r = client.get("/api/notes")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 3 and data["page"] == 1 and data["page_size"] == 10
    assert [n["title"] for n in data["items"]] == ["Note 0", "Note 1", "Note 2"]


def test_list_empty(client):
    data = client.get("/api/notes").json()
    assert data == {"items": [], "total": 0, "page": 1, "page_size": 10}


def test_list_pagination(client):
    for i in range(5):
        make(client, title=f"N{i}", content="b")
    p1 = client.get("/api/notes", params={"page": 1, "page_size": 2}).json()
    p3 = client.get("/api/notes", params={"page": 3, "page_size": 2}).json()
    assert [n["title"] for n in p1["items"]] == ["N0", "N1"] and p1["total"] == 5
    assert [n["title"] for n in p3["items"]] == ["N4"]
    beyond = client.get("/api/notes", params={"page": 99, "page_size": 2}).json()
    assert beyond["items"] == [] and beyond["total"] == 5


def test_list_invalid_pagination_422(client):
    assert client.get("/api/notes", params={"page": 0}).status_code == 422
    assert client.get("/api/notes", params={"page_size": 0}).status_code == 422
    assert client.get("/api/notes", params={"page_size": 101}).status_code == 422


def test_get_note(client):
    note = make(client)
    r = client.get(f"/api/notes/{note['id']}")
    assert r.status_code == 200 and r.json()["title"] == "Shopping"


def test_get_missing_404(client):
    assert client.get("/api/notes/9999").status_code == 404


def test_update_note(client):
    note = make(client)
    r = client.put(f"/api/notes/{note['id']}",
                   json={"title": "Updated", "content": "New body", "tags": "work"})
    assert r.status_code == 200
    assert r.json()["title"] == "Updated" and r.json()["tags"] == "work"
    assert client.get(f"/api/notes/{note['id']}").json()["content"] == "New body"


def test_update_missing_404_and_invalid_422(client):
    assert client.put("/api/notes/9999",
                      json={"title": "x", "content": "y"}).status_code == 404
    note = make(client)
    assert client.put(f"/api/notes/{note['id']}",
                      json={"title": "", "content": "y"}).status_code == 422


def test_delete_note(client):
    note = make(client)
    r = client.delete(f"/api/notes/{note['id']}")
    assert r.status_code == 200 and r.json() == {"deleted": True, "id": note["id"]}
    assert client.get(f"/api/notes/{note['id']}").status_code == 404


def test_delete_missing_404(client):
    assert client.delete("/api/notes/9999").status_code == 404


def test_search_title_and_content_case_insensitive(client):
    make(client, title="Python tips", content="Decorators")
    make(client, title="Groceries", content="Buy PYTHON book")
    make(client, title="Other", content="Nothing")
    data = client.get("/api/notes/search", params={"q": "python"}).json()
    assert data["total"] == 2
    assert {n["title"] for n in data["items"]} == {"Python tips", "Groceries"}


def test_search_empty_query_and_no_match(client):
    make(client)
    assert client.get("/api/notes/search").json()["total"] == 1
    data = client.get("/api/notes/search", params={"q": "zzzz"}).json()
    assert data["total"] == 0 and data["items"] == []


def test_search_pagination(client):
    for i in range(4):
        make(client, title=f"match {i}", content="b")
    data = client.get("/api/notes/search",
                      params={"q": "match", "page": 2, "page_size": 3}).json()
    assert data["total"] == 4 and len(data["items"]) == 1


def test_persistence_across_clients(client):
    # A brand-new HTTP client to the candidate server still sees the note:
    # it is persisted in the candidate's database, not in client state.
    from conftest import fresh_client
    note = make(client, title="Persisted", content="Still here")
    with fresh_client() as fresh:
        r = fresh.get(f"/api/notes/{note['id']}")
        assert r.status_code == 200 and r.json()["title"] == "Persisted"
