def test_get_workspace(client, workspace_id):
    wid = workspace_id["task-1"]
    body = client.get(f"/api/workspaces/{wid}").json()
    assert body["task_id"] == "task-1" and body["last_submission_id"] is None
    assert client.get("/api/workspaces/9999").status_code == 404


def test_list_and_content(client, workspace_id):
    wid = workspace_id["task-1"]
    files = client.get(f"/api/workspaces/{wid}/files").json()["files"]
    assert any(f["path"] == "main.py" and f["content"] for f in files)
    body = client.get(f"/api/workspaces/{wid}/files/content",
                      params={"path": "main.py"}).json()
    assert "TaskService" in body["content"]
    assert client.get(f"/api/workspaces/{wid}/files/content",
                      params={"path": "nope.py"}).status_code == 404


def test_save_creates_and_updates(client, workspace_id):
    wid = workspace_id["task-1"]
    r = client.put(f"/api/workspaces/{wid}/files",
                   json={"path": "notes/todo.md", "content": "hi"})
    assert r.status_code == 200 and r.json()["content"] == "hi"
    # parent dir auto-created
    paths = [f["path"] for f in
             client.get(f"/api/workspaces/{wid}/files").json()["files"]]
    assert "notes" in paths and "notes/todo.md" in paths
    r = client.put(f"/api/workspaces/{wid}/files",
                   json={"path": "notes/todo.md", "content": "updated"})
    assert r.json()["content"] == "updated"
    # saving over a directory -> 400
    assert client.put(f"/api/workspaces/{wid}/files",
                      json={"path": "notes", "content": "x"}).status_code == 400


def test_create_conflict_409(client, workspace_id):
    wid = workspace_id["task-1"]
    assert client.post(f"/api/workspaces/{wid}/files",
                       json={"path": "new.py", "content": ""}).status_code == 201
    assert client.post(f"/api/workspaces/{wid}/files",
                       json={"path": "new.py", "content": ""}).status_code == 409
    assert client.post(f"/api/workspaces/{wid}/files",
                       json={"path": "pkg", "is_directory": True}).status_code == 201


def test_rename_file_and_folder(client, workspace_id):
    wid = workspace_id["task-1"]
    client.put(f"/api/workspaces/{wid}/files",
               json={"path": "src/a.py", "content": "a"})
    client.put(f"/api/workspaces/{wid}/files",
               json={"path": "src/b.py", "content": "b"})
    r = client.patch(f"/api/workspaces/{wid}/files",
                     json={"path": "src", "new_path": "lib"})
    assert r.json() == {"renamed_from": "src", "renamed_to": "lib"}
    paths = [f["path"] for f in
             client.get(f"/api/workspaces/{wid}/files").json()["files"]]
    assert "lib/a.py" in paths and "lib/b.py" in paths and "src/a.py" not in paths
    assert client.patch(f"/api/workspaces/{wid}/files",
                        json={"path": "missing.py",
                              "new_path": "x.py"}).status_code == 404
    assert client.patch(f"/api/workspaces/{wid}/files",
                        json={"path": "lib/a.py",
                              "new_path": "lib/b.py"}).status_code == 409


def test_delete_file_and_folder(client, workspace_id):
    wid = workspace_id["task-1"]
    client.put(f"/api/workspaces/{wid}/files",
               json={"path": "tmp/x.py", "content": "x"})
    assert client.delete(f"/api/workspaces/{wid}/files",
                         params={"path": "tmp"}).json() == {"deleted": "tmp"}
    paths = [f["path"] for f in
             client.get(f"/api/workspaces/{wid}/files").json()["files"]]
    assert "tmp/x.py" not in paths and "tmp" not in paths
    assert client.delete(f"/api/workspaces/{wid}/files",
                         params={"path": "tmp"}).status_code == 404


def test_path_traversal_rejected(client, workspace_id):
    wid = workspace_id["task-1"]
    for bad in ("../evil.py", "/abs.py", "a/../../evil.py", "a\\evil.py",
                "", ".", "x" * 301, "a//b.py"):
        r = client.put(f"/api/workspaces/{wid}/files",
                       json={"path": bad, "content": "x"})
        assert r.status_code == 400, (bad, r.status_code)


def test_reserved_filenames_rejected(client, workspace_id):
    wid = workspace_id["task-1"]
    for name in ("conftest.py", "pkg/conftest.py", "sitecustomize.py",
                 "usercustomize.py"):
        r = client.put(f"/api/workspaces/{wid}/files",
                       json={"path": name, "content": "x"})
        assert r.status_code == 400, name
        assert "reserved" in r.json()["detail"]


def test_content_size_limit(client, workspace_id):
    wid = workspace_id["task-1"]
    r = client.put(f"/api/workspaces/{wid}/files",
                   json={"path": "big.py", "content": "x" * (256 * 1024 + 1)})
    assert r.status_code == 413


def test_reset_restores_starter(client, workspace_id):
    wid = workspace_id["task-1"]
    client.put(f"/api/workspaces/{wid}/files",
               json={"path": "main.py", "content": "# wiped"})
    client.put(f"/api/workspaces/{wid}/files",
               json={"path": "extra.py", "content": "x"})
    body = client.post(f"/api/workspaces/{wid}/reset").json()
    paths = [f["path"] for f in body["files"]]
    assert "extra.py" not in paths
    main = [f for f in body["files"] if f["path"] == "main.py"][0]
    assert "TaskService" in main["content"]
    assert client.get(f"/api/workspaces/{wid}").json()["completion_status"] \
        == "in_progress"


def test_validation_422(client, workspace_id):
    wid = workspace_id["task-1"]
    assert client.put(f"/api/workspaces/{wid}/files",
                      json={"content": "x"}).status_code == 422
