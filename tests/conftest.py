"""Keep every test metrics write out of live logs."""
import os
import tempfile
import pytest

os.environ["JARVIS_METRICS_PATH"] = os.path.join(tempfile.mkdtemp(prefix="jarvis-test-metrics-"), "metrics.jsonl")
os.environ["JARVIS_METRICS_LABEL"] = "test"


@pytest.fixture(autouse=True)
def isolate_injected_metrics_errors(request):
    if not request.node.get_closest_marker('injected_metrics_failure'):
        yield
        return
    from app import metrics
    before = metrics.metrics_errors
    yield
    metrics.metrics_errors = before
