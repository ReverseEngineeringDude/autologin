#!/bin/bash

# Setup script for Auto-login Captive Portal

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &> /dev/null && pwd)
PYTHON_EXEC=$(which python3)

echo "[*] Installing dependencies..."
pip install -r "$SCRIPT_DIR/requirements.txt"

echo "[*] Configuring credentials..."
if [ -f "$SCRIPT_DIR/.env" ]; then
    read -p "[-] .env file already exists. Overwrite? (y/n): " overwrite
    if [[ $overwrite != "y" ]]; then
        echo "[*] Skipping credential configuration."
    else
        read -p "Enter WiFi Username: " wifi_user
        read -sp "Enter WiFi Password: " wifi_pass
        echo ""
        echo "WIFI_USERNAME=$wifi_user" > "$SCRIPT_DIR/.env"
        echo "WIFI_PASSWORD=$wifi_pass" >> "$SCRIPT_DIR/.env"
        echo "[+] Credentials saved to .env"
    fi
else
    read -p "Enter WiFi Username: " wifi_user
    read -sp "Enter WiFi Password: " wifi_pass
    echo ""
    echo "WIFI_USERNAME=$wifi_user" > "$SCRIPT_DIR/.env"
    echo "WIFI_PASSWORD=$wifi_pass" >> "$SCRIPT_DIR/.env"
    echo "[+] Credentials saved to .env"
fi

echo "[*] Setting up autostart (systemd user service)..."
mkdir -p "$HOME/.config/systemd/user"

cat <<EOF > "$HOME/.config/systemd/user/autologin-wifi.service"
[Unit]
Description=Auto-login for Captive Portal
After=network.target

[Service]
Type=simple
WorkingDirectory=$SCRIPT_DIR
ExecStart=$PYTHON_EXEC $SCRIPT_DIR/autologin.py
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable autologin-wifi.service
systemctl --user start autologin-wifi.service

echo "[+] Setup complete! The script will now run automatically on login."
echo "[*] You can check status with: systemctl --user status autologin-wifi.service"
