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

    def daily_quota(self, delay: str = "62894s"):
        """The exact shape Google returned for the free tier's 20 requests per day per model."""
        self.replies.append((429, {"error": {
            "code": 429, "status": "RESOURCE_EXHAUSTED",
            "message": "You exceeded your current quota, please check your plan and billing details.",
            "details": [
                {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
                    "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                    "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}]},
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]}}))


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(llm, "OVERLOAD_BACKOFF_SECONDS", (0.0,))
    fake = FakeGemini()
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(settings, "gemini_base_url", fake.url)
    monkeypatch.setattr(settings, "gemini_timeout_seconds", 10)
    monkeypatch.setattr(settings, "gemini_fallback_models", "")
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
    assert r.json()["detail"] == "The Gemini service rejected the API key. Check GEMINI_API_KEY."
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


def overloaded(fake):
    fake.replies.append((503, {"error": {"code": 503, "status": "UNAVAILABLE",
                                         "message": "This model is currently experiencing high demand."}}))


def test_overloaded_model_is_retried_then_succeeds(as_, db, docs, gemini):  # noqa: F811
    """Seen with the real key: random 503 'high demand' replies. One quick retry absorbs a blip."""
    s = section(db, "Notice")
    overloaded(gemini)
    gemini.answer({"answerable": True, "answer": "10 days.", "section_id": s.id,
                   "line_numbers": [min(s.line_numbers)], "personal_record_question": False})
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "How much notice is needed?"})
    assert r.status_code == 200 and r.json()["answerable"] is True
    assert len(gemini.requests) == 2


def test_overload_that_does_not_clear_says_busy(as_, docs, gemini):  # noqa: F811
    overloaded(gemini)
    overloaded(gemini)
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "How much notice is needed?"})
    assert r.status_code == 503 and r.json()["detail"] == "The AI service is busy, try again in a minute."
    assert len(gemini.requests) == 2


def test_overloaded_primary_falls_back_to_the_next_model(as_, db, docs, gemini, monkeypatch):  # noqa: F811
    """What happened with the real key: 3.8 overloaded, 3.6/3.5 answering."""
    monkeypatch.setattr(get_settings(), "gemini_fallback_models", "backup-model")
    s = section(db, "Bereavement Leave")
    overloaded(gemini)
    overloaded(gemini)
    gemini.answer({"answerable": True, "answer": "Three days.", "section_id": s.id,
                   "line_numbers": [min(s.line_numbers)], "personal_record_question": False})
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "How long is bereavement leave?"})
    assert r.status_code == 200 and r.json()["model"] == "backup-model"
    assert [q["path"].split("/models/")[1] for q in gemini.requests] == [
        f"{get_settings().gemini_model}:generateContent"] * 2 + ["backup-model:generateContent"]
    from app.models import AIRun
    assert db.query(AIRun).filter_by(feature="policy", status="ok").one().model == "backup-model"


def test_timeout_moves_to_the_next_model_without_waiting(as_, db, docs, gemini, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "gemini_fallback_models", "backup-model")
    s = section(db, "Jury Duty")
    gemini.replies.append((504, {"error": {"code": 504, "status": "DEADLINE_EXCEEDED",
                                           "message": "Deadline expired before operation could complete."}}))
    gemini.answer({"answerable": True, "answer": "Ten days.", "section_id": s.id,
                   "line_numbers": [min(s.line_numbers)], "personal_record_question": False})
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty days?"})
    assert r.status_code == 200 and len(gemini.requests) == 2



def test_failed_model_is_skipped_for_the_next_question(as_, db, docs, gemini, monkeypatch):  # noqa: F811
    """Measured with the real key: without this every question waited ~45 s on the overloaded model."""
    monkeypatch.setattr(get_settings(), "gemini_fallback_models", "backup-model")
    s = section(db, "Holidays")
    good = {"answerable": True, "answer": "A substitute day.", "section_id": s.id,
            "line_numbers": [min(s.line_numbers)], "personal_record_question": False}
    gemini.replies.append((504, {"error": {"code": 504, "status": "DEADLINE_EXCEEDED", "message": "Deadline"}}))
    gemini.answer(good)
    assert as_("emp").post("/api/ai/policy/ask", json={"question": "Working on a holiday?"}).status_code == 200
    gemini.answer(good)
    assert as_("emp").post("/api/ai/policy/ask", json={"question": "Work on holidays?"}).status_code == 200
    paths = [q["path"].split("/models/")[1].split(":")[0] for q in gemini.requests]
    assert paths == [get_settings().gemini_model, "backup-model", "backup-model"]



def test_rate_limit_moves_to_next_model_without_waiting(as_, db, docs, gemini, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "gemini_fallback_models", "backup-model")
    s = section(db, "Notice")
    gemini.rate_limit("30s")
    gemini.answer({"answerable": True, "answer": "10 days.", "section_id": s.id,
                   "line_numbers": [min(s.line_numbers)], "personal_record_question": False})
    import time as _t
    started = _t.monotonic()
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Notice needed?"})
    assert r.status_code == 200 and r.json()["model"] == "backup-model"
    assert _t.monotonic() - started < 10  # did not sit out the 30 s



def test_daily_quota_message_and_no_more_calls(as_, docs, gemini, monkeypatch):  # noqa: F811
    """Hit for real on the free tier (20 requests per day per model): no pointless waits or retries."""
    monkeypatch.setattr(get_settings(), "gemini_fallback_models", "backup-model")
    gemini.daily_quota()
    gemini.daily_quota()
    import time as _t
    started = _t.monotonic()
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Notice needed?"})
    assert r.status_code == 503 and "daily free-tier limit has been used up" in r.json()["detail"]
    assert "17 hours" in r.json()["detail"]
    assert len(gemini.requests) == 2 and _t.monotonic() - started < 10
    # The next question is refused at once without calling Google at all.
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Another question?"})
    assert r.status_code == 503 and len(gemini.requests) == 2
