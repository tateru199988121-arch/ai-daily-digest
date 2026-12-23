"""正式發布流程（auto-update.yml）相關測試，隨 PR-B 提交。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_dispatch_inputs_are_data_in_both_workflows():
    """手動操作的字串只能以環境資料進入 shell，開關應使用布林型別。"""
    for path in (".github/workflows/auto-update.yml", "docs/auto-update.workflow.yml"):
        workflow = (ROOT / path).read_text()
        assert workflow.count("type: boolean") == 2
        assert '${{ inputs.force_podcast }}' in workflow
        assert '"${{ inputs.force_podcast }}"' not in workflow
        assert '"${{ inputs.podcast_langs' not in workflow


def test_pr_checks_and_locked_install():
    """PR 應執行本機可重跑的 lint/型別檢查，正式環境也要使用完整鎖檔。"""
    ci = (ROOT / ".github/workflows/code-check.yml").read_text()
    auto = (ROOT / ".github/workflows/auto-update.yml").read_text()
    assert "pull_request:" in ci
    assert "ruff check" in ci
    assert "mypy core" in ci
    assert "requirements.lock" in ci and "requirements.lock" in auto
    assert "edge-tts==" in (ROOT / "requirements.lock").read_text()
