import pathlib

root = pathlib.Path(r'D:\RAFFAELE\STRUMENTI SVILUPPO\Chronaura\ChronAura_VSCode_Handover_2026-12-02\ChronAura_Working')
ctrl_dir = root / 'studio' / 'controllers'
ctrl_dir.mkdir(parents=True, exist_ok=True)
(ctrl_dir / '__init__.py').write_text('', encoding='utf-8')
print('Created __init__.py')
