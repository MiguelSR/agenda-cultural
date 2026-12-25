"""The list of what is scheduled on Instagram lives in a GitHub release: a failed download isn't an empty list."""
import subprocess
import types

import pytest

from agenda import insta

REAL = insta.schedule_get  # conftest replaces it in every test


def test_a_failed_download_is_not_an_empty_list(monkeypatch):
    monkeypatch.setattr(insta.time, "sleep", lambda s: None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="", stderr="HTTP 502"))
    with pytest.raises(RuntimeError, match="502"):
        REAL()
