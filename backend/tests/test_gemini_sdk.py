"""End-to-end through the real google-genai SDK, without a key or the internet.

A local HTTP server stands in for generativelanguage.googleapis.com and speaks
its wire format. This checks what the other AI tests (which replace
llm.generate_json) cannot: that our request is well formed (system prompt,
JSON mode, response schema, temperature 0), that the SDK's reply is parsed
into our schema, and that a 429 is retried once after the wait Google asks
for, then reported as busy.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.ai import llm, policy
from app.config import get_settings
from tests.test_ai import docs, section  # noqa: F401  (fixtures)


class FakeGemini:
    def __init__(self):
        self.requests: list[dict] = []
        self.replies: list[tuple[int, dict]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append({"path": self.path, "key": self.headers.get("x-goog-api-key"), "body": body})
                status, payload = fake.replies.pop(0) if fake.replies else (500, {"error": {"code": 500}})
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, obj: dict):
        self.replies.append((200, {
            "candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(obj)}]}, "finishReason": "STOP"}],
            "modelVersion": "fake",
        }))

    def rate_limit(self, delay: str = "0s"):
        self.replies.append((429, {"error": {
            "code": 429, "message": "Resource has been exhausted", "status": "RESOURCE_EXHAUSTED",
            "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]}}))


@pytest.fixture
def gemini(monkeypatch):
    fake = FakeGemini()
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(settings, "gemini_base_url", fake.url)
    monkeypatch.setattr(settings, "gemini_timeout_seconds", 10)
    monkeypatch.setattr(llm, "_client", None)
    yield fake
    fake.server.shutdown()


def test_policy_question_through_the_real_sdk(as_, db, docs, gemini):  # noqa: F811
    s = section(db, "Jury Duty")
    line = min(s.line_numbers)
    gemini.answer({"answerable": True, "answer": "Up to 10 days of paid leave.", "section_id": s.id,
                   "line_numbers": [line], "personal_record_question": False})
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "How many days of jury duty leave?"})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["answerable"] is True and a["section"]["title"] == "Jury Duty"
    assert a["quotes"][0]["text"].startswith("Employees have up to 10 days of paid leave")

    req = gemini.requests[0]
    assert req["path"].endswith(f"/models/{get_settings().gemini_model}:generateContent")
    assert req["key"] == "test-key"
    body = req["body"]
    cfg = body["generationConfig"]
    assert cfg["responseMimeType"] == "application/json"
    assert cfg["temperature"] == 0
    schema = json.dumps(cfg.get("responseSchema") or cfg.get("responseJsonSchema"))
    for field in ("answerable", "section_id", "line_numbers", "personal_record_question"):
        assert field in schema
    assert "Answer only from the policy" in json.dumps(body["systemInstruction"])
    user_text = body["contents"][0]["parts"][0]["text"]
    assert "[S11] Jury Duty" in user_text and "<question>" in user_text


def test_rate_limit_is_retried_once_then_succeeds(as_, db, docs, gemini):  # noqa: F811
    s = section(db, "Holidays")
    gemini.rate_limit("0s")
    gemini.answer({"answerable": True, "answer": "A substitute day off.", "section_id": s.id,
                   "line_numbers": [min(s.line_numbers)], "personal_record_question": False})
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "What if I must work on a holiday?"})
    assert r.status_code == 200 and r.json()["answerable"] is True
    assert len(gemini.requests) == 2


def test_second_rate_limit_becomes_busy_message(as_, docs, gemini):  # noqa: F811
    gemini.rate_limit("0s")
    gemini.rate_limit("0s")
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Is there a dress code?"})
    assert r.status_code == 503
    assert r.json()["detail"] == "The AI service is busy, try again in a minute."
    assert len(gemini.requests) == 2


def test_retry_delay_is_read_from_google_details():
    class Err:
        details = {"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "17s"}]}}
    assert llm._retry_delay_seconds(Err()) == 17.0


def test_bad_key_gives_a_plain_message(as_, docs, gemini):  # noqa: F811
    gemini.replies.append((400, {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.",
                                           "status": "INVALID_ARGUMENT"}}))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "How long is bereavement leave?"})
    assert r.status_code == 502
    assert r.json()["detail"] == "The AI service rejected the API key. Check GEMINI_API_KEY."
    assert as_("emp").get("/api/dashboard").status_code == 200  # the rest of the app is unaffected


def test_malformed_model_reply_is_an_error_not_a_crash(as_, docs, gemini):  # noqa: F811
    gemini.replies.append((200, {"candidates": [{"content": {"role": "model", "parts": [{"text": "not json"}]},
                                                 "finishReason": "STOP"}]}))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "How long is bereavement leave?"})
    assert r.status_code == 502 and "unexpected format" in r.json()["detail"]


def test_resume_screening_through_the_real_sdk(as_, db, docs, gemini):  # noqa: F811
    hr = as_("hr")
    gemini.answer({"requirements": ["Strong programming skills in Python",
                                    "3+ years of professional software development experience"]})
    g = hr.post("/api/ai/screening/requirements/extract").json()
    assert [r["text"] for r in g["requirements"]] == ["Strong programming skills in Python",
                                                       "3+ years of professional software development experience"]
    from app.ai import documents, screening
    resume = screening.resumes(db)[0]
    py = next(ln.n for ln in documents.numbered_lines(resume.text) if "Python" in ln.text)
    gemini.answer({"results": [
        {"requirement_id": "R1", "supported": True, "line_numbers": [py], "reason": "Python is listed."},
        {"requirement_id": "R2", "supported": False, "line_numbers": [], "reason": "Only internships, dated 20XX."},
    ]})
    out = hr.post("/api/ai/screening/run", json={}).json()
    cells = out["grid"]["candidates"][0]["cells"]
    assert [c["status"] for c in cells] == ["supported", "not_shown"]
    assert "Python" in cells[0]["quotes"][0]["text"]
    sent = gemini.requests[-1]["body"]["contents"][0]["parts"][0]["text"]
    assert "R1: Strong programming skills in Python" in sent and "<resume>" in sent
