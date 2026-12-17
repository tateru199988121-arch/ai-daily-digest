#!/usr/bin/env bash
set -euo pipefail

TEST_CMD="${TEST_CMD:-python -m pytest -q}"
PIP_CMD="${PIP_CMD:-pip install -r requirements.txt}"

write_output() {
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    printf '%s\n' "$1" >> "$GITHUB_OUTPUT"
  fi
}

# 1. 先在目前程式跑測試；通過就不動工作目錄直接結束
if bash -c "$TEST_CMD" </dev/null; then
  write_output "code=current"
  exit 0
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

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

  if bash -c "$TEST_CMD" </dev/null; then
    # 若採用版本的 requirements.txt 與目前 HEAD 不同，重新安裝依賴
    if ! git diff --quiet HEAD "$commit" -- requirements.txt 2>/dev/null; then
      if [ -f requirements.txt ]; then
        bash -c "$PIP_CMD" </dev/null
      fi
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
