#!/bin/bash
# ============================================================
#  스마트 환경 모니터링 — 라즈베리파이 자동 설정 스크립트
#  실행: chmod +x setup_pi.sh && sudo ./setup_pi.sh
# ============================================================
set -e

PI_USER="${SUDO_USER:-pi}"
APP_DIR="/home/$PI_USER/envmonitor"
SERVICE_NAME="envmonitor"

echo "================================================"
echo "  EnvMonitor — 라즈베리파이 환경 설정 시작"
echo "================================================"

# ── 1. 시스템 업데이트 ──────────────────────────────────────
echo "[1/6] 시스템 패키지 업데이트..."
apt-get update -qq && apt-get upgrade -y -qq

# ── 2. 필수 시스템 패키지 ───────────────────────────────────
echo "[2/6] 필수 패키지 설치..."
apt-get install -y -qq \
    python3-pip python3-venv git curl \
    libgpiod2 python3-libgpiod

# ── 3. raspi-config 자동 설정 (I2C, Camera, SSH) ──────────
echo "[3/6] 인터페이스 설정..."
raspi-config nonint do_ssh 0           # SSH 활성화
raspi-config nonint do_i2c 0           # I2C 활성화 (ADC 확장 시 사용)
raspi-config nonint do_camera 0 2>/dev/null || true  # Camera (없어도 무시)

# ── 4. Python 가상환경 & 패키지 ────────────────────────────
echo "[4/6] Python 가상환경 구성..."
sudo -u "$PI_USER" python3 -m venv "$APP_DIR/venv"

sudo -u "$PI_USER" "$APP_DIR/venv/bin/pip" install --upgrade pip -q
sudo -u "$PI_USER" "$APP_DIR/venv/bin/pip" install \
    "fastapi>=0.111.0" \
    "uvicorn[standard]>=0.29.0" \
    "sqlalchemy>=2.0.0" \
    "pydantic-settings>=2.0.0" \
    "apscheduler>=3.10.0" \
    "numpy>=1.24.0" \
    "RPi.GPIO>=0.7.1" \
    "adafruit-circuitpython-dht>=3.7.0" \
    "tflite-runtime>=2.14.0" \
    -q

echo "  ✓ Python 패키지 설치 완료"

# ── 5. 네트워크 고정 IP 설정 ───────────────────────────────
echo "[5/6] 네트워크 설정..."
DHCPCD_CONF="/etc/dhcpcd.conf"

# 이미 설정된 경우 스킵
if ! grep -q "envmonitor-static" "$DHCPCD_CONF" 2>/dev/null; then
    cat >> "$DHCPCD_CONF" << 'EOF'

# envmonitor-static
interface wlan0
static ip_address=192.168.1.100/24
static routers=192.168.1.1
static domain_name_servers=8.8.8.8 8.8.4.4
EOF
    echo "  ✓ 고정 IP 설정 완료 (192.168.1.100)"
    echo "  ⚠  공유기 환경에 맞게 /etc/dhcpcd.conf 수정 필요"
else
    echo "  ✓ 고정 IP 이미 설정됨 (스킵)"
fi

# ── 6. systemd 서비스 등록 ─────────────────────────────────
echo "[6/6] systemd 서비스 등록..."

cat > "/etc/systemd/system/$SERVICE_NAME.service" << EOF
[Unit]
Description=EnvMonitor FastAPI Server
After=network.target
Wants=network-online.target

[Service]
Type=simple
User=$PI_USER
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "$SERVICE_NAME"

echo ""
echo "================================================"
echo "  설정 완료!"
echo "================================================"
echo ""
echo "다음 단계:"
echo "  1. model.tflite & model_config.json 복사:"
echo "     scp model.tflite pi@192.168.1.100:$APP_DIR/ml/"
echo "     scp model_config.json pi@192.168.1.100:$APP_DIR/ml/"
echo ""
echo "  2. 서버 시작:"
echo "     sudo systemctl start envmonitor"
echo ""
echo "  3. 상태 확인:"
echo "     sudo systemctl status envmonitor"
echo "     journalctl -u envmonitor -f"
echo ""
echo "  4. API 문서:"
echo "     http://192.168.1.100:8000/docs"
echo ""
