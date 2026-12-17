#!/usr/bin/env bash
# Publish exactly the commit already reviewed and pushed to origin/main.
set -euo pipefail
cd "$(dirname "$0")/.."
fail() { echo "$*" >&2; exit 1; }
[[ $# == 0 || ( $# == 1 && $1 == --dry-run ) ]] || fail '用法: ./scripts/release.sh [--dry-run]'
commit=$(git rev-parse HEAD)
version=$(git show "$commit:pyproject.toml" | python3 -c 'import sys,tomllib; print(tomllib.load(sys.stdin.buffer)["project"]["version"])')
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "仅支持正式版 X.Y.Z，当前为 $version"
frontend=$(git show "$commit:frontend/package.json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')
[[ $frontend == "$version" ]] || fail "版本不一致，前端 $frontend，后端 $version"
tag=v$version
echo "准备发布 $tag ($commit)"
echo "附件 zems-$version-linux-x86_64.tar.gz 和对应 .sha256"
if [[ ${1:-} == --dry-run ]]; then
    echo '离线预览，仅检查 HEAD 中的版本，不推送、不构建。'
    exit 0
fi
git cat-file -e "$commit:.github/workflows/release.yml" || fail '请先提交发布工作流'
remote=$(git remote get-url --push origin)
case "$remote" in
    git@github.com:binbla/Zigbee-Environmental-Monitoring-System.git|https://github.com/binbla/Zigbee-Environmental-Monitoring-System|https://github.com/binbla/Zigbee-Environmental-Monitoring-System.git) ;;
    *) fail 'origin 推送目标不是 ZEMS 官方仓库，请检查 git remote -v' ;;
esac
refs=$(git ls-remote --refs "$remote" refs/heads/main 'refs/tags/v*')
grep -Fxq "$commit"$'\trefs/heads/main' <<<"$refs" || fail 'HEAD 与远端 main 不一致，请先核对并同步提交'
latest=$(awk '$2 ~ /^refs\/tags\/v[0-9]+\.[0-9]+\.[0-9]+$/ {print substr($2,11)}' <<<"$refs" | sort -V | tail -1)
if [[ -n $latest ]]; then
    [[ $latest != "$tag" ]] || fail "$tag 已存在。如构建失败，请在 Actions 中重新运行。"
    [[ $(printf '%s\n' "$latest" "$tag" | sort -V | tail -1) == "$tag" ]] || fail "已有更高版本 $latest"
fi
if [[ -n $(git status --porcelain) ]]; then
    echo '注意：未提交的修改不会进入发布包。' >&2
fi
git push --no-follow-tags "$remote" "$commit:refs/tags/$tag"
echo "已推送 $tag，请查看构建及发布结果"
echo 'https://github.com/binbla/Zigbee-Environmental-Monitoring-System/actions/workflows/release.yml'
