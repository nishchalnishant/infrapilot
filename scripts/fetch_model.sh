#!/usr/bin/env bash
# Download the fine-tuned intent model (ONNX) from a GitHub release into ml/artifacts/intent-onnx.
# Checks the SHA-256 before unpacking. See ADR 038.
set -euo pipefail

TAG="${INTENT_MODEL_TAG:-intent-model-v1}"
REPO="nishchalnishant/infrapilot"
ASSET="intent-onnx.tar.gz"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/ml/artifacts"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [ -f "$DEST/intent-onnx/model.onnx" ] && [ "${FORCE:-0}" != "1" ]; then
  echo "model already at $DEST/intent-onnx (FORCE=1 to re-download)"
  exit 0
fi

if command -v gh >/dev/null 2>&1; then
  gh release download "$TAG" -R "$REPO" -p "$ASSET" -p "$ASSET.sha256" -D "$TMP"
else
  base="https://github.com/$REPO/releases/download/$TAG"
  curl -fsSL -o "$TMP/$ASSET" "$base/$ASSET"
  curl -fsSL -o "$TMP/$ASSET.sha256" "$base/$ASSET.sha256"
fi

(cd "$TMP" && shasum -a 256 -c "$ASSET.sha256")
mkdir -p "$DEST"
rm -rf "$DEST/intent-onnx"
tar -xzf "$TMP/$ASSET" -C "$DEST"
echo "model ready at $DEST/intent-onnx"
