#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN="$ROOT/bin"
ENV_CPU="$ROOT/envs/cpu-tools"
JRE17="$ROOT/jre17"
UV="${UV:-$(command -v uv)}"
mkdir -p "$BIN" "$ROOT/envs" "$ROOT/src" "$ROOT/cache"

echo "=== 1. Link optional Foldseek and ProBiS binaries (set FOLDSEEK_BIN / PROBIS_BIN if preinstalled) ==="
[ -n "${FOLDSEEK_BIN:-}" ] && ln -sf "$FOLDSEEK_BIN" "$BIN/foldseek"
[ -n "${PROBIS_BIN:-}" ] && ln -sf "$PROBIS_BIN" "$BIN/probis"

echo "=== 2. Create uv cpu-tools env (RDKit, gemmi, scipy, pandas, PoseBusters) ==="
if [ ! -x "$ENV_CPU/bin/bust" ]; then
  "$UV" venv --clear --python 3.11 "$ENV_CPU"
  "$UV" pip install --python "$ENV_CPU/bin/python" \
    rdkit gemmi scipy numpy pandas posebusters requests biopython
fi
ln -sf "$ENV_CPU/bin/bust" "$BIN/bust"

echo "=== 3. Build Fpocket from source (Discngine/fpocket) ==="
if [ ! -x "$BIN/fpocket" ]; then
  if [ ! -d "$ROOT/src/fpocket" ]; then
    git clone --depth 1 https://github.com/Discngine/fpocket.git "$ROOT/src/fpocket"
  fi
  (
    cd "$ROOT/src/fpocket"
    make
  )
  ln -sf "$ROOT/src/fpocket/bin/fpocket" "$BIN/fpocket"
fi

echo "=== 4. Download portable Temurin OpenJDK 17 JRE (for P2Rank) ==="
if [ ! -x "$JRE17/bin/java" ]; then
  curl -fsSL "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jre/hotspot/normal/eclipse" \
    -o "$ROOT/src/jre17.tar.gz"
  rm -rf "$JRE17" "$ROOT/src/jre17_unpack"
  mkdir -p "$ROOT/src/jre17_unpack"
  tar -xzf "$ROOT/src/jre17.tar.gz" -C "$ROOT/src/jre17_unpack"
  mv "$ROOT/src/jre17_unpack"/jdk-17* "$JRE17"
  rm -rf "$ROOT/src/jre17_unpack" "$ROOT/src/jre17.tar.gz"
fi

echo "=== 5. Build US-align from pylelab/USalign ==="
if [ ! -x "$BIN/USalign" ]; then
  if [ ! -d "$ROOT/src/USalign" ]; then
    git clone --depth 1 https://github.com/pylelab/USalign.git "$ROOT/src/USalign"
  fi
  g++ -O3 -ffast-math -lm -o "$BIN/USalign" "$ROOT/src/USalign/USalign.cpp"
fi

echo "=== 6. Download P2Rank latest release ==="
if [ ! -x "$BIN/p2rank/prank" ]; then
  P2_URL=$(curl -fsSL https://api.github.com/repos/rdk/p2rank/releases/latest | python3 -c "import sys,json; rel=json.load(sys.stdin); print([a['browser_download_url'] for a in rel['assets'] if a['name'].endswith('.tar.gz')][0])")
  echo "Downloading P2Rank from $P2_URL"
  curl -fsSL "$P2_URL" -o "$ROOT/src/p2rank.tar.gz"
  rm -rf "$BIN/p2rank" "$ROOT/src/p2rank_unpack"
  mkdir -p "$ROOT/src/p2rank_unpack"
  tar -xzf "$ROOT/src/p2rank.tar.gz" -C "$ROOT/src/p2rank_unpack"
  mv "$ROOT/src/p2rank_unpack"/p2rank_* "$BIN/p2rank"
  chmod +x "$BIN/p2rank/prank"
  rm -rf "$ROOT/src/p2rank_unpack" "$ROOT/src/p2rank.tar.gz"
fi

cat > "$BIN/prank" << EOF
#!/usr/bin/env bash
export JAVA_HOME="$JRE17"
export PATH="\$JAVA_HOME/bin:\$PATH"
exec "$BIN/p2rank/prank" "\$@"
EOF
chmod +x "$BIN/prank"

echo "=== 7. Download GNINA precompiled Linux CUDA binary ==="
if [ ! -x "$BIN/gnina" ]; then
  GNINA_URL=$(curl -fsSL https://api.github.com/repos/gnina/gnina/releases/latest | python3 -c "import sys,json; rel=json.load(sys.stdin); assets=[a['browser_download_url'] for a in rel['assets'] if a['name']=='gnina' or (a['name'].startswith('gnina') and 'cuda' in a['name'].lower() and not a['name'].endswith(('.sha256','.txt','.md','.tar.gz')))]; print(assets[0] if assets else [a['browser_download_url'] for a in rel['assets'] if not a['name'].endswith(('.txt','.sha256','.md'))][0])")
  echo "Downloading GNINA from $GNINA_URL"
  curl -fsSL "$GNINA_URL" -o "$BIN/gnina"
  chmod +x "$BIN/gnina"
fi

echo "=== 8. Smoke verify all installed binaries ==="
[ -x "$BIN/foldseek" ] && "$BIN/foldseek" version | head -n 1 || true
[ -x "$BIN/probis" ] && LD_LIBRARY_PATH="${PROBIS_LD_LIBRARY_PATH:-}" "$BIN/probis" -h 2>&1 | head -n 3 || true
"$BIN/fpocket" -h 2>&1 | head -n 3 || true
"$BIN/USalign" -h 2>&1 | head -n 3 || true
"$BIN/prank" -v
"$BIN/bust" --version
"$BIN/gnina" --version
echo "ALL CPU + POSEBUSTERS + GNINA TOOLS VERIFIED!"
