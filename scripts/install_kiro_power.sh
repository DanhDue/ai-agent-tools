#!/usr/bin/env bash
# Install or update the Kiro power of this kit.
#
#   scripts/install_kiro_power.sh           # the committed files of HEAD
#   scripts/install_kiro_power.sh v1.49.0   # the committed files of a tag or commit
#
# `kiro-cli powers install` takes a folder, not a URL, and copies everything in it, also what git
# ignores: worktrees with unmerged code, build output, local logs. So this installs an export.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/d3nexus-kiro.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

mkdir "$TMP/export"
git -C "$REPO" archive "${1:-HEAD}" | tar -x -C "$TMP/export"
# Kiro turns a link into an absolute one that points into this folder, which is deleted at the end.
cp -RL "$TMP/export" "$TMP/d3nexus"
kiro-cli powers install "$TMP/d3nexus"
