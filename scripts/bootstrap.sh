#!/bin/sh
# Fallback for a fresh user account. Do not modify shell profiles.
set -eu
tool=${1-}
case "$tool" in uv|gh) ;; *) exit 2 ;; esac
if command -v "$tool" >/dev/null || [ -x "$HOME/.local/bin/$tool" ]; then
    exit 0
fi

# Update these SHA-256 values from the two official release checksum files.
case "$tool-$(uname -s)-$(uname -m)" in
    uv-Linux-x86_64)
        target=x86_64-unknown-linux-gnu
        digest=5ef099434875a9c9178db4c6d058b829f9b0619aaf9258ee38dec848acc216b9 ;;
    uv-Linux-aarch64)
        target=aarch64-unknown-linux-gnu
        digest=8c02faed8eca1fba99194a9ee56c4795ff78d894bb28559cc2898257d7a88fef ;;
    uv-Darwin-arm64)
        target=aarch64-apple-darwin
        digest=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
    uv-Darwin-x86_64)
        target=x86_64-apple-darwin
        digest=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45 ;;
    gh-Linux-x86_64)
        target=linux_amd64
        digest=09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e ;;
    gh-Linux-aarch64)
        target=linux_arm64
        digest=46bb1b078dc84ce817b6a14dc1eeb3e1d7c7e6c16f61a84b73ed8a2f4466df02 ;;
    gh-Darwin-arm64)
        target=macOS_arm64
        digest=1d64e18a3b08c9c22109179b4c7e71efee59851afdcf36a67f0dbedbb77dc509 ;;
    gh-Darwin-x86_64)
        target=macOS_amd64
        digest=6cbee34b495083414c5d24539741b1cd0628ac96f8ee1007ca205f1a4a3f50c4 ;;
    *) exit 1 ;;
esac

if [ "$tool" = uv ]; then
    url="https://github.com/astral-sh/uv/releases/download/0.14.0/uv-$target.tar.gz"
    member="uv-$target/uv"
else
    case "$target" in macOS*) ext=zip ;; *) ext=tar.gz ;; esac
    url="https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_$target.$ext"
    member="gh_2.108.0_$target/bin/gh"
fi
bin="${HOME:?}/.local/bin"
mkdir -p "$bin"
tmp=$(mktemp -d "$bin/.bmxv-$tool.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
curl -fsSL --proto '=https' --proto-redir '=https' --max-time 120 -o "$tmp/download" "$url"
cd "$tmp"
if command -v sha256sum >/dev/null; then
    printf '%s  download\n' "$digest" | sha256sum -c -
else
    printf '%s  download\n' "$digest" | shasum -a 256 -c -
fi
case "$url" in
    *.zip) unzip -q download "$member" ;;
    *) tar -xzf download "$member" ;;
esac
"./$member" --version
# Do not overwrite an existing install.
ln "$member" "$bin/$tool"
