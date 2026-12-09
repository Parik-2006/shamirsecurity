"""The real Google OAuth / Drive code paths, exercised offline (no network)."""
import json
import types
import urllib.parse

import pytest

import app as svapp


@pytest.fixture
def real_cfg(fake_db):
    return svapp.cfg()


def test_real_oauth_flow_builds_pkce_url_with_exact_redirect(real_cfg):
    flow = svapp.get_google_flow()
    url, state = flow.authorization_url(access_type="online", prompt="consent select_account",
                                        state="st-123", login_hint=svapp.safe_login_hint("alice01"),
                                        include_granted_scopes="false")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["redirect_uri"] == ["https://sv-test.example.com/api/google/callback"]
    assert q["state"] == ["st-123"] and q["access_type"] == ["online"]
    assert q["code_challenge_method"] == ["S256"] and q["code_challenge"][0]
    assert "login_hint" not in q                    # None must not be sent as "None"
    assert flow.code_verifier and len(flow.code_verifier) >= 43
    rflow = svapp.get_google_flow(recovery=True)
    rurl, _ = rflow.authorization_url(state="r")
    assert "recovery%2Fcallback" in rurl or "recovery/callback" in urllib.parse.unquote(rurl)


def test_backend_url_override_changes_redirect(env, fake_db):
    env.setenv("BACKEND_URL", "https://api.sv-test.example.com")
    svapp.reset_state(fake_db)
    url, _ = svapp.get_google_flow().authorization_url(state="s")
    assert "api.sv-test.example.com%2Fapi%2Fgoogle%2Fcallback" in url


def test_email_usernames_are_used_as_login_hint():
    assert svapp.safe_login_hint("a@b.co") == "a@b.co"
    assert svapp.safe_login_hint("alice01") is None


def test_id_token_verified_against_our_client_id(real_cfg, monkeypatch):
    seen = {}

    def fake_verify(token, request, audience, **kw):
        seen.update(token=token, audience=audience)
        return {"sub": "1234", "email": "x@example.com"}
    import google.oauth2.id_token as idt
    monkeypatch.setattr(idt, "verify_oauth2_token", fake_verify)
    sub, email = svapp.verified_google_identity(types.SimpleNamespace(id_token="tok"))
    assert (sub, email) == ("1234", "x@example.com")
    assert seen == {"token": "tok", "audience": "test-client.apps.googleusercontent.com"}
    with pytest.raises(svapp.ApiError):
        svapp.verified_google_identity(types.SimpleNamespace(id_token=None))


def _drive_with(responses):
    from googleapiclient.discovery import build
    from googleapiclient.http import HttpMockSequence

    class Recording(HttpMockSequence):
        def __init__(self, seq):
            super().__init__(seq)
            self.uris = []

        def request(self, uri, method="GET", body=None, headers=None, **kw):
            self.uris.append((method, uri))
            return super().request(uri, method, body, headers, **kw)
    http = Recording(responses)
    return build("drive", "v3", http=http, static_discovery=True), http


def test_drive_candidate_search_query_order_and_parsing():
    listing = json.dumps({"files": [{"id": "new", "name": "o'neil_share1.txt"},
                                    {"id": "junk", "name": "o'neil_share1.txt"},
                                    {"id": "old", "name": "o'neil_share1.txt"}]})
    service, http = _drive_with([
        ({"status": "200"}, listing),
        ({"status": "200"}, "1-111\n"),
        ({"status": "200"}, "not a share"),
        ({"status": "200"}, "1-222"),
    ])
    out = svapp.drive_find_share1_candidates(service, "o'neil")
    assert out == ["1-111", "1-222"]
    method, uri = http.uris[0]
    q = urllib.parse.parse_qs(urllib.parse.urlparse(uri).query)
    assert q["q"] == ["name = 'o\\'neil_share1.txt' and trashed = false"]
    assert q["orderBy"] == ["modifiedTime desc"]


def test_drive_upload_creates_named_file():
    service, http = _drive_with([({"status": "200"}, json.dumps({"id": "f1"}))])
    svapp.drive_upload_share1(service, "alice01", "1-42")
    method, uri = http.uris[0]
    assert method == "POST" and "upload/drive/v3/files" in uri
