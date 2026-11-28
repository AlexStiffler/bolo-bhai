import hashlib
import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from config.managed import managed_cleanup
from core.openai_protocol import read_edit
from server.cleanup_relay import CleanupRelay


def test_managed_config_requires_https(tmp_path):
    config = tmp_path / "managed-cleanup.json"
    token = "a" * 40
    config.write_text(
        json.dumps({"endpoint": "https://example.test/cleanup", "access_token": token})
    )
    assert managed_cleanup(config) == ("https://example.test/cleanup", token)
    config.write_text(
        json.dumps({"endpoint": "http://example.test/cleanup", "access_token": token})
    )
    assert managed_cleanup(config) is None


def test_relay_requires_client_token_and_enforces_word_preservation(monkeypatch):
    token = "a" * 40
    digest = hashlib.sha256(token.encode()).hexdigest()
    with CleanupRelay(("127.0.0.1", 0), "test-upstream-secret", [digest]) as server:
        runner = threading.Thread(target=server.serve_forever, daemon=True)
        runner.start()
        try:

            def post(access, text):
                request = Request(
                    f"http://127.0.0.1:{server.server_port}/cleanup",
                    data=json.dumps({"text": text}).encode(),
                    headers={
                        "Authorization": "Bearer " + access,
                        "Content-Type": "application/json",
                    },
                )
                return urlopen(request, timeout=3)

            monkeypatch.setattr(server, "proofread", lambda _: "रिया, API भेजना।")
            with pytest.raises(HTTPError) as error:
                post("wrong", "रिया API भेजना")
            assert error.value.code == 401
            with post(token, "रिया API भेजना") as response:
                assert read_edit(response.read()) == "रिया, API भेजना।"
            with pytest.raises(HTTPError) as error:
                post(token, "रिया API भेजना")
            assert error.value.code == 429
            server.last_request.clear()
            monkeypatch.setattr(server, "proofread", lambda _: "API भेजना।")
            with pytest.raises(HTTPError) as error:
                post(token, "रिया API भेजना")
            assert error.value.code == 422
        finally:
            server.shutdown()
            runner.join(5)
