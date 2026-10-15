#!/bin/bash
set -euo pipefail

echo "======================================================"
echo "RKSV PRÜFTOOL - SETUP"
echo "======================================================"
echo ""

G='\033[0;32m'
R='\033[0;31m'
NC='\033[0m'

echo "[1/7] Cleaning..."
docker compose down 2>/dev/null || true
echo -e "${G}✓${NC}"
echo ""

echo "[2/7] Creating directories..."
mkdir -p data tools
# The container runs as uid/gid 1003 and must be able to write ./data.
if [ "$(stat -c %u:%g data)" != "1003:1003" ]; then
    if [ "$(id -u)" -eq 0 ]; then chown -R 1003:1003 data; else sudo chown -R 1003:1003 data; fi
fi
echo -e "${G}✓${NC}"
echo ""

echo "[3/7] Verifying files..."
FILES=(
    "docker-compose.yml"
    "web/Dockerfile"
    "web/app.py"
    "web/templates/upload.html"
)

MISSING=0
for f in "${FILES[@]}"; do
    if [ ! -f "$f" ]; then
        echo -e "${R}✗ MISSING: $f${NC}"
        MISSING=$((MISSING + 1))
    fi
done

if [ $MISSING -gt 0 ]; then
    echo -e "${R}ERROR: $MISSING files missing${NC}"
    exit 1
fi
echo -e "${G}✓${NC}"
echo ""

echo "[4/7] Checking verification files..."
FILES=(
    "tools/regkassen-verification-depformat-1.1.1.jar"
    "tools/regkassen-verification-receipts-1.1.1.jar"
    "tools/lib/slf4j-api-1.7.6.jar"
    "tools/lib/json-smart-1.3.1.jar"
    "tools/lib/hamcrest-core-1.3.jar"
    "tools/lib/guava-15.0-cdi1.0.jar"
    "tools/lib/testng-6.8.21.jar"
    "tools/lib/javassist-3.19.0-GA.jar"
    "tools/lib/jackson-databind-2.7.2.jar"
    "tools/lib/commons-cli-1.3.jar"
    "tools/lib/pdfbox-1.8.10.jar"
    "tools/lib/bcpkix-jdk15on-1.52.jar"
    "tools/lib/regkassen-testdb-1.0.42.jar"
    "tools/lib/commons-logging-1.1.1.jar"
    "tools/lib/commons-math3-3.4.1.jar"
    "tools/lib/junit-4.12.jar"
    "tools/lib/regkassen-verification-core-1.0.42.jar"
    "tools/lib/jose4j-0.4.4.jar"
    "tools/lib/commons-codec-1.10.jar"
    "tools/lib/bsh-2.0b4.jar"
    "tools/lib/stax2-api-3.1.4.jar"
    "tools/lib/annotations-2.0.1.jar"
    "tools/lib/fontbox-1.8.10.jar"
    "tools/lib/reflections-0.9.10.jar"
    "tools/lib/core-2.0.jar"
    "tools/lib/jackson-module-jaxb-annotations-2.7.2.jar"
    "tools/lib/jackson-datatype-joda-2.7.2.jar"
    "tools/lib/registrierkassen-core-0.12.jar"
    "tools/lib/hamcrest-all-1.3.jar"
    "tools/lib/bcprov-jdk15on-1.52.jar"
    "tools/lib/jackson-core-2.7.2.jar"
    "tools/lib/regkassen-verification-common-1.0.42.jar"
    "tools/lib/commons-io-2.4.jar"
    "tools/lib/jempbox-1.8.10.jar"
    "tools/lib/joda-time-2.4.jar"
    "tools/lib/regkassen-common-0.14.jar"
    "tools/lib/nimbus-jose-jwt-4.2.jar"
    "tools/lib/jackson-dataformat-xml-2.7.2.jar"
    "tools/lib/jackson-annotations-2.7.0.jar"
    "tools/lib/jcip-annotations-1.0.jar"
    "tools/lib/jcommander-1.27.jar"
)

MISSING=0
for f in "${FILES[@]}"; do
    if [ ! -f "$f" ]; then
        echo -e "${R}✗ MISSING: $f${NC}"
        MISSING=$((MISSING + 1))
    fi
done

if [ $MISSING -gt 0 ]; then
    echo -e "${R}ERROR: $MISSING files missing${NC}"

    
echo "Downloading Tools"
TOOLS_ZIP="regkassen-verification-1.1.1.zip"
TOOLS_SHA256="2c1d65b7b0024262e36ebbfba296c47773c68c7000a6f33c36f80b1215e414b6"
if ! command -v unzip >/dev/null; then
    echo -e "${R}ERROR: 'unzip' is not installed${NC}"
    exit 1
fi
wget --timeout=120 -q -O "$TOOLS_ZIP" \
	"https://github.com/BMF-RKSV-Technik/at-registrierkassen-mustercode/releases/download/V1.1.1/$TOOLS_ZIP"
if ! echo "$TOOLS_SHA256  $TOOLS_ZIP" | sha256sum -c --quiet -; then
    echo -e "${R}ERROR: checksum mismatch for $TOOLS_ZIP${NC}"
    rm -f "$TOOLS_ZIP"
    exit 1
fi
unzip -q -o "$TOOLS_ZIP"
cp -r regkassen-verification-1.1.1/. tools/
rm -rf regkassen-verification-1.1.1 "$TOOLS_ZIP"
echo "Please run this script again"
echo "If it fails again you need to manually download regkassen-verification-1.1.1.zip"
echo "And unzip its content into the tools directory"
exit 1
fi
echo -e "${G}✓${NC}"
echo ""

echo "[5/7] Building..."
docker compose up -d --build 2>&1 | grep -v "WARNING"
echo -e "${G}✓${NC}"
echo ""

echo "[6/7] Waiting 10 seconds..."
sleep 10

echo "[7/7] Testing..."
docker compose ps
echo ""

if curl -s http://localhost:2780/health | grep -q "status"; then
    echo -e "${G}✓ Health OK${NC}"
else
    echo -e "${R}✗ Health failed${NC}"
    docker compose logs rksv-web | tail -20
fi
echo ""

echo "======================================================"
echo -e "${G}✓ SETUP COMPLETE${NC}"
echo "======================================================"
echo ""
echo "Access: http://localhost:2780"
echo ""
