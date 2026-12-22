#!/usr/bin/env bash
# The signed release APK in CI (mobile.yml), with the key the person made with scripts/imza-anahtari.ps1 and keeps as
# repository secrets. Two are enough: CORTEX_KEYSTORE_BASE64 (the .pfx or .jks file) and CORTEX_KEYSTORE_PASSWORD. The
# key's name in the store is read from the store itself, and its password is the store's own; CORTEX_KEY_ALIAS and
# CORTEX_KEY_PASSWORD, when set, are used instead.
# Usage: scripts/imzali-apk.sh <gradle arguments>   (from mobile/android)
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
: "${CORTEX_KEYSTORE_BASE64:?}"
export CORTEX_KEYSTORE_PASSWORD="${CORTEX_KEYSTORE_PASSWORD:-}"
if [ -z "$CORTEX_KEYSTORE_PASSWORD" ]; then
  echo "::error::CORTEX_KEYSTORE_PASSWORD sirri yok: imza anahtarinin parolasini da ekle (mobile/README.md, Güncelleme)." >&2
  exit 1
fi

folder="$(mktemp -d)"
trap 'rm -rf "$folder"' EXIT
export CORTEX_KEYSTORE="$folder/cortex-imza"
# A line end the clipboard added is not part of the file.
if ! printf '%s' "$CORTEX_KEYSTORE_BASE64" | tr -d ' \r\n' | base64 -d > "$CORTEX_KEYSTORE" 2>/dev/null; then
  echo "::error::CORTEX_KEYSTORE_BASE64 sirri base64 degil: anahtari yeniden yapistir (mobile/README.md, Güncelleme)." >&2
  exit 1
fi
unset CORTEX_KEYSTORE_BASE64

if ! listed="$(keytool -J-Duser.language=en -list -v -keystore "$CORTEX_KEYSTORE" -storepass:env CORTEX_KEYSTORE_PASSWORD 2>/dev/null)"; then
  echo "::error::Imza anahtari acilmadi: CORTEX_KEYSTORE_PASSWORD bu anahtarin parolasi degil ya da CORTEX_KEYSTORE_BASE64 eksik yapistirilmis." >&2
  exit 1
fi
if [ -z "${CORTEX_KEY_ALIAS:-}" ]; then
  CORTEX_KEY_ALIAS="$(sed -n 's/^Alias name: //p' <<< "$listed" | head -n 1)"
  if [ -z "$CORTEX_KEY_ALIAS" ]; then
    echo "::error::Imza dosyasinda anahtar yok: scripts/imza-anahtari.ps1 ile yeniden yap." >&2
    exit 1
  fi
fi
export CORTEX_KEY_ALIAS
export CORTEX_KEY_PASSWORD="${CORTEX_KEY_PASSWORD:-$CORTEX_KEYSTORE_PASSWORD}"

"$here/gradle-ci.sh" "$@"
