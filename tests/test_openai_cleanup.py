import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, sleep

from core import openai_cleanup
from windows import credentials


def test_credential_manager_roundtrip_uses_isolated_target(monkeypatch):
    monkeypatch.setattr(credentials, "TARGET", "Flow AI/OpenAI automated test")
    try:
        credentials.save_key("sk-example-unit-test")
        assert credentials.get_key() == "sk-example-unit-test"
    finally:
        credentials.remove_key()
    assert credentials.get_key() == ""


def test_openai_request_and_response(monkeypatch, app):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            received.append(
                (
                    self.headers["Authorization"],
                    json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                )
            )
            result = json.dumps(
                {
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": json.dumps({"output": "रिया, API भेजना।"}),
                                }
                            ],
                        }
                    ],
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        runner = threading.Thread(target=server.serve_forever, daemon=True)
        runner.start()
        try:
            monkeypatch.setattr(
                openai_cleanup, "ENDPOINT", f"http://127.0.0.1:{server.server_port}/v1/responses"
            )
            monkeypatch.setattr(openai_cleanup, "get_key", lambda: "sk-test-mock")
            refiner = openai_cleanup.OpenAIRefiner(app)
            editions = []
            refiner.completed.connect(editions.append)
            refiner.start("रिया API भेजना")
            deadline = monotonic() + 5
            while not editions and monotonic() < deadline:
                app.processEvents()
                sleep(0.01)
            assert editions == ["रिया, API भेजना।"]
            assert received[0][0] == "Bearer sk-test-mock"
            request = received[0][1]
            assert request["input"] == "रिया API भेजना"
            assert request["store"] is False
            assert request["model"] == "gpt-4.1-mini"
            assert request["text"]["format"]["strict"]
        finally:
            server.shutdown()
            runner.join(5)
