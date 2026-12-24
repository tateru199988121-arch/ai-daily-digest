"""2026-12-24 停刊事故回歸：測試寫進真的 GITHUB_PATH，正式步驟的 python 被換成空環境。

需求原文：「GITHUB_PATH、GITHUB_ENV、GITHUB_STEP_SUMMARY、GITHUB_STATE 等 runner
檔案一起隔離」「正式步驟用的 python 能 import 必要套件，不行就讓 run 失敗」
「只有網路、額度這類暫時錯誤可以略過；ImportError、語法錯誤要變紅」。
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_good_code_fallback import _git, _init_repo, _run_script

ROOT = Path(__file__).resolve().parent.parent
RUN_CLI = ROOT / ".github" / "scripts" / "run_cli.py"
CHECK_RUNTIME = ROOT / ".github" / "scripts" / "check_runtime.py"
WORKFLOW = ROOT / ".github" / "workflows" / "auto-update.yml"
RUNNER_VARS = ("GITHUB_PATH", "GITHUB_ENV", "GITHUB_STATE", "GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT")


def _sentinels(tmp_path: Path) -> dict[str, str]:
    paths = {}
    for name in RUNNER_VARS:
        sentinel = tmp_path / f"real_{name}"
        sentinel.write_text("", encoding="utf-8")
        paths[name] = str(sentinel)
    return paths


def _fallback_repo(tmp_path: Path) -> Path:
    """A 好、B 壞，且帶 requirements.txt：回退時會建立候選環境。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("GOOD\n", encoding="utf-8")
    (repo / "requirements.txt").write_text("pkg==1.0\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "A good")
    (repo / "a.txt").write_text("BAD\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "B bad")
    return repo


def test_fallback_helper_never_writes_outer_runner_files(tmp_path, monkeypatch):
    """外層（正式 workflow）的 runner 檔案在跑完回退測試後必須仍是空的。"""
    outer = _sentinels(tmp_path)
    for name, path in outer.items():
        monkeypatch.setenv(name, path)

    proc, _ = _run_script(_fallback_repo(tmp_path), "grep -q '^GOOD$' a.txt", extra_env={"PIP_CMD": "true"})

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert {name: Path(path).read_text() for name, path in outer.items()} == dict.fromkeys(RUNNER_VARS, "")


def test_script_hides_runner_files_from_test_command(tmp_path):
    """被測的程式（含回退到的舊版測試）拿不到任何 runner 檔案。"""
    runner = _sentinels(tmp_path)
    leak = "; ".join(f'echo leaked >> "${{{name}:-/dev/null}}"' for name in RUNNER_VARS)

    proc, outputs = _run_script(
        _fallback_repo(tmp_path),
        f"{leak}; grep -q '^GOOD$' a.txt",
        extra_env={**runner, "PIP_CMD": "true"},
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    for name in ("GITHUB_ENV", "GITHUB_STATE", "GITHUB_STEP_SUMMARY"):
        assert Path(runner[name]).read_text() == "", name
    assert "leaked" not in Path(runner["GITHUB_PATH"]).read_text()
    assert "leaked" not in Path(runner["GITHUB_OUTPUT"]).read_text()


def test_real_fallback_still_switches_python_environment(tmp_path):
    """真的退回舊版時，腳本自己仍要把候選環境交給後續步驟。"""
    runner = _sentinels(tmp_path)

    proc, _ = _run_script(
        _fallback_repo(tmp_path),
        "grep -q '^GOOD$' a.txt",
        extra_env={**runner, "PIP_CMD": "true"},
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    [candidate_bin] = Path(runner["GITHUB_PATH"]).read_text().splitlines()
    assert (Path(candidate_bin) / "python").exists()
    assert "code=fallback" in Path(runner["GITHUB_OUTPUT"]).read_text()


def test_pytest_process_hides_runner_files_from_every_test(tmp_path):
    """任何測試（不只回退測試）看到的環境都沒有 runner 檔案變數。"""
    probe = "tests/test_runner_isolation.py::test_probe_runner_vars"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", probe],
        cwd=ROOT,
        env={**os.environ, **_sentinels(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout


def test_probe_runner_vars():
    assert [name for name in RUNNER_VARS if name in os.environ] == []


def _run_module(tmp_path: Path, source: str):
    (tmp_path / "victim.py").write_text(source, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(RUN_CLI), "victim", "--flag"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "source, expected",
    [
        ("raise SystemExit(0)", 0),
        ("raise SystemExit(1)", 1),  # CLI 自己判定的暫時失敗
        ("raise SystemExit(2)", 2),  # 上傳失敗
        ("raise ConnectionError('net down')", 1),
        ("raise TimeoutError('slow')", 1),
        ("import httpx; raise httpx.ConnectError('net down')", 1),
        ("import no_such_package", 70),
        ("def broken(:", 70),
        ("raise TypeError('bug')", 70),
        ("import sys; assert sys.argv[1:] == ['--flag']; assert __name__ == '__main__'", 0),
    ],
)
def test_run_cli_separates_transient_errors_from_code_errors(tmp_path, source, expected):
    proc = _run_module(tmp_path, source + "\n")
    assert proc.returncode == expected, proc.stderr


def _check_runtime(cwd: Path, *flags: str):
    return subprocess.run(
        [sys.executable, *flags, str(CHECK_RUNTIME)],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def test_check_runtime_passes_on_this_repo():
    proc = _check_runtime(ROOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_check_runtime_fails_when_packages_are_missing():
    """事故現場：python 是沒裝套件的環境（-S 模擬看不到 site-packages）。"""
    proc = _check_runtime(ROOT, "-S")
    assert proc.returncode != 0
    assert "httpx" in proc.stdout + proc.stderr


@pytest.mark.parametrize("source", ["def broken(:\n", "import no_such_package\n"])
def test_check_runtime_fails_on_broken_module(tmp_path, source):
    package = tmp_path / "cli"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "broken.py").write_text(source)

    proc = _check_runtime(tmp_path)

    assert proc.returncode != 0
    assert "cli.broken" in proc.stdout + proc.stderr


def test_workflow_checks_runtime_between_test_guard_and_publishing():
    text = WORKFLOW.read_text(encoding="utf-8")
    guard = text.index("bash .github/scripts/use_good_code.sh")
    check = text.index("python .github/scripts/check_runtime.py")
    first_publish = text.index("- name: Fetch AI sources and update digests")
    # GITHUB_PATH 到下一個 step 才生效，所以檢查必須是獨立的 step
    assert guard < text.index("- name:", guard) < check < first_publish
    for module in ("cli.update", "cli.podcast", "cli.social"):
        assert f"python .github/scripts/run_cli.py {module} " in text
        assert f"python -m {module} " not in text


def test_workflow_copy_in_docs_is_identical():
    copy = ROOT / "docs" / "auto-update.workflow.yml"
    assert copy.read_bytes() == WORKFLOW.read_bytes()
