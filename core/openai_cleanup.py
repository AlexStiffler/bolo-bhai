import json

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

from core.openai_protocol import ENDPOINT, read_edit, request_body
from windows.credentials import get_key


class OpenAIRefiner(QObject):
    completed = Signal(object)

    def __init__(self, parent, managed=None):
        super().__init__(parent)
        self.managed = managed
        self.network = QNetworkAccessManager(self)
        self.reply = None
        self.failure = None

    def start(self, text, custom=""):
        self.failure = None
        if self.managed:
            endpoint, key = self.managed
            body = {"text": text}
        else:
            endpoint = ENDPOINT
            body = request_body(text, custom)
            try:
                key = get_key()
            except (OSError, UnicodeError):
                key = ""
        if not key:
            self.failure = "Add an OpenAI API key in Dashboard → Writing."
            self.completed.emit(None)
            return
        request = QNetworkRequest(QUrl(endpoint))
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
        )
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        request.setRawHeader(b"Authorization", ("Bearer " + key).encode("ascii"))
        reply = self.network.post(request, json.dumps(body).encode("utf-8"))
        self.reply = reply
        reply.finished.connect(lambda: self.finished(reply))

    def finished(self, reply):
        reply.deleteLater()
        if self.reply is not reply:
            return
        self.reply = None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        edited = read_edit(bytes(reply.readAll())) if status == 200 else None
        if edited is None:
            self.failure = {
                401: "OpenAI rejected the API key.",
                403: "The key does not have access to OpenAI cleanup.",
                429: "OpenAI reported a rate limit or unavailable API quota.",
                200: "OpenAI did not return a complete edit.",
            }.get(status, "OpenAI cleanup could not connect or complete.")
        self.completed.emit(edited)

    def abort(self):
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.abort()
