"""Keep every test metrics write out of live logs."""
import os
import tempfile

os.environ["JARVIS_METRICS_PATH"] = os.path.join(tempfile.mkdtemp(prefix="jarvis-test-metrics-"), "metrics.jsonl")
os.environ["JARVIS_METRICS_LABEL"] = "test"
