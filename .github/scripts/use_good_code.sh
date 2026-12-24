#!/usr/bin/env bash
set -euo pipefail

TEST_CMD="${TEST_CMD:-python -m pytest -q}"
PIP_CMD="${PIP_CMD:-}"
BASE_PYTHON="$(command -v python || command -v python3)"
BASE_PATH="$PATH"

write_output() {
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    printf '%s\n' "$1" >> "$GITHUB_OUTPUT"
  fi
}

# 被測的程式拿不到任何 runner 檔案：測試寫進真的 GITHUB_PATH 會換掉後續步驟的 python
run_tests() {
  env -u GITHUB_PATH -u GITHUB_ENV -u GITHUB_STATE -u GITHUB_STEP_SUMMARY -u GITHUB_OUTPUT \
    bash -c "$TEST_CMD" </dev/null
}

# 1. 先在目前程式跑測試；通過就不動工作目錄直接結束
if run_tests; then
  write_output "code=current"
  exit 0
fi

TMP_DIR="$(mktemp -d)"
CANDIDATE_ENV=""
trap 'rm -rf "$TMP_DIR"; if [ -n "$CANDIDATE_ENV" ]; then rm -rf "$CANDIDATE_ENV"; fi' EXIT

MANAGED_FILE="$TMP_DIR/managed_files.txt"
COMMITS_FILE="$TMP_DIR/commits.txt"
EXTRACT_DIR="$TMP_DIR/extract"

list_code_files() {
  git -c core.quotepath=false ls-tree -r --name-only "$1" | while IFS= read -r path; do
    case "$path" in
      output/*|output|.github/*|.github) continue ;;
      *) printf '%s\n' "$path" ;;
    esac
  done
}

cleanup_empty_parents() {
  local dir="$1"
  while [ "$dir" != "." ] && [ "$dir" != "/" ] && [ "$dir" != "output" ] && [ "$dir" != ".github" ] && [ "$dir" != ".git" ]; do
    if ! rmdir "$dir" 2>/dev/null; then
      break
    fi
    dir="$(dirname "$dir")"
  done
}

restore_tree() {
  local target_commit="$1"

  # 清除前一次版本留下的程式檔案（不動 output/ 與 .github/，不動 git index 與 HEAD）
  if [ -f "$MANAGED_FILE" ]; then
    while IFS= read -r old_path; do
      [ -z "$old_path" ] && continue
      case "$old_path" in
        output/*|output|.github/*|.github) continue ;;
      esac
      if [ -e "$old_path" ] || [ -L "$old_path" ]; then
        rm -f "$old_path"
        cleanup_empty_parents "$(dirname "$old_path")"
      fi
    done < "$MANAGED_FILE"
  fi

  rm -rf "$EXTRACT_DIR"
  mkdir -p "$EXTRACT_DIR"
  git archive "$target_commit" | tar -xf - -C "$EXTRACT_DIR"
  rm -rf "$EXTRACT_DIR/output" "$EXTRACT_DIR/.github"
  (cd "$EXTRACT_DIR" && tar -cf - .) | tar -xf -

  list_code_files "$target_commit" > "$MANAGED_FILE"
}

list_code_files HEAD > "$MANAGED_FILE"
git log --format=%H -n 20 -- . ':!output' ':!.github' > "$COMMITS_FILE"

while IFS= read -r commit; do
  [ -z "$commit" ] && continue

  # 跳過程式內容與目前 HEAD 相同的 commit
  if git diff --quiet "$commit" HEAD -- . ':!output' ':!.github'; then
    continue
  fi

  restore_tree "$commit"

  export PATH="$BASE_PATH"
  if [ -n "$CANDIDATE_ENV" ]; then
    rm -rf "$CANDIDATE_ENV"
    CANDIDATE_ENV=""
  fi

  dependency_file=""
  if [ -f requirements.lock ]; then
    dependency_file=requirements.lock
  elif [ -f requirements.txt ]; then
    dependency_file=requirements.txt
  fi

  if [ -n "$dependency_file" ]; then
    CANDIDATE_ENV="$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/digest-fallback.XXXXXXXX")"
    if ! "$BASE_PYTHON" -m venv "$CANDIDATE_ENV" </dev/null; then
      echo "::warning::無法建立候選版本的 Python 環境。"
      continue
    fi
    export PATH="$CANDIDATE_ENV/bin:$BASE_PATH"
    if [ -n "$PIP_CMD" ]; then
      if ! bash -c "$PIP_CMD" </dev/null; then
        continue
      fi
    elif ! python -m pip install -r "$dependency_file" </dev/null; then
      echo "::warning::候選版本依賴安裝失敗，繼續測試更早的版本。"
      continue
    fi
  fi

  if run_tests; then
    if [ -n "$CANDIDATE_ENV" ] && [ -n "${GITHUB_PATH:-}" ]; then
      printf '%s\n' "$CANDIDATE_ENV/bin" >> "$GITHUB_PATH"
      CANDIDATE_ENV=""
    fi

    short_sha="$(git rev-parse --short "$commit")"
    write_output "code=fallback"
    write_output "good_commit=${short_sha}"
    echo "::warning::目前程式未通過測試，已自動改用前一個正常版本（${short_sha}）執行。"
    exit 0
  fi
done < "$COMMITS_FILE"

# 全部候選版本皆未通過：還原為原本 HEAD 並失敗
restore_tree HEAD
echo "::error::最近 20 個程式版本皆未通過測試，已還原為目前版本並中止執行。"
exit 1
