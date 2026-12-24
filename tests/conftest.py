import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


@pytest.fixture(autouse=True)
def hide_runner_files(monkeypatch):
    """在 GitHub Actions 裡跑測試時，任何測試都不能寫到真的 runner 檔案。"""
    for name in ("GITHUB_PATH", "GITHUB_ENV", "GITHUB_STATE", "GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def guard_real_agy(request, monkeypatch):
    if request.node.get_closest_marker("real") is not None:
        return

    from llm import agy

    original_run = agy.AgySummarizer._run
    subprocess_run = agy.subprocess.run

    def guarded_run(self, prompt):
        if agy.subprocess.run is subprocess_run:
            raise RuntimeError("測試不准呼叫真的 agy")
        return original_run(self, prompt)

    monkeypatch.setattr(agy.AgySummarizer, "_run", guarded_run)
