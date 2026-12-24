"""use_good_code.sh 回退機制測試：使用暫存真實 git repo 驗證五種情境與 requirements.txt 重裝。"""

import os
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = PROJECT_ROOT / ".github" / "scripts" / "use_good_code.sh"


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Tester")
    _git(repo, "config", "user.email", "tester@example.com")
    return repo


def _run_script(repo: Path, test_cmd: str, extra_env: dict[str, str] | None = None):
    env = os.environ.copy()
    env["TEST_CMD"] = test_cmd
    gh_output = repo / ".gh_output_tmp"
    if gh_output.exists():
        gh_output.unlink()
    env["GITHUB_OUTPUT"] = str(gh_output)
    # 其他 runner 檔案也一律指到暫存 repo：繼承外層的值會改到正式 workflow
    for name in ("GITHUB_PATH", "GITHUB_ENV", "GITHUB_STATE", "GITHUB_STEP_SUMMARY"):
        env[name] = str(repo / f".{name.lower()}_tmp")
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        ["bash", str(SCRIPT_PATH)],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    outputs: dict[str, str] = {}
    if gh_output.exists():
        for line in gh_output.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                outputs[k] = v
        gh_output.unlink()
    return proc, outputs


def test_case1_current_code_good(tmp_path):
    """必測 ①：目前版本好 → code=current、結束碼 0、檔案不變。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("GOOD\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-m", "commit A good")

    proc, outputs = _run_script(repo, "grep -q '^GOOD$' a.txt")
    assert proc.returncode == 0, proc.stderr
    assert outputs.get("code") == "current"
    assert (repo / "a.txt").read_text(encoding="utf-8") == "GOOD\n"
    assert _git(repo, "diff", "--cached") == ""


def test_case2_fallback_cleans_bad_files_preserves_output_and_git_index(tmp_path):
    """必測 ②：A 好、B 壞（改壞 a.txt、新增 b.txt、刪掉 c.txt）→ fallback 到 A：
    a.txt 還原、b.txt 不見、c.txt 回來；output/ 是最新內容；
    git diff --cached 是空的；接著改 output 並 git add -f output/ && git commit，這個 commit 只含 output。
    """
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("GOOD\n", encoding="utf-8")
    (repo / "c.txt").write_text("KEEP_C\n", encoding="utf-8")
    (repo / "output").mkdir()
    (repo / "output" / "data.json").write_text('{"v": 1}\n', encoding="utf-8")
    (repo / ".github").mkdir()
    (repo / ".github" / "wf.yml").write_text("v1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "A good")
    sha_a = _git(repo, "rev-parse", "--short", "HEAD")

    # Commit B: bad code + updated output & .github
    (repo / "a.txt").write_text("BAD\n", encoding="utf-8")
    (repo / "b.txt").write_text("EXTRA_BAD\n", encoding="utf-8")
    (repo / "c.txt").unlink()
    (repo / "output" / "data.json").write_text('{"v": 2}\n', encoding="utf-8")
    (repo / ".github" / "wf.yml").write_text("v2\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "B bad")
    sha_b = _git(repo, "rev-parse", "HEAD")

    proc, outputs = _run_script(repo, "grep -q '^GOOD$' a.txt && test -f c.txt")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert outputs.get("code") == "fallback"
    assert outputs.get("good_commit") == sha_a
    assert "::warning::" in proc.stdout

    # 檔案狀態驗證
    assert (repo / "a.txt").read_text(encoding="utf-8") == "GOOD\n"
    assert not (repo / "b.txt").exists()
    assert (repo / "c.txt").read_text(encoding="utf-8") == "KEEP_C\n"
    # output/ 與 .github/ 維持最新
    assert (repo / "output" / "data.json").read_text(encoding="utf-8") == '{"v": 2}\n'
    assert (repo / ".github" / "wf.yml").read_text(encoding="utf-8") == "v2\n"

    # HEAD 與 git index 未動
    assert _git(repo, "rev-parse", "HEAD") == sha_b
    assert _git(repo, "diff", "--cached") == ""

    # 接著改 output 並 git add -f output/ && git commit，這個 commit 只含 output
    (repo / "output" / "data.json").write_text('{"v": 3}\n', encoding="utf-8")
    _git(repo, "add", "-f", "output/")
    _git(repo, "commit", "-m", "update output")
    committed_files = _git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines()
    assert committed_files == ["output/data.json"]


def test_case3_skip_intermediate_bad_commit_and_clean_its_files(tmp_path):
    """必測 ③：A 好、B 壞（新增 d.txt）、C 也壞 → 回到 A，d.txt 不見。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("GOOD\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "A good")
    sha_a = _git(repo, "rev-parse", "--short", "HEAD")

    (repo / "a.txt").write_text("BAD_B\n", encoding="utf-8")
    (repo / "d.txt").write_text("FROM_B\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "B bad")

    (repo / "a.txt").write_text("BAD_C\n", encoding="utf-8")
    (repo / "d.txt").unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "C bad")

    proc, outputs = _run_script(repo, "grep -q '^GOOD$' a.txt")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert outputs.get("code") == "fallback"
    assert outputs.get("good_commit") == sha_a
    assert (repo / "a.txt").read_text(encoding="utf-8") == "GOOD\n"
    assert not (repo / "d.txt").exists()


def test_case4_all_bad_restores_head_and_exits_1(tmp_path):
    """必測 ④：全部壞 → 結束碼 1，檔案和 HEAD 一樣，印 ::error::。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("BAD_1\n", encoding="utf-8")
    (repo / "old.txt").write_text("OLD\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "A bad")

    (repo / "a.txt").write_text("BAD_2\n", encoding="utf-8")
    (repo / "old.txt").unlink()
    (repo / "head_only.txt").write_text("HEAD_ONLY\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "B bad")

    proc, _ = _run_script(repo, "grep -q '^GOOD$' a.txt")
    assert proc.returncode == 1
    assert "::error::" in proc.stdout or "::error::" in proc.stderr
    assert (repo / "a.txt").read_text(encoding="utf-8") == "BAD_2\n"
    assert (repo / "head_only.txt").read_text(encoding="utf-8") == "HEAD_ONLY\n"
    assert not (repo / "old.txt").exists()
    assert _git(repo, "diff") == ""
    assert _git(repo, "diff", "--cached") == ""


def test_case5_output_only_commits_after_bad_code_still_finds_good_a(tmp_path):
    """必測 ⑤：目前壞版本之後有只改 output 的 commit → 仍找得到 A，且 output 維持最新。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("GOOD\n", encoding="utf-8")
    (repo / "output").mkdir()
    (repo / "output" / "state.txt").write_text("1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "A good")
    sha_a = _git(repo, "rev-parse", "--short", "HEAD")

    (repo / "a.txt").write_text("BAD\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "B bad")

    for i in (2, 3):
        (repo / "output" / "state.txt").write_text(f"{i}\n", encoding="utf-8")
        _git(repo, "add", "output/")
        _git(repo, "commit", "-m", f"output only {i}")

    proc, outputs = _run_script(repo, "grep -q '^GOOD$' a.txt")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert outputs.get("code") == "fallback"
    assert outputs.get("good_commit") == sha_a
    assert (repo / "a.txt").read_text(encoding="utf-8") == "GOOD\n"
    assert (repo / "output" / "state.txt").read_text(encoding="utf-8") == "3\n"


def test_requirements_reinstall_when_changed(tmp_path):
    """規格一 #4：採用的版本 requirements.txt 和目前不同時，執行 PIP_CMD 重新安裝。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("GOOD\n", encoding="utf-8")
    (repo / "requirements.txt").write_text("pkg==1.0\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "A good")

    (repo / "a.txt").write_text("BAD\n", encoding="utf-8")
    (repo / "requirements.txt").write_text("pkg==2.0\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "B bad")

    marker = tmp_path / "pip_ran.txt"
    proc, outputs = _run_script(
        repo,
        "grep -q '^GOOD$' a.txt",
        extra_env={"PIP_CMD": f"cat requirements.txt > {marker}"},
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert outputs.get("code") == "fallback"
    assert marker.read_text(encoding="utf-8") == "pkg==1.0\n"


def test_test_cmd_reading_stdin_does_not_consume_commit_list(tmp_path):
    """必測：A 好、B 壞、C 壞，TEST_CMD 先 cat >/dev/null 再檢查檔案 → 仍回到 A、code=fallback。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("GOOD\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "A good")
    sha_a = _git(repo, "rev-parse", "--short", "HEAD")

    (repo / "a.txt").write_text("BAD_B\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "B bad")

    (repo / "a.txt").write_text("BAD_C\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "C bad")

    proc, outputs = _run_script(repo, "cat >/dev/null; grep -q '^GOOD$' a.txt")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert outputs.get("code") == "fallback"
    assert outputs.get("good_commit") == sha_a
    assert (repo / "a.txt").read_text(encoding="utf-8") == "GOOD\n"


def test_fallback_installs_candidate_dependencies_before_tests(tmp_path):
    """候選測試須在該版依賴安裝後執行，才可被選為發布程式。"""
    repo = _init_repo(tmp_path)
    (repo / "requirements.txt").write_text("pkg==1.0\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "candidate declares v1")
    (repo / "requirements.txt").write_text("pkg==2.0\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "head declares v2")

    (repo / "installed").write_text("pkg==2.0\n")
    proc, outputs = _run_script(
        repo,
        "grep -q 'pkg==1.0' installed && cmp requirements.txt installed",
        extra_env={"PIP_CMD": "cp requirements.txt installed"},
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert outputs.get("code") == "fallback"
