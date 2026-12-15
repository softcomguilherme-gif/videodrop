"""Automated tests for auth, per-user isolation, chunked upload, and download."""

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(
        upload_base_dir=tmp_path / "uploads",
        db_path=tmp_path / "data" / "test.db",
    )
    return TestClient(app)


def _register_and_login(
    client: TestClient, username: str, password: str = "secret123"
) -> None:
    res = client.post(
        "/api/auth/register",
        json={"username": username, "password": password, "display_name": username},
    )
    assert res.status_code == 200


def test_public_info_qr_and_auth_required_for_protected_routes(tmp_path: Path):
    client = _make_client(tmp_path)

    res_index = client.get("/")
    assert res_index.status_code == 200
    assert "VideoDrop" in res_index.text

    res_info = client.get("/api/info")
    assert res_info.status_code == 200
    assert res_info.json()["url"].startswith("http://")

    res_qr = client.get("/api/qr")
    assert res_qr.status_code == 200
    assert "image/svg+xml" in res_qr.headers["content-type"]

    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/recent").status_code == 401
    assert client.get("/api/download", params={"path": "x.mp4"}).status_code == 401


def test_register_login_logout_and_validation(tmp_path: Path):
    client = _make_client(tmp_path)

    bad_pw = client.post(
        "/api/auth/register",
        json={"username": "ana", "password": "123"},
    )
    assert bad_pw.status_code == 400

    ok_reg = client.post(
        "/api/auth/register",
        json={"username": "Ana", "password": "password123", "display_name": "Ana Clara"},
    )
    assert ok_reg.status_code == 200
    assert ok_reg.json()["user"]["username"] == "ana"

    dup_reg = client.post(
        "/api/auth/register",
        json={"username": "ana", "password": "password123"},
    )
    assert dup_reg.status_code == 400

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["user"]["display_name"] == "Ana Clara"

    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401

    bad_login = client.post(
        "/api/auth/login",
        json={"username": "ana", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    ok_login = client.post(
        "/api/auth/login",
        json={"username": "ana", "password": "password123"},
    )
    assert ok_login.status_code == 200


def test_user_isolation_upload_recent_and_download(tmp_path: Path):
    app = create_app(
        upload_base_dir=tmp_path / "uploads",
        db_path=tmp_path / "data" / "test.db",
    )
    alice = TestClient(app)
    bob = TestClient(app)

    _register_and_login(alice, "alice")
    _register_and_login(bob, "bob")

    payload = b"ALICE_PRIVATE_VIDEO_BYTES"
    up = alice.post(
        "/api/upload",
        data={"tag": "campanha"},
        files=[("files", ("clipe.mp4", payload, "video/mp4"))],
    )
    assert up.status_code == 200
    rel_path = up.json()["results"][0]["relative_path"]

    date_folder = datetime.now().strftime("%Y-%m-%d")
    expected_path = tmp_path / "uploads" / "alice" / "campanha" / date_folder / "clipe.mp4"
    assert expected_path.read_bytes() == payload

    assert len(alice.get("/api/recent").json()["files"]) == 1
    assert len(bob.get("/api/recent").json()["files"]) == 0

    assert alice.get("/api/download", params={"path": rel_path}).content == payload
    assert bob.get("/api/download", params={"path": rel_path}).status_code == 404


def test_chunked_upload_and_duplicate_renaming(tmp_path: Path):
    client = _make_client(tmp_path)
    _register_and_login(client, "carlos")

    part1 = b"CHUNK_ONE_" * 100
    part2 = b"CHUNK_TWO_" * 100

    init1 = client.post(
        "/api/upload/init",
        json={"filename": "evento.mp4", "content_type": "video/mp4", "tag": "reels"},
    )
    assert init1.status_code == 200
    upload_id = init1.json()["upload_id"]

    c1 = client.post(
        "/api/upload/chunk",
        data={"upload_id": upload_id},
        files={"chunk": ("chunk.bin", part1, "application/octet-stream")},
    )
    assert c1.status_code == 200
    c2 = client.post(
        "/api/upload/chunk",
        data={"upload_id": upload_id},
        files={"chunk": ("chunk.bin", part2, "application/octet-stream")},
    )
    assert c2.status_code == 200

    done1 = client.post("/api/upload/complete", json={"upload_id": upload_id})
    assert done1.status_code == 200
    res1 = done1.json()["result"]
    assert res1["saved_as"] == "evento.mp4"
    assert res1["size_bytes"] == len(part1) + len(part2)

    date_folder = datetime.now().strftime("%Y-%m-%d")
    saved_file = tmp_path / "uploads" / "carlos" / "reels" / date_folder / "evento.mp4"
    assert saved_file.read_bytes() == part1 + part2

    # Second upload with same name should not overwrite
    dup_res = client.post(
        "/api/upload",
        data={"tag": "reels"},
        files=[("files", ("evento.mp4", b"second", "video/mp4"))],
    )
    assert dup_res.json()["results"][0]["saved_as"] == "evento_1.mp4"


def test_cloudflare_proxy_headers_set_https_url_and_secure_cookie(tmp_path: Path):
    client = _make_client(tmp_path)
    headers = {
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "videodrop-demo.trycloudflare.com",
    }

    info = client.get("/api/info", headers=headers)
    assert info.status_code == 200
    assert info.json()["https_active"] is True
    assert info.json()["url"] == "https://videodrop-demo.trycloudflare.com"

    reg = client.post(
        "/api/auth/register",
        headers=headers,
        json={"username": "maria", "password": "password123"},
    )
    assert reg.status_code == 200
    set_cookie = reg.headers.get("set-cookie", "")
    assert "httponly" in set_cookie.lower()
    assert "secure" in set_cookie.lower()



def test_chunk_upload_status_returns_bytes_written(tmp_path: Path):
    client = _make_client(tmp_path)
    _register_and_login(client, "resumeuser", "secret123")

    init_res = client.post(
        "/api/upload/init",
        json={"filename": "resume.mp4", "content_type": "video/mp4", "tag": "clips"},
    )
    assert init_res.status_code == 200
    upload_id = init_res.json()["upload_id"]

    part = b"1234567890"
    chunk_res = client.post(
        "/api/upload/chunk",
        data={"upload_id": upload_id},
        files={"chunk": ("chunk.bin", part, "application/octet-stream")},
    )
    assert chunk_res.status_code == 200

    status_res = client.get(f"/api/upload/status/{upload_id}")
    assert status_res.status_code == 200
    assert status_res.json()["bytes_written"] == len(part)


def test_stream_and_delete_video(tmp_path: Path):
    client = _make_client(tmp_path)
    _register_and_login(client, "streamuser", "secret123")

    payload = b"streamable-video-bytes"
    up_res = client.post(
        "/api/upload",
        data={"tag": "demo"},
        files=[("files", ("demo.mp4", payload, "video/mp4"))],
    )
    assert up_res.status_code == 200
    rel_path = up_res.json()["results"][0]["relative_path"]

    stream_res = client.get("/api/stream", params={"path": rel_path})
    assert stream_res.status_code == 200
    assert stream_res.content == payload

    del_res = client.delete("/api/file", params={"path": rel_path})
    assert del_res.status_code == 200
    assert del_res.json()["ok"] is True

    after_res = client.get("/api/stream", params={"path": rel_path})
    assert after_res.status_code == 404
