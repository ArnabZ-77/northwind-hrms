"""Grok (xAI) as a provider, against a local server that speaks the documented
Responses API (POST /v1/responses, text.format = json_schema). No key or internet."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.ai import llm
from app.config import get_settings
from tests.test_ai import docs, section  # noqa: F401  (fixtures)
from tests.test_gemini_sdk import gemini  # noqa: F401  (fixture: fake Gemini)


class FakeXAI:
    def __init__(self):
        self.requests: list[dict] = []
        self.replies: list[tuple[int, dict, dict]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
                status, payload, headers = fake.replies.pop(0) if fake.replies else (500, {"error": "no reply"}, {})
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, obj: dict):
        self.replies.append((200, {
            "id": "resp_1", "object": "response", "model": "grok-4.3", "status": "completed",
            "output": [
                {"type": "reasoning", "summary": []},
                {"type": "message", "role": "assistant",
                 "content": [{"type": "output_text", "text": json.dumps(obj)}]},
            ],
        }, {}))


@pytest.fixture
def xai(monkeypatch):
    fake = FakeXAI()
    s = get_settings()
    monkeypatch.setattr(s, "xai_api_key", "xai-test-key")
    monkeypatch.setattr(s, "xai_base_url", fake.url)
    monkeypatch.setattr(s, "grok_model", "grok-4.3")
    monkeypatch.setattr(s, "grok_fallback_models", "")
    monkeypatch.setattr(s, "gemini_timeout_seconds", 10)
    yield fake
    fake.server.shutdown()


def jury_answer(db):
    s = section(db, "Jury Duty")
    return {"answerable": True, "answer": "Up to 10 days.", "section_id": s.id,
            "line_numbers": [min(s.line_numbers)], "personal_record_question": False}


def test_grok_alone_turns_the_ai_on(as_, db, docs, xai):  # noqa: F811
    assert llm.providers() == ["grok"]
    assert as_("emp").get("/api/ai/status").json()["enabled"] is True
    xai.answer(jury_answer(db))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "How many days of jury duty leave?"})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["answerable"] is True and a["section"]["title"] == "Jury Duty" and a["model"] == "grok-4.3"
    assert a["quotes"][0]["text"].startswith("Employees have up to 10 days of paid leave")


def test_grok_request_follows_the_documented_responses_api(as_, db, docs, xai):  # noqa: F811
    xai.answer(jury_answer(db))
    as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty days?"})
    req = xai.requests[0]
    assert req["path"] == "/v1/responses"
    assert req["auth"] == "Bearer xai-test-key"
    body = req["body"]
    assert body["model"] == "grok-4.3"
    assert [m["role"] for m in body["input"]] == ["system", "user"]
    assert "Answer only from the policy" in body["input"][0]["content"]
    assert "<question>" in body["input"][1]["content"]
    fmt = body["text"]["format"]
    assert fmt["type"] == "json_schema" and fmt["strict"] is True and fmt["name"] == "PolicyAnswer"
    assert fmt["schema"]["additionalProperties"] is False
    assert set(fmt["schema"]["required"]) == {"answerable", "answer", "section_id", "line_numbers",
                                              "personal_record_question"}
    assert "temperature" not in body  # not documented for Grok's reasoning models


def test_nested_schemas_are_closed_too():
    from app.ai.screening import ScreenResult
    schema = llm.strict_schema(ScreenResult)
    inner = schema["$defs"]["RequirementResult"]
    assert inner["additionalProperties"] is False and set(inner["required"]) == {
        "requirement_id", "supported", "line_numbers", "reason"}


def test_gemini_out_of_quota_falls_back_to_grok(as_, db, docs, gemini, xai):  # noqa: F811
    """The situation that prompted adding Grok: Gemini's free daily quota used up."""
    assert llm.providers() == ["gemini", "grok"]
    gemini.daily_quota()
    xai.answer(jury_answer(db))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty days?"})
    assert r.status_code == 200 and r.json()["model"] == "grok-4.3"
    assert len(gemini.requests) == 1 and len(xai.requests) == 1
    # Next question goes straight to Grok: Gemini is skipped until its reset.
    xai.answer(jury_answer(db))
    assert as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty leave length?"}).status_code == 200
    assert len(gemini.requests) == 1 and len(xai.requests) == 2


def test_provider_order_can_put_grok_first(as_, db, docs, gemini, xai, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "ai_provider_order", "grok,gemini")
    assert llm.model_chain()[0] == "grok-4.3"
    xai.answer(jury_answer(db))
    assert as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty?"}).json()["model"] == "grok-4.3"
    assert gemini.requests == []


def test_grok_rate_limit_honours_retry_after_then_busy(as_, docs, xai):  # noqa: F811
    xai.replies.append((429, {"code": "slow_down", "error": "Too many requests"}, {"retry-after": "0"}))
    xai.replies.append((429, {"code": "slow_down", "error": "Too many requests"}, {"retry-after": "0"}))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty?"})
    assert r.status_code == 503 and r.json()["detail"] == llm.BUSY_MESSAGE
    assert len(xai.requests) == 2  # one retry after retry-after, then busy


def test_grok_bad_key_message(as_, docs, xai):  # noqa: F811
    xai.replies.append((401, {"error": "Incorrect API key provided"}, {}))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty?"})
    assert r.status_code == 502 and r.json()["detail"] == "The Grok service rejected the API key. Check XAI_API_KEY."


def test_grok_reply_without_output_text_is_an_error(as_, docs, xai):  # noqa: F811
    xai.replies.append((200, {"output": [{"type": "reasoning"}]}, {}))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty?"})
    assert r.status_code == 502 and "unexpected format" in r.json()["detail"]


def test_resume_screening_through_grok(as_, db, docs, xai):  # noqa: F811
    from app.ai import documents, screening
    hr = as_("hr")
    hr.put("/api/ai/screening/requirements", json={"requirements": ["Python", "Kubernetes"]})
    resume = screening.resumes(db)[0]
    py = next(ln.n for ln in documents.numbered_lines(resume.text) if "Python" in ln.text)
    xai.answer({"results": [
        {"requirement_id": "[R1]", "supported": True, "line_numbers": [py], "reason": "Listed."},
        {"requirement_id": "R2", "supported": False, "line_numbers": [], "reason": "Not mentioned."},
    ]})
    cells = hr.post("/api/ai/screening/run", json={}).json()["grid"]["candidates"][0]["cells"]
    assert [c["status"] for c in cells] == ["supported", "not_shown"]
    assert xai.requests[0]["body"]["text"]["format"]["name"] == "ScreenResult"



def test_grok_account_without_credits_is_explained_and_skipped(as_, db, docs, gemini, xai, monkeypatch):  # noqa: F811
    """Seen for real: a valid key on an xAI team with no credits returns 403 permission-denied."""
    no_credits = (403, {"code": "permission-denied",
                        "error": "Your newly created team doesn't have any credits or licenses yet."}, {})
    monkeypatch.setattr(get_settings(), "ai_provider_order", "grok,gemini")
    xai.replies.append(no_credits)
    gemini.answer(jury_answer(db))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty?"})
    assert r.status_code == 200 and r.json()["model"] == get_settings().gemini_model  # Gemini stepped in


def test_grok_only_without_credits_says_why(as_, docs, xai):  # noqa: F811
    xai.replies.append((403, {"code": "permission-denied",
                              "error": "Your newly created team doesn't have any credits or licenses yet."}, {}))
    r = as_("emp").post("/api/ai/policy/ask", json={"question": "Jury duty?"})
    assert r.status_code == 502 and "doesn't have any credits" in r.json()["detail"]
