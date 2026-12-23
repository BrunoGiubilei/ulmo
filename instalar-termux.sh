#!/usr/bin/env bash
# Prepara o Ulmo no Termux (Android): dependências, atalhos e wake-lock.
set -e
cd "$(dirname "$0")"

echo "Ulmo no Termux"
pkg install -y python termux-api

mkdir -p ~/.shortcuts
cat > ~/.shortcuts/Ulmo-servidor <<EOF
#!/usr/bin/env bash
cd "$PWD"
exec python ulmo.py
EOF
cat > ~/.shortcuts/Ulmo-monitor <<EOF
#!/usr/bin/env bash
cd "$PWD"
exec python ulmo.py monitor
EOF
chmod +x ~/.shortcuts/Ulmo-*

cat <<'FIM'

Pronto. Para usar:
  1. instale o app Termux:API (F-Droid) e o Termux:Widget
  2. no widget do Termux, toque em "Ulmo-servidor" para abrir a interface
  3. "Ulmo-monitor" vigia a chuva e manda notificações com som
  4. aceite a permissão de notificação e desative a otimização de bateria do Termux
  5. abra http://localhost:8765 no navegador e instale o Ulmo como app (PWA)
FIM
