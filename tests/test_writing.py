import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, sleep

import pytest

from core import ollama
from core.writing import apply_dictionary, format_locally, ollama_payload, parse_dictionary


def test_dictionary_uses_phrase_boundaries_and_preserves_hindi():
    source = "api,API\napi gateway,API Gateway\nकल,आज\n"
    assert apply_dictionary("api gateway Rapid api कल कलम।", source) == (
        "API Gateway Rapid API आज कलम।"
    )
    with pytest.raises(ValueError):
        parse_dictionary("api,API\nAPI,A.P.I.")


def test_writing_modes_preserve_content():
    text = "hi Riya, Please send it at 9:30 new paragraph Thanks"
    assert format_locally(text, "Raw") == text
    assert format_locally("is it ready question mark", "Casual") == "is it ready?"
    assert format_locally(text, "Email") == "Hi Riya,\n\nPlease send it at 9:30\n\nThanks"
    assert format_locally("pip install torch new line python app.py", "Technical") == (
        "pip install torch\npython app.py"
    )


@pytest.mark.parametrize(("local", "retry"), [(True, False), (False, False), (True, True)])
def test_ollama_loopback_and_model_validation(monkeypatch, local, retry, app):
    captured = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, payload, status=200):
            response = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def do_GET(self):
            assert self.path == "/api/tags"
            model = {"name": "test:latest", "size": 1}
            if not local:
                model["remote_host"] = "https://example.invalid"
            self.send_json({"models": [model]})

        def do_POST(self):
            assert self.path == "/api/generate"
            captured.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            if retry and len(captured) == 1:
                self.send_json({"error": "temporary failure"}, 500)
            else:
                self.send_json({"done": True, "response": json.dumps({"output": "नमस्ते API"})})

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        runner = threading.Thread(target=server.serve_forever, daemon=True)
        runner.start()
        try:
            monkeypatch.setattr(ollama, "BASE_URL", f"http://127.0.0.1:{server.server_port}")
            refiner = ollama.OllamaRefiner(app)
            results = []
            refiner.completed.connect(results.append)
            refiner.start(ollama_payload("test", "Custom", "Keep API uppercase", "नमस्ते api"))
            deadline = monotonic() + 5
            while not results and monotonic() < deadline:
                app.processEvents()
                sleep(0.01)
            assert results == (["नमस्ते API"] if local else [None])
            if local:
                assert len(captured) == (2 if retry else 1)
                assert captured[0]["model"] == "test:latest"
                assert captured[0]["prompt"] == "नमस्ते api"
                assert "Keep API uppercase" in captured[0]["system"]
            else:
                assert captured == []
        finally:
            server.shutdown()
            runner.join(5)


def test_ollama_rejects_reasoning_and_truncation():
    parse = ollama.OllamaRefiner.edited_text
    assert parse({"done": True, "response": "Thinking out loud..."}) is None
    assert parse({"done": True, "response": json.dumps({"output": "</think> Hello"})}) is None
    assert parse({"done": True, "done_reason": "length", "response": '{"output": "Hello"}'}) is None


def test_preserve_polishing_keeps_all_words_and_technical_values():
    from core.writing import preserves_content

    text = "रिया 500 buses और API v1.2 C++ भेजना फिर मुझे बताना"
    assert preserves_content(text, "रिया, 500 buses और API v1.2 C++ भेजना। फिर मुझे बताना।")
    assert not preserves_content(text, "रिया, 500 buses और API v1.2 C++ भेजना।")
    assert not preserves_content(text, text.replace("500", "50"))
    assert not preserves_content(text, text.replace("v1.2", "v12"))
    assert not preserves_content(text, text.replace("C++", "C"))
    assert not preserves_content(text, text.replace("buses", "बसें"))
