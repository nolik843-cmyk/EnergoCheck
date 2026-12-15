from urllib.parse import parse_qs

from desktop_client.workspace_protocol import form_request, local_url, parse_document

import pytest


def test_parse_django_form_preserves_fields_and_submit_buttons():
    doc = parse_document('<body><form method="post"><input type="hidden" name="csrfmiddlewaretoken" value="abc"><select name="meter"><option value="1" selected>Прибор</option></select><button name="action" value="approve">Подтвердить</button></form></body>')
    form = doc.find("form")
    assert form.attrs["method"] == "post"
    assert form.find("input").attrs["value"] == "abc"
    assert form.find("option").attrs["value"] == "1"
    assert form.find("button").attrs["value"] == "approve"


def test_post_form_and_get_query():
    url = "http://127.0.0.1:8000/readings/"
    fields = [("csrfmiddlewaretoken", "abc"), ("value", "100.500"), ("action", "approve")]
    post = form_request(url, "post", fields)
    assert parse_qs(post.data.decode())["action"] == ["approve"]
    assert post.get_method() == "POST"
    get = form_request(url + "?old=1", "get", [("q", "Иван")])
    assert "old=" not in get.full_url
    assert "%D0%98" in get.full_url


def test_upload_includes_csrf_and_photo(tmp_path):
    photo = tmp_path / "reading.png"
    photo.write_bytes(b"test-image")
    req = form_request("http://127.0.0.1:8000/photo/", "post", [("csrfmiddlewaretoken", "token")], [("photo", str(photo))])
    assert "multipart/form-data" in req.get_header("Content-type")
    assert b"test-image" in req.data
    assert b'filename="reading.png"' in req.data
    assert b"csrfmiddlewaretoken" in req.data


def test_external_navigation_is_rejected():
    with pytest.raises(ValueError):
        local_url("http://127.0.0.1:8000", "http://127.0.0.1:8000/", "https://example.com/")
