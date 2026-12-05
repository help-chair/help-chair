#!/usr/bin/env bash
set -euo pipefail

SCRIPT="${1:-./smoke-ready.sh}"
if [[ ! -f "$SCRIPT" ]]; then
  echo "No encuentro $SCRIPT. Coloca este archivo junto a smoke-ready.sh" >&2
  exit 1
fi

TEMP="$(mktemp -d)"
trap 'rm -rf "$TEMP"' EXIT

cat > "$TEMP/kubectl" <<'MOCK'
#!/usr/bin/env bash
if [[ " $* " == *" port-forward "* ]]; then
  # Simulación: mantiene el port-forward hasta que el script lo cierre.
  exec sleep 120
fi
echo "Comando kubectl inesperado: $*" >&2
exit 2
MOCK
cat > "$TEMP/curl" <<'MOCK'
#!/usr/bin/env bash
case "${SIMULATE_FAILURE:-}" in
  yes) exit 22 ;;
  *) exit 0 ;;
esac
MOCK
cat > "$TEMP/sleep" <<'MOCK'
#!/usr/bin/env bash
# Evita esperar 20 segundos en la prueba de fallo
exit 0
MOCK
chmod +x "$TEMP/kubectl" "$TEMP/curl" "$TEMP/sleep"

bash -n "$SCRIPT"
echo 'Caso 1: los seis servicios responden'
if PATH="$TEMP:$PATH" SIMULATE_FAILURE=no bash "$SCRIPT" > "$TEMP/ok.log" 2>&1; then
  cat "$TEMP/ok.log"
  COUNT="$(grep -c '^OK:' "$TEMP/ok.log" || true)"
  if [[ "$COUNT" != 6 ]]; then
    echo "FALLO: esperaba 6 OK, recibió $COUNT" >&2
    exit 1
  fi
else
  cat "$TEMP/ok.log"
  echo 'FALLO: el script rechazó respuestas válidas' >&2
  exit 1
fi

echo
echo 'Caso 2: los servicios no responden'
if PATH="$TEMP:$PATH" SIMULATE_FAILURE=yes bash "$SCRIPT" > "$TEMP/fail.log" 2>&1; then
  cat "$TEMP/fail.log"
  echo 'FALLO: el script no detectó el error' >&2
  exit 1
else
  grep -E '^(ERROR:|Smoke test fallido)' "$TEMP/fail.log" || true
  COUNT="$(grep -c '^ERROR:' "$TEMP/fail.log" || true)"
  if [[ "$COUNT" != 6 ]] || ! grep -q 'Smoke test fallido' "$TEMP/fail.log"; then
    cat "$TEMP/fail.log"
    echo 'FALLO: el error no se reportó correctamente' >&2
    exit 1
  fi
fi

echo
echo 'PRUEBAS LOCALES CORRECTAS (simuladas, sin Kubernetes)'
