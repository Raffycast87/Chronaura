#!/usr/bin/env bash
set -euo pipefail
cat >&2 <<'NOTICE'
ChronAura 2.3.0 RC3 — installazione su Linux/Volumio reale.
Il motore ALSA viene compilato sulla macchina target e non usa artefatti Sandbox.
L'Engine resta fermo dopo l'installazione: l'avvio è esplicito.
NOTICE
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECT="$(cd "$ROOT/.." && pwd)"
PREFIX=/opt/chronaura-2.3
ETC=/etc/chronaura-2.3
UNIT_DIR=/etc/systemd/system
CTL_HELPER=/usr/local/sbin/chronaura-2.3-ctl
# NB: sudo ignora i file in sudoers.d il cui nome contiene '.': il nome deve
# restare senza punti (2_3, non 2.3), altrimenti la regola broker non si applica.
# NB2: prefisso zz-: sudo applica l'ultima regola corrispondente; su Volumio il
# drop-in volumio-user ("volumio ALL=(ALL) ALL") precede e farebbe vincere la
# regola generica con password. zz- garantisce che la regola broker vinca.
SUDOERS_FILE=/etc/sudoers.d/zz-chronaura-2_3-studio

usage() {
  cat <<'USAGE'
ChronAura 2.3 RC3 — installazione nativa Linux/ALSA
Uso: sudo bash scripts/install-rc.sh

L'Engine viene sempre installato fermo e disabilitato. Avviarlo soltanto da Studio
dopo la verifica CPU integrata nella GUI; la misura è uno screening, non una qualifica ALSA/XRUN.
USAGE
}
while (($#)); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    *) echo "Opzione sconosciuta: $1" >&2; usage >&2; exit 64 ;;
  esac
  shift
done

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  echo "Eseguire con sudo: sudo bash scripts/install-rc.sh" >&2; exit 1
fi
if [[ ! -r /usr/include/alsa/asoundlib.h ]]; then
  echo "Manca /usr/include/alsa/asoundlib.h. Installare libasound2-dev e riprovare." >&2
  echo "Preflight: bash '$ROOT/scripts/preflight-rc.sh'" >&2
  echo "Nessun file di installazioni preesistenti è stato modificato." >&2
  exit 2
fi
STUDIO_USER="${SUDO_USER:-volumio}"
if ! id "$STUDIO_USER" >/dev/null 2>&1; then
  echo "Utente Studio '$STUDIO_USER' inesistente. Impostare SUDO_USER a un utente Linux esistente." >&2; exit 3
fi
STUDIO_GROUP="$(id -gn "$STUDIO_USER")"
command -v systemctl >/dev/null 2>&1 || { echo 'systemctl non disponibile: installazione richiede systemd.' >&2; exit 4; }

# Build the real ALSA engine on the target host before touching an existing installation.
for tool in g++ make pkg-config; do command -v "$tool" >/dev/null 2>&1 || { echo "Dipendenza mancante: $tool" >&2; exit 5; }; done
[[ -r /usr/include/openssl/evp.h ]] || { echo 'Mancano gli header OpenSSL (libssl-dev).' >&2; exit 5; }
make -C "$ROOT/src" clean chronaura chronaura-cpu-bench chronaura_mc_engine
[[ -x "$ROOT/src/chronaura" ]] || { echo 'Build non ha prodotto src/chronaura.' >&2; exit 6; }
[[ -x "$ROOT/src/chronaura-cpu-bench" ]] || { echo 'Build non ha prodotto il benchmark CPU integrato.' >&2; exit 6; }
# MC-ENG-01: fail-closed — the MC unit installed below must never point at a
# missing binary. The MC engine stays installed but disabled by default.
[[ -x "$ROOT/src/chronaura_mc_engine" ]] || { echo 'Build non ha prodotto src/chronaura_mc_engine (MC-ENG-01).' >&2; exit 6; }
"$ROOT/src/chronaura_mc_engine" --list >/tmp/chronaura-mc-install-device-list.txt 2>&1 || { cat /tmp/chronaura-mc-install-device-list.txt >&2; echo 'Il binario MC non supera il controllo --list.' >&2; exit 6; }
"$ROOT/src/chronaura" --config "$ROOT/config/chronaura.conf" --list >/tmp/chronaura-install-device-list.txt 2>&1 || { cat /tmp/chronaura-install-device-list.txt >&2; echo 'Il binario ALSA non supera il controllo --list con la configurazione RC3.' >&2; exit 6; }

# Never replace files under a running ChronAura 2.3 process. Existing external service units are not modified.
for unit in chronaura-2.3-engine.service chronaura-2.3-studio.service; do
  if systemctl is-active --quiet "$unit"; then systemctl stop "$unit"; fi
done

BACKUP=""
if [[ -e "$PREFIX" ]]; then
  install -d -m 0755 /var/backups
  BACKUP="/var/backups/chronaura-2.3-pre-rc3-$(date +%Y%m%d-%H%M%S)"
  mv "$PREFIX" "$BACKUP"
  echo "Installazione 2.3 precedente conservata in: $BACKUP"
fi
rollback_install() {
  rc=$?
  if (( rc != 0 )); then
    rm -rf "$PREFIX"
    if [[ -n "$BACKUP" && -d "$BACKUP" ]]; then
      mv "$BACKUP" "$PREFIX"
      echo "Installazione precedente ripristinata da $BACKUP" >&2
    fi
  fi
  exit "$rc"
}
trap rollback_install EXIT

install -d -m 0755 "$PREFIX/bin" "$PREFIX/dsp-evolution/filters" \
  "$PREFIX/dsp-evolution/profiles" "$PREFIX/dsp-evolution/tools" \
  "$PREFIX/studio" "$ETC"
install -d -o "$STUDIO_USER" -g "$STUDIO_GROUP" -m 0750 /var/lib/chronaura-studio/data
# Real-target installation starts with Sandbox OFF. Preserve any previous virtual state as a backup.
SIM_STATE=/var/lib/chronaura-studio/data/studio-simulation.json
if [[ -f "$SIM_STATE" ]]; then
  cp -a "$SIM_STATE" "$SIM_STATE.pre-native-$(date +%Y%m%d-%H%M%S).bak"
  rm -f "$SIM_STATE"
fi
install -m 0755 "$ROOT/src/chronaura" "$PREFIX/bin/chronaura"
install -m 0755 "$ROOT/src/chronaura-cpu-bench" "$PREFIX/bin/chronaura-cpu-bench"
# MC-ENG-01: separate multichannel binary (optional build artifact; the
# stereo install remains fully functional when it is absent).
if [[ -f "$ROOT/src/chronaura_mc_engine" ]]; then
  install -m 0755 "$ROOT/src/chronaura_mc_engine" "$PREFIX/bin/chronaura_mc_engine"
fi
cp -a "$ROOT/filters/." "$PREFIX/dsp-evolution/filters/"
cp -a "$ROOT/profiles/." "$PREFIX/dsp-evolution/profiles/"
install -m 0644 "$ROOT/tools/design_filter.py" "$PREFIX/dsp-evolution/tools/design_filter.py"
install -m 0755 "$ROOT/tools/hardware_transport_inventory.py" "$PREFIX/dsp-evolution/tools/hardware_transport_inventory.py"
cp -a "$PROJECT/studio/." "$PREFIX/studio/"

if [[ ! -e "$ETC/chronaura.conf" ]]; then
  install -m 0640 "$ROOT/config/chronaura.conf" "$ETC/chronaura.conf"
fi
# Studio is unprivileged: allow its service group to read config but not modify it.
chown root:"$STUDIO_GROUP" "$ETC/chronaura.conf"
chmod 0640 "$ETC/chronaura.conf"

# Preserve existing user choices. Repair only malformed/missing ALSA selectors
# and stale CAF paths that would otherwise silently resolve to defaults.
cp -a "$ETC/chronaura.conf" "$ETC/chronaura.conf.pre-installer-$(date +%Y%m%d-%H%M%S).bak"
python3 - "$ETC/chronaura.conf" "$PREFIX/dsp-evolution/filters" <<'PYCONF'
import pathlib, re, sys
cfg = pathlib.Path(sys.argv[1])
filters = pathlib.Path(sys.argv[2])
lines = cfg.read_text(encoding="utf-8").splitlines()
values = {}
for line in lines:
    body = line.split("#", 1)[0]
    if "=" in body:
        k, v = body.split("=", 1)
        values[k.strip().lower().replace("-", "_")] = v.strip()
fix = {}
if not values.get("capture_match"): fix["capture_match"] = "HD"
if not values.get("playback_match"): fix["playback_match"] = "E30"
if not re.fullmatch(r"\d+", values.get("capture_dev", "")): fix["capture_dev"] = "1"
if not re.fullmatch(r"\d+", values.get("playback_dev", "")): fix["playback_dev"] = "0"
if not values.get("capture_rate"): fix["capture_rate"] = "44100"
filter_value = values.get("filter", "")
if not filter_value or not pathlib.Path(filter_value).is_file():
    candidate = filters / "x8_lin_1024.caf"
    if candidate.is_file(): fix["filter"] = str(candidate)
if not values.get("trusted_filter_root"): fix["trusted_filter_root"] = str(filters)
if not values.get("status_file"): fix["status_file"] = "/run/chronaura-2.3/status.json"
for key, value in fix.items():
    found = False
    for i, line in enumerate(lines):
        body = line.split("#", 1)[0]
        if "=" in body and body.split("=", 1)[0].strip().lower().replace("-", "_") == key:
            comment = ("  #" + line.split("#", 1)[1]) if "#" in line else ""
            lines[i] = f"{key} = {value}{comment}"
            found = True
            break
    if not found: lines.append(f"{key} = {value}")
cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Configurazione RC3 normalizzata (solo campi mancanti/non validi):", ", ".join(sorted(fix)) or "nessuna modifica")
PYCONF
chown root:"$STUDIO_GROUP" "$ETC/chronaura.conf"
chmod 0640 "$ETC/chronaura.conf"

sed -e "s|@STUDIO_GROUP@|$STUDIO_GROUP|g" \
  "$ROOT/systemd/chronaura-2.3-engine.service.in" > "$UNIT_DIR/chronaura-2.3-engine.service"
if getent group audio >/dev/null 2>&1; then
  # ALSA character devices are normally root:audio; the Engine needs this group.
  sed -i '/^Group=/a SupplementaryGroups=audio' "$UNIT_DIR/chronaura-2.3-engine.service"
fi
chmod 0644 "$UNIT_DIR/chronaura-2.3-engine.service"
# MC-ENG-01 unit: installed but NOT enabled by default (mutual exclusion
# with the qualified stereo engine via Conflicts= in both units).
sed -e "s|@STUDIO_GROUP@|$STUDIO_GROUP|g" \
  "$ROOT/systemd/chronaura-2.3-mc-engine.service.in" > "$UNIT_DIR/chronaura-2.3-mc-engine.service"
chmod 0644 "$UNIT_DIR/chronaura-2.3-mc-engine.service"
if [[ ! -e "$ETC/chronaura-mc.conf" ]]; then
  cat > "$ETC/chronaura-mc.conf" <<'EOF'
# ChronAura multichannel engine (MC-ENG-01). Written atomically by the
# apply broker from the staged 'mc' block; channels=2 is refused here.
mc_capture_device = default
mc_playback_device = default
mc_sample_rate = 48000
mc_period_frames = 1024
mc_buffer_frames = 8192
EOF
  chown root:"$STUDIO_GROUP" "$ETC/chronaura-mc.conf"
  chmod 0640 "$ETC/chronaura-mc.conf"
fi
sed -e "s|@STUDIO_USER@|$STUDIO_USER|g" -e "s|@STUDIO_GROUP@|$STUDIO_GROUP|g" \
  "$ROOT/systemd/chronaura-2.3-studio.service.in" > "$UNIT_DIR/chronaura-2.3-studio.service"
chmod 0644 "$UNIT_DIR/chronaura-2.3-studio.service"

# Studio can request only fixed engine actions through a root-owned allowlisted broker.
install -m 0755 "$ROOT/scripts/chronaura-2.3-ctl" "$CTL_HELPER"
# Rimuove gli eventuali drop-in storici: con punti nel nome sudo li ignora;
# senza prefisso zz- perderebbero contro volumio-user. Un solo file attivo.
rm -f /etc/sudoers.d/chronaura-2.3-studio /etc/sudoers.d/chronaura-2_3-studio
printf '%s ALL=(root) NOPASSWD: %s start, %s stop, %s restart, %s status, %s apply-staged, %s apply-cpu-staged, %s rollback-cpu, %s mc-start, %s mc-stop, %s mc-restart, %s mc-status\n' \
  "$STUDIO_USER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" "$CTL_HELPER" > "$SUDOERS_FILE"
chmod 0440 "$SUDOERS_FILE"
if command -v visudo >/dev/null 2>&1; then visudo -cf "$SUDOERS_FILE" >/dev/null; fi

systemctl daemon-reload
# Verify the exact unprivileged-Studio -> sudoers -> root-broker path before
# enabling the UI. This is a control-plane permission check, not an audio test.
if command -v runuser >/dev/null 2>&1 && command -v sudo >/dev/null 2>&1; then
  runuser -u "$STUDIO_USER" -- sudo -n "$CTL_HELPER" status >/tmp/chronaura-control-broker-check.txt || {
    cat /tmp/chronaura-control-broker-check.txt >&2 || true
    echo 'Il broker Engine non è raggiungibile dall’utente Studio tramite sudoers.' >&2
    exit 7
  }
fi
if command -v systemd-analyze >/dev/null 2>&1; then
  systemd-analyze verify "$UNIT_DIR/chronaura-2.3-engine.service" \
    "$UNIT_DIR/chronaura-2.3-studio.service" >/dev/null
fi
systemctl enable --now chronaura-2.3-studio.service
systemctl disable chronaura-2.3-engine.service >/dev/null 2>&1 || true

trap - EXIT
cat <<EOF

ChronAura 2.3 RC3 installata su Linux/ALSA in $PREFIX.
Studio: http://127.0.0.1:8073 (loopback; da remoto usare tunnel SSH).
Control broker: $CTL_HELPER (solo azioni allowlist; sudoers dedicato).
Engine: installato, fermo e disabilitato (avvio esplicito dalla GUI; profili CPU non qualificati mostrano un avviso).
Avvio manuale: sudo systemctl start chronaura-2.3-engine.service
Log engine:    sudo journalctl -u chronaura-2.3-engine.service -f
Lista ALSA:    sudo $PREFIX/bin/chronaura --list
Configurazione: $ETC/chronaura.conf
Installazioni preesistenti: non modificate.
EOF
echo 'Virtual DAC Lab: presente nello Studio; nessun device sim: viene passato al motore ALSA.'
