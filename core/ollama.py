import json
import re

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest

BASE_URL = "http://127.0.0.1:11434"


def installed_model(tags, name):
    if not re.fullmatch(r"[\w./:-]+", name) or name.lower().split("/")[-1].endswith(
        (":cloud", "-cloud")
    ):
        return None
    choices = (name, name + ":latest") if ":" not in name else (name,)
    if not isinstance(tags, list):
        return None
    for item in tags:
        if not isinstance(item, dict):
            continue
        if (
            item.get("name") in choices
            and not item.get("remote_host")
            and not item.get("remote_model")
            and isinstance(item.get("size"), int)
            and item["size"] > 0
        ):
            return item["name"]
    return None


class OllamaRefiner(QObject):
    completed = Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        self.network.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.reply = None
        self.payload = None
        self.failure = None
        self.retried = False

    def start(self, payload):
        self.failure = None
        self.retried = False
        self.payload = payload
        self.send("/api/tags")

    def abort(self):
        self.payload = None
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.abort()

    def send(self, path, payload=None):
        request = QNetworkRequest(QUrl(BASE_URL + path))
        request.setTransferTimeout(60_000)
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
        )
        if payload is None:
            reply = self.network.get(request)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            reply = self.network.post(request, json.dumps(payload).encode("utf-8"))
        self.reply = reply
        reply.finished.connect(lambda: self.finished(reply, checking=payload is None))

    def finished(self, reply, *, checking):
        reply.deleteLater()
        if reply is not self.reply:
            return
        self.reply = None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if not checking and status in (500, 502, 503, 504) and not self.retried:
            self.retried = True
            self.send("/api/generate", self.payload)
            return
        result = {}
        if reply.error() == QNetworkReply.NetworkError.NoError and status == 200:
            try:
                result = json.loads(bytes(reply.readAll()))
            except (ValueError, UnicodeError):
                pass
        if not isinstance(result, dict):
            result = {}
        if checking:
            name = installed_model(result.get("models"), self.payload["model"])
            if name:
                self.payload["model"] = name
                self.send("/api/generate", self.payload)
                return
        warming = self.payload.get("prompt") == ""
        self.payload = None
        if warming:
            self.completed.emit(not checking and status == 200 and result.get("done") is True)
            return
        edited = self.edited_text(result) if not checking else None
        if edited is None:
            if status is None:
                self.failure = "Could not connect to local Ollama."
            elif status != 200:
                self.failure = "Local Ollama returned an error."
            elif checking:
                self.failure = "The selected local Ollama model is unavailable."
            else:
                self.failure = "Local Ollama did not return a complete edit."
        self.completed.emit(edited)

    @staticmethod
    def edited_text(result):
        if result.get("done") is not True or result.get("done_reason") == "length":
            return None
        try:
            parsed = json.loads(result.get("response", ""))
        except (TypeError, ValueError):
            return None
        text = parsed.get("output") if isinstance(parsed, dict) else None
        if not isinstance(text, str) or not text.strip() or "<think>" in text or "</think>" in text:
            return None
        return text.strip()
