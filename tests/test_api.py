LONG_TEXT = ("Нейросети меняют разработку ПО. Команды используют их для генерации кода и тестов. "
             "Это ускоряет релизы, но требует аккуратного контроля качества. "
             "Хороший процесс включает ревью, линтеры и автотесты.")


def test_valid_request(client_ok):
    http, stub = client_ok
    resp = http.post("/api/v1/summarize", json={"text": LONG_TEXT, "max_sentences": 2})
    assert resp.status_code == 200
    data = resp.json()
    assert data["source"] == "model"
    assert data["summary"]
    assert data["cached"] is False
    assert stub.calls == 1


def test_validation_error(client_ok):
    http, _ = client_ok
    resp = http.post("/api/v1/summarize", json={"text": "коротко"})
    assert resp.status_code == 422


def test_missing_field(client_ok):
    http, _ = client_ok
    resp = http.post("/api/v1/summarize", json={"max_sentences": 3})
    assert resp.status_code == 422


def test_text_too_long(client_ok):
    http, _ = client_ok
    resp = http.post("/api/v1/summarize", json={"text": "а" * 20001})
    assert resp.status_code == 422
    assert "Максимальная длина" in resp.json()["detail"]


def test_fallback_on_llm_failure(client_failing):
    http, _ = client_failing
    resp = http.post("/api/v1/summarize", json={"text": LONG_TEXT})
    assert resp.status_code == 200
    data = resp.json()
    assert data["source"] == "fallback"
    assert data["summary"]


def test_cache_hit(client_ok):
    http, stub = client_ok
    payload = {"text": LONG_TEXT, "max_sentences": 3}
    first = http.post("/api/v1/summarize", json=payload).json()
    second = http.post("/api/v1/summarize", json=payload).json()
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["summary"] == first["summary"]
    assert stub.calls == 1  # модель вызвана только один раз


def test_health(client_ok):
    http, _ = client_ok
    assert http.get("/health").json() == {"status": "ok"}
