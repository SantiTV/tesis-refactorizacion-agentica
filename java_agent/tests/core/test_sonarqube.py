import pytest
import requests

from java_agent.core.analysis.sonarqube import SonarQubeClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeSession:
    def get(self, url, **kwargs):
        if url.endswith("/api/measures/component"):
            return FakeResponse({"component": {"measures": [{"metric": "complexity", "value": "12"}]}})
        return FakeResponse({"issues": [{"message": "Rename this variable"}]})


def test_sonarqube_client_normalizes_measure_and_issues():
    report = SonarQubeClient(base_url="http://sonar", session=FakeSession()).report("demo")
    assert report["metrics"]["complexity"] == 12.0
    assert report["issues"][0]["message"] == "Rename this variable"


def test_sonarqube_client_explains_invalid_http_response():
    class BrokenSession:
        def get(self, url, **kwargs):
            raise requests.exceptions.ConnectionError("invalid response line")

    client = SonarQubeClient(base_url="http://localhost:9000", session=BrokenSession())
    with pytest.raises(RuntimeError, match="No se recibió una respuesta HTTP válida"):
        client.measures("demo")


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"component": None}, "no encontró el componente"),
        ({"component": {"measures": []}}, "no devolvió medidas"),
    ],
)
def test_sonarqube_client_rejects_missing_component_or_measures(payload, message):
    class EmptyMeasuresSession:
        def get(self, url, **kwargs):
            return FakeResponse(payload)

    client = SonarQubeClient(base_url="http://sonar", session=EmptyMeasuresSession())
    with pytest.raises(RuntimeError, match=message):
        client.measures("demo", component="demo:src/Foo.java")


def test_sonarqube_client_waits_until_compute_engine_success(monkeypatch):
    class TaskSession:
        def __init__(self):
            self.statuses = iter(("PENDING", "IN_PROGRESS", "SUCCESS"))

        def get(self, url, **kwargs):
            assert url.endswith("/api/ce/task")
            assert kwargs["params"] == {"id": "task-123"}
            return FakeResponse({"task": {"status": next(self.statuses)}})

    monkeypatch.setattr("java_agent.core.analysis.sonarqube.time.sleep", lambda _: None)
    task = SonarQubeClient(base_url="http://sonar", session=TaskSession()).wait_for_task(
        "task-123", timeout=1, poll_interval=0
    )
    assert task["status"] == "SUCCESS"


@pytest.mark.parametrize("status", ["FAILED", "CANCELED"])
def test_sonarqube_client_raises_for_terminal_compute_engine_failure(status):
    class TaskSession:
        def get(self, url, **kwargs):
            return FakeResponse({"task": {"status": status, "errorMessage": "analysis failed"}})

    client = SonarQubeClient(base_url="http://sonar", session=TaskSession())
    with pytest.raises(RuntimeError, match=f"estado {status}: analysis failed"):
        client.wait_for_task("task-123")


def test_sonarqube_client_raises_when_compute_engine_times_out():
    class TaskSession:
        def get(self, url, **kwargs):
            return FakeResponse({"task": {"status": "PENDING"}})

    client = SonarQubeClient(base_url="http://sonar", session=TaskSession())
    with pytest.raises(TimeoutError, match="Timeout esperando la tarea Compute Engine"):
        client.wait_for_task("task-123", timeout=0, poll_interval=0)