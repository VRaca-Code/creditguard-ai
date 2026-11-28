"""LangGraph tests skip where the packages are missing, except when CREDITGUARD_REQUIRE_LANGGRAPH=1 (set in CI):
then a missing package fails the run, so these tests can never silently skip there."""
import os

import pytest

if os.environ.get("CREDITGUARD_REQUIRE_LANGGRAPH") == "1":
    import langchain_core  # noqa: F401
    import langgraph  # noqa: F401
else:
    pytest.importorskip("langgraph")
    pytest.importorskip("langchain_core")
