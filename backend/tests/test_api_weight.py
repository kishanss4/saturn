"""The web API runs on a small serverless host, so it must not load the analysis libraries."""

import subprocess
import sys

HEAVY = ("torch", "transformers", "sklearn", "scipy")


def test_the_web_api_loads_without_the_analysis_libraries():
    check = f"import sys, saturn.api.main; print([m for m in {HEAVY!r} if m in sys.modules])"
    loaded = subprocess.run([sys.executable, "-c", check], capture_output=True, text=True, check=True)
    assert loaded.stdout.strip() == "[]"
