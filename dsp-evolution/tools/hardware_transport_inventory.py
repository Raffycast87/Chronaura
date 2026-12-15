#!/usr/bin/env python3
"""Read-only Linux inventory for ChronAura digital audio/control interfaces.

Never scans I2C addresses and never writes codec registers. I2S/AES3 are only
reported as present when the OS exposes supporting driver/ALSA evidence.
"""
import json, os, pathlib, re, shutil, subprocess, sys


def read_text(path):
    try:
        return pathlib.Path(path).read_text(errors="replace").strip()
    except Exception:
        return ""


def run(args):
    exe = shutil.which(args[0])
    if not exe:
        return ""
    try:
        p = subprocess.run([exe, *args[1:]], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, timeout=4)
        return p.stdout.strip()
    except Exception as exc:
        return f"<probe-error: {exc}>"


def main():
    cards = read_text('/proc/asound/cards')
    pcm = read_text('/proc/asound/pcm')
    aplay = run(['aplay', '-l'])
    arecord = run(['arecord', '-l'])
    controls = run(['amixer', '-c', '0', 'controls'])
    all_controls = run(['bash', '-lc', 'for c in $(seq 0 15); do amixer -c "$c" controls 2>/dev/null; done'])
    control_text = '\n'.join(x for x in (controls, all_controls) if x)

    i2c_nodes = sorted(str(p) for p in pathlib.Path('/dev').glob('i2c-*'))
    i2c_adapters = []
    for p in sorted(pathlib.Path('/sys/bus/i2c/devices').glob('i2c-*')):
        i2c_adapters.append({'name': p.name, 'path': str(p)})
    i2c_devices = []
    for p in sorted(pathlib.Path('/sys/bus/i2c/devices').glob('*-*')):
        if re.match(r'^\d+-[0-9a-fA-F]{4}$', p.name):
            i2c_devices.append({'name': p.name, 'driver': os.path.basename(os.path.realpath(p/'driver')) if (p/'driver').exists() else None})

    sound_platform = []
    for p in pathlib.Path('/sys/bus/platform/devices').glob('*'):
        n = p.name.lower()
        drv = os.path.basename(os.path.realpath(p/'driver')) if (p/'driver').exists() else ''
        if 'i2s' in n or 'i2s' in drv or 'snd_soc' in drv:
            sound_platform.append({'device': p.name, 'driver': drv or None})

    aes3_evidence = sorted(set(re.findall(r'[^\n]*(?:IEC958|IEC 958|AES.?EBU|AES3|S/PDIF|SPDIF)[^\n]*',
                                          '\n'.join((cards, pcm, aplay, arecord, control_text)), re.I)))
    i2s_evidence = sorted(set(re.findall(r'[^\n]*(?:I2S|I²S|snd_soc|ASoC)[^\n]*',
                                          '\n'.join((cards, pcm, aplay, arecord)), re.I)))

    report = {
        'schema': 'chronaura.hardware-transport-inventory.v1',
        'read_only': True,
        'host': {'kernel': read_text('/proc/sys/kernel/osrelease'), 'machine': run(['uname', '-m'])},
        'alsa': {'cards': cards, 'pcm_devices': pcm, 'playback': aplay, 'capture': arecord,
                 'iec958_aes3_evidence': aes3_evidence},
        'interfaces': {
            'usb_audio': {'evidence': [x for x in (cards, pcm) if 'USB' in x.upper()]},
            'i2s': {'status': 'driver_evidence' if (i2s_evidence or sound_platform) else 'not_exposed_or_unknown',
                    'alsa_evidence': i2s_evidence, 'platform_devices': sound_platform,
                    'note': 'I2S is normally exposed through a SoC/codec ALSA driver; a user-space probe cannot prove pin-level wiring.'},
            'aes3_aes_ebu': {'status': 'alsa_control_or_name_evidence' if aes3_evidence else 'not_exposed_or_unknown',
                             'evidence': aes3_evidence,
                             'note': 'AES3 needs a compatible digital endpoint and correct channel-status/clock configuration; a generic PCM endpoint alone is not proof.'},
            'i2c_control': {'device_nodes': i2c_nodes, 'adapters': i2c_adapters, 'bound_devices': i2c_devices,
                            'status': 'adapter_present' if (i2c_nodes or i2c_adapters) else 'not_exposed',
                            'note': 'No address scan and no register writes are performed. Control requires a verified codec/board profile or kernel driver.'}
        },
        'limitations': [
            'Presence of /dev/i2c-N does not identify a DAC or authorize register access.',
            'I2S cannot be enabled by software if the board lacks wired pins/controller/driver.',
            'AES3 is not a separate PCM sample format; it is a digital transport with channel-status and clock requirements.',
            'ALSA discovery is evidence of OS exposure, not electrical validation.'
        ]
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0

if __name__ == '__main__':
    sys.exit(main())
