#!/usr/bin/env bash
# ChronAura 2.3 RC — rimozione supportata dell'installazione 2.3 su Linux/Volumio.
#
# Speculare a install-rc.sh: rimuove SOLO i percorsi ChronAura 2.3:
#   /opt/chronaura-2.3                      (binari, filtri, profili, Studio)
#   /etc/chronaura-2.3                      (configurazione; conservata con --preserve-data)
#   /etc/systemd/system/chronaura-2.3-*.service
#   /usr/local/sbin/chronaura-2.3-ctl       (broker root)
#   /etc/sudoers.d/zz-chronaura-2_3-studio (+ drop-in storici con punti/underscore)
#   /var/lib/chronaura-studio, /var/lib/chronaura-lab (solo senza --preserve-data)
#   /run/chronaura-2.3                      (runtime volatile)
# Non tocca MPD, Volumio ne altre installazioni (es. /opt/chronaura-rc2).
#
# Prima di qualsiasi modifica viene creato uno snapshot completo in
# /var/backups/chronaura-2.3-pre-uninstall-<timestamp>; in caso di errore la
# trap ripristina lo stato precedente. Lo snapshot NON viene cancellato:
# e l'unico rollback disponibile dopo una rimozione completata.
set -euo pipefail

PREFIX=/opt/chronaura-2.3
ETC=/etc/chronaura-2.3
UNIT_DIR=/etc/systemd/system
CTL_HELPER=/usr/local/sbin/chronaura-2.3-ctl
SUDOERS_FILE=/etc/sudoers.d/zz-chronaura-2_3-studio
STATE_DIRS=(/var/lib/chronaura-studio /var/lib/chronaura-lab)
RUNTIME_DIR=/run/chronaura-2.3
ENGINE_UNIT=chronaura-2.3-engine.service
STUDIO_UNIT=chronaura-2.3-studio.service

PRESERVE_DATA=0
ASSUME_YES=0
usage() {
  cat <<'USAGE'
ChronAura 2.3 RC — disinstallazione nativa Linux/Volumio
Uso: sudo bash scripts/uninstall-rc.sh [--preserve-data] [--yes]

  --preserve-data  Conserva /etc/chronaura-2.3 e /var/lib/chronaura-*.
  --yes            Non richiede la conferma interattiva.
Di default (senza --preserve-data) vengono rimossi anche configurazione e stato utente.
In ogni caso viene creato uno snapshot di rollback in /var/backups/chronaura-2.3-pre-uninstall-<timestamp>.
USAGE
}
while (($#)); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --preserve-data) PRESERVE_DATA=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    *) echo "Opzione sconosciuta: $1" >&2; usage >&2; exit 64 ;;
  esac
  shift
done

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  echo "Eseguire con sudo: sudo bash scripts/uninstall-rc.sh" >&2; exit 1
fi
command -v systemctl >/dev/null 2>&1 || { echo 'systemctl non disponibile: disinstallazione richiede systemd.' >&2; exit 4; }

declare -a PRESENT=()
[[ -e "$PREFIX" ]] && PRESENT+=("$PREFIX")
[[ -e "$ETC" ]] && PRESENT+=("$ETC")
[[ -e "$UNIT_DIR/$ENGINE_UNIT" ]] && PRESENT+=("$UNIT_DIR/$ENGINE_UNIT")
[[ -e "$UNIT_DIR/$STUDIO_UNIT" ]] && PRESENT+=("$UNIT_DIR/$STUDIO_UNIT")
[[ -e "$CTL_HELPER" ]] && PRESENT+=("$CTL_HELPER")
[[ -e "$SUDOERS_FILE" ]] && PRESENT+=("$SUDOERS_FILE")
for d in "${STATE_DIRS[@]}"; do [[ -e "$d" ]] && PRESENT+=("$d"); done
[[ -e "$RUNTIME_DIR" ]] && PRESENT+=("$RUNTIME_DIR")

if (( ${#PRESENT[@]} == 0 )); then
  echo "Nessuna installazione ChronAura 2.3 trovata: nulla da rimuovere."
  exit 0
fi

cat <<EOF
ChronAura 2.3 RC — disinstallazione
Percorsi ChronAura 2.3 presenti:
$(printf '  %s\n' "${PRESENT[@]}")
Modalita dati utente: $([[ $PRESERVE_DATA -eq 1 ]] && echo 'CONSERVATI (--preserve-data)' || echo 'RIMOSSI (configurazione e stato)')
Uno snapshot completo verra creato in /var/backups prima di qualsiasi modifica.
MPD, Volumio e altre installazioni NON vengono toccati.
EOF
if (( ASSUME_YES == 0 )); then
  read -r -p "Confermi la rimozione? [s/N] " answer
  case "$answer" in
    s|S|si|SI|Si|yes|YES) ;;
    *) echo "Disinstallazione annullata: nessun file modificato."; exit 3 ;;
  esac
fi

# --- Snapshot completo (rollback) -------------------------------------------
install -d -m 0755 /var/backups
SNAPSHOT="/var/backups/chronaura-2.3-pre-uninstall-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$SNAPSHOT"
echo "Snapshot di rollback: $SNAPSHOT"
snapshot_path() {
  local src="$1" name="$2"
  if [[ -e "$src" ]]; then
    mkdir -p "$(dirname "$SNAPSHOT/$name")"
    cp -a "$src" "$SNAPSHOT/$name"
    echo "  snapshot: $src -> $SNAPSHOT/$name"
  fi
}
snapshot_path "$PREFIX" "opt/chronaura-2.3"
snapshot_path "$ETC" "etc/chronaura-2.3"
snapshot_path "$UNIT_DIR/$ENGINE_UNIT" "etc/systemd/system/$ENGINE_UNIT"
snapshot_path "$UNIT_DIR/$STUDIO_UNIT" "etc/systemd/system/$STUDIO_UNIT"
snapshot_path "$CTL_HELPER" "usr/local/sbin/chronaura-2.3-ctl"
snapshot_path "$SUDOERS_FILE" "etc/sudoers.d/zz-chronaura-2_3-studio"
for d in "${STATE_DIRS[@]}"; do
  snapshot_path "$d" "var/lib/$(basename "$d")"
done
touch "$SNAPSHOT/PRESERVE_DATA=$PRESERVE_DATA"
echo "Snapshot completato."
rollback_uninstall() {
  rc=$?
  if (( rc != 0 )); then
    echo "Errore (rc=$rc): ripristino dallo snapshot $SNAPSHOT ..." >&2
    if [[ -d "$SNAPSHOT/opt/chronaura-2.3" ]]; then
      rm -rf "$PREFIX"; cp -a "$SNAPSHOT/opt/chronaura-2.3" "$PREFIX"
    fi
    if [[ -d "$SNAPSHOT/etc/chronaura-2.3" && ! -d "$ETC" ]]; then
      cp -a "$SNAPSHOT/etc/chronaura-2.3" "$ETC"
    fi
    [[ -f "$SNAPSHOT/etc/systemd/system/$ENGINE_UNIT" ]] && cp -a "$SNAPSHOT/etc/systemd/system/$ENGINE_UNIT" "$UNIT_DIR/$ENGINE_UNIT"
    [[ -f "$SNAPSHOT/etc/systemd/system/$STUDIO_UNIT" ]] && cp -a "$SNAPSHOT/etc/systemd/system/$STUDIO_UNIT" "$UNIT_DIR/$STUDIO_UNIT"
    [[ -f "$SNAPSHOT/usr/local/sbin/chronaura-2.3-ctl" ]] && cp -a "$SNAPSHOT/usr/local/sbin/chronaura-2.3-ctl" "$CTL_HELPER"
    if [[ -f "$SNAPSHOT/etc/sudoers.d/zz-chronaura-2_3-studio" ]]; then
      install -m 0440 "$SNAPSHOT/etc/sudoers.d/zz-chronaura-2_3-studio" "$SUDOERS_FILE"
    fi
    for d in "${STATE_DIRS[@]}"; do
      if [[ -d "$SNAPSHOT/var/lib/$(basename "$d")" && ! -d "$d" ]]; then
        cp -a "$SNAPSHOT/var/lib/$(basename "$d")" "$d"
      fi
    done
    systemctl daemon-reload 2>/dev/null || true
    if [[ -f "$UNIT_DIR/$STUDIO_UNIT" ]]; then
      systemctl enable --now "$STUDIO_UNIT" >/dev/null 2>&1 || true
    fi
    echo "Ripristino completato; lo snapshot resta in $SNAPSHOT." >&2
  fi
  exit "$rc"
}
trap rollback_uninstall EXIT

# --- Rimozione ---------------------------------------------------------------
for unit in "$ENGINE_UNIT" "$STUDIO_UNIT"; do
  if systemctl is-active --quiet "$unit" 2>/dev/null; then systemctl stop "$unit"; fi
  systemctl disable "$unit" >/dev/null 2>&1 || true
done

rm -f "$UNIT_DIR/$ENGINE_UNIT" "$UNIT_DIR/$STUDIO_UNIT"
rm -f "$CTL_HELPER"
rm -f "$SUDOERS_FILE" /etc/sudoers.d/chronaura-2.3-studio /etc/sudoers.d/chronaura-2_3-studio
rm -rf "$PREFIX"
if (( PRESERVE_DATA == 0 )); then
  rm -rf "$ETC"
  for d in "${STATE_DIRS[@]}"; do rm -rf "$d"; done
fi
rm -rf "$RUNTIME_DIR"
systemctl daemon-reload
systemctl reset-failed "$ENGINE_UNIT" "$STUDIO_UNIT" >/dev/null 2>&1 || true

trap - EXIT
cat <<EOF

ChronAura 2.3 RC disinstallata.
Rimossi: $PREFIX, unit systemd 2.3, broker $CTL_HELPER, sudoers dedicato, runtime $RUNTIME_DIR.
Dati utente: $([[ $PRESERVE_DATA -eq 1 ]] && echo "conservati (configurazione e stato)" || echo 'rimossi').
Snapshot di rollback (conservato): $SNAPSHOT
MPD/Volumio e altre installazioni non sono stati modificati.
Per reinstallare: sudo bash scripts/install-rc.sh
EOF
