#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$HOME/.local/bin" "$HOME/.local/lib"
touch "$HOME/.bashrc"

# Ensure ~/.bashrc runs in non-interactive shells and exports tool paths.
sed -i '/case \$- in/,/esac/d' "$HOME/.bashrc" 2>/dev/null || true

add_bashrc_line() {
  local line="$1"
  grep -qxF "$line" "$HOME/.bashrc" || echo "$line" >> "$HOME/.bashrc"
}

add_bashrc_line 'export LANG=C.UTF-8'
add_bashrc_line 'export PATH="$HOME/.local/bin:$PATH"'
add_bashrc_line 'export PIPENV_PYTHON="3.14"'
add_bashrc_line 'export SAPPHIRE_BIN="$HOME/.local/bin/sapphire"'
add_bashrc_line 'export LUA_PATH="./?.lua;./?/init.lua;$HOME/.local/share/lua/5.1/?.lua;$HOME/.local/share/lua/5.1/?/init.lua;;"'
add_bashrc_line 'export LUA_CPATH="./?.so;$HOME/.local/lib/lua/5.1/?.so;;"'
add_bashrc_line 'export LUA_INIT='\''local ok, u = pcall(require, "lua-utf8"); if ok then _G.utf8 = u; package.preload["utf8"] = function() return u end end'\'''

sed -i '/^export SAPPHIRE_HOME=/d' "$HOME/.bashrc"
echo "export SAPPHIRE_HOME=\"$REPO_ROOT\"" >> "$HOME/.bashrc"

export LANG=C.UTF-8
export PATH="$HOME/.local/bin:$PATH"
export PIPENV_PYTHON="3.14"
export SAPPHIRE_HOME="$REPO_ROOT"
export SAPPHIRE_BIN="$HOME/.local/bin/sapphire"
export LUA_PATH="./?.lua;./?/init.lua;$HOME/.local/share/lua/5.1/?.lua;$HOME/.local/share/lua/5.1/?/init.lua;;"
export LUA_CPATH="./?.so;$HOME/.local/lib/lua/5.1/?.so;;"
export LUA_INIT='local ok, u = pcall(require, "lua-utf8"); if ok then _G.utf8 = u; package.preload["utf8"] = function() return u end end'

# 1. Python 3.14 & Pipenv via uv
if [ ! -x "$HOME/.local/bin/python3.14" ]; then
  uv python install 3.14 --default
fi
if [ ! -x "$HOME/.local/bin/pipenv" ]; then
  uv tool install pipenv
fi

# 2. ANTLR 4.13.2 CLI wrapper (checksum-verified, matching ci.yml)
ANTLR_JAR="$HOME/.local/lib/antlr-4.13.2-complete.jar"
ANTLR_SHA256="eae2dfa119a64327444672aff63e9ec35a20180dc5b8090b7a6ab85125df4d76"
if [ ! -f "$ANTLR_JAR" ]; then
  curl -fsSL \
    "https://www.antlr.org/download/antlr-4.13.2-complete.jar" \
    -o "$ANTLR_JAR"
fi
echo "${ANTLR_SHA256}  ${ANTLR_JAR}" | sha256sum -c -
cat > "$HOME/.local/bin/antlr" << 'EOF'
#!/bin/sh
exec java -jar "$HOME/.local/lib/antlr-4.13.2-complete.jar" "$@"
EOF
chmod +x "$HOME/.local/bin/antlr"
ln -sfn "$HOME/.local/bin/antlr" "$HOME/.local/bin/antlr4"

# 3. LuaJIT 2.1, LuaRocks 3.13.0, and luautf8 (for Lua 5.1 target & E2E tests)
tmpdir=""
cleanup() {
  if [ -n "$tmpdir" ] && [ -d "$tmpdir" ]; then
    rm -rf "$tmpdir"
  fi
}
trap cleanup EXIT

if [ ! -x "$HOME/.local/bin/luajit" ]; then
  tmpdir="${tmpdir:-$(mktemp -d)}"
  git clone --depth 1 https://github.com/LuaJIT/LuaJIT.git "$tmpdir/LuaJIT"
  make -C "$tmpdir/LuaJIT" -j"$(nproc)" PREFIX="$HOME/.local"
  make -C "$tmpdir/LuaJIT" install PREFIX="$HOME/.local"
  luajit_bin="$(ls "$HOME/.local/bin"/luajit-2.1* | head -n 1)"
  ln -sfn "$luajit_bin" "$HOME/.local/bin/luajit"
fi
ln -sfn "$HOME/.local/bin/luajit" "$HOME/.local/bin/lua"
ln -sfn "$HOME/.local/bin/luajit" "$HOME/.local/bin/lua5.1"

if [ ! -x "$HOME/.local/bin/luarocks" ] || \
   ! "$HOME/.local/bin/luarocks" --version | head -n 1 | \
     grep -Eq '3\.(1[2-9]|[2-9][0-9])'; then
  tmpdir="${tmpdir:-$(mktemp -d)}"
  LR_URL="https://luarocks.github.io/luarocks/releases/luarocks-3.13.0.tar.gz"
  curl -fsSL "$LR_URL" -o "$tmpdir/luarocks.tar.gz"
  tar -xzf "$tmpdir/luarocks.tar.gz" -C "$tmpdir"
  (
    cd "$tmpdir/luarocks-3.13.0"
    ./configure --prefix="$HOME/.local" \
      --with-lua="$HOME/.local" \
      --lua-suffix=jit \
      --with-lua-include="$HOME/.local/include/luajit-2.1"
    make
    make install
  )
fi

if [ ! -f "$HOME/.local/lib/lua/5.1/lua-utf8.so" ]; then
  luarocks install luautf8
fi

# 4. Sapphire virtualenv (Python 3.14 for PEP 669 sysmon branch coverage) & CLI
(
  cd "$REPO_ROOT"
  pipenv --python "$HOME/.local/bin/python3.14" install --dev --deploy
  pipenv run pip install --no-deps -e .
  ln -sfn "$(pipenv --venv)/bin/sapphire" "$HOME/.local/bin/sapphire"
)

# 5. Jujutsu (jj) VCS (pinned static binary + colocated repo setup)
JJ_VERSION="0.48.0"
if [ ! -x "$HOME/.local/bin/jj" ] || \
   ! "$HOME/.local/bin/jj" --version 2>/dev/null | \
     grep -qF "jj ${JJ_VERSION}"; then
  tmpdir="${tmpdir:-$(mktemp -d)}"
  case "$(uname -m)" in
    x86_64|amd64)
      JJ_TARGET="x86_64-unknown-linux-musl"
      JJ_SHA256="8b9f6a597d9c06a6e12cc4462438ce0b19c8bf493344423f8d66a099601ffd2e"
      ;;
    aarch64|arm64)
      JJ_TARGET="aarch64-unknown-linux-musl"
      JJ_SHA256="70e76772b37f5ef6bab8f896958b9bff9c9ace880b7219f7ca22a31887603dd9"
      ;;
    *)
      echo "Unsupported architecture for jj: $(uname -m)" >&2
      exit 1
      ;;
  esac
  JJ_URL="https://github.com/jj-vcs/jj/releases/download/v${JJ_VERSION}/jj-v${JJ_VERSION}-${JJ_TARGET}.tar.gz"
  curl -fsSL "$JJ_URL" -o "$tmpdir/jj.tar.gz"
  echo "${JJ_SHA256}  $tmpdir/jj.tar.gz" | sha256sum -c -
  mkdir -p "$tmpdir/jj-extract"
  tar -xzf "$tmpdir/jj.tar.gz" -C "$tmpdir/jj-extract"
  install -m 0755 "$tmpdir/jj-extract/jj" "$HOME/.local/bin/jj"
fi

# 6. Rust coverage tooling (llvm-tools-preview + pinned cargo-llvm-cov)
if command -v rustup >/dev/null 2>&1; then
  rustup component add llvm-tools-preview >/dev/null 2>&1 || \
    rustup component add llvm-tools-preview
fi
CARGO_LLVM_COV_VERSION="0.9.4"
if [ ! -x "$HOME/.local/bin/cargo-llvm-cov" ] || \
   ! "$HOME/.local/bin/cargo-llvm-cov" --version 2>/dev/null | \
     grep -qF "cargo-llvm-cov ${CARGO_LLVM_COV_VERSION}"; then
  tmpdir="${tmpdir:-$(mktemp -d)}"
  case "$(uname -m)" in
    x86_64|amd64)
      COV_TARGET="x86_64-unknown-linux-gnu"
      COV_SHA256="d01fe75620737e7319bedcee93cd3a44d312ed0c0702cff6d4ea3e1a1f98b482"
      ;;
    aarch64|arm64)
      COV_TARGET="aarch64-unknown-linux-gnu"
      COV_SHA256="ec696360f94e7fca7ab941f4ac234edb5e6172c3132eff7fd6458b240f8d22b9"
      ;;
    *)
      echo "Unsupported architecture for cargo-llvm-cov: $(uname -m)" >&2
      exit 1
      ;;
  esac
  COV_URL="https://github.com/taiki-e/cargo-llvm-cov/releases/download/v${CARGO_LLVM_COV_VERSION}/cargo-llvm-cov-${COV_TARGET}.tar.gz"
  curl -fsSL "$COV_URL" -o "$tmpdir/cargo-llvm-cov.tar.gz"
  echo "${COV_SHA256}  $tmpdir/cargo-llvm-cov.tar.gz" | sha256sum -c -
  mkdir -p "$tmpdir/cargo-llvm-cov-extract"
  tar -xzf "$tmpdir/cargo-llvm-cov.tar.gz" -C "$tmpdir/cargo-llvm-cov-extract"
  install -m 0755 "$tmpdir/cargo-llvm-cov-extract/cargo-llvm-cov" \
    "$HOME/.local/bin/cargo-llvm-cov"
fi

# Seed jj author identity from Git config when unset so commits can be pushed.
# `jj config get` exits 0 with an empty string for built-in defaults, so check
# whether the returned value is empty rather than relying on exit status.
git_user_name="$(git -C "$REPO_ROOT" config user.name 2>/dev/null || true)"
git_user_email="$(git -C "$REPO_ROOT" config user.email 2>/dev/null || true)"
jj_user_name="$("$HOME/.local/bin/jj" config get user.name 2>/dev/null || true)"
jj_user_email="$("$HOME/.local/bin/jj" config get user.email 2>/dev/null || true)"
if [ -n "$git_user_name" ] && [ -z "$jj_user_name" ]; then
  "$HOME/.local/bin/jj" config set --user user.name "$git_user_name"
fi
if [ -n "$git_user_email" ] && [ -z "$jj_user_email" ]; then
  "$HOME/.local/bin/jj" config set --user user.email "$git_user_email"
fi

# Colocate jj with the existing Git checkout so jj commands work immediately.
if [ -d "$REPO_ROOT/.git" ] && [ ! -d "$REPO_ROOT/.jj" ]; then
  (
    cd "$REPO_ROOT"
    "$HOME/.local/bin/jj" git init --colocate
    "$HOME/.local/bin/jj" bookmark track main@origin 2>/dev/null || true
  )
fi
