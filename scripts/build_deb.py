#!/usr/bin/env python3
"""Build a root-owned .deb without installing anything or requiring sudo."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parent.parent


def build(output):
    version=tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version']
    output=output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    build_dir=ROOT/'build'
    build_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='cryptow-deb-',dir=build_dir) as temp:
        stage=Path(temp)/'package'
        app=stage/'usr/share/cryptow'
        app.mkdir(parents=True)
        shutil.copytree(ROOT/'rotator',app/'rotator',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        shutil.copy2(ROOT/'packaging/linux/desktop-entry.py',app/'desktop-entry.py')
        files={
            'packaging/linux/cryptoW':'usr/bin/cryptoW',
            'packaging/linux/io.github.williamkbukowski94.cryptoW.reset-paper.policy':'usr/share/polkit-1/actions/io.github.williamkbukowski94.cryptoW.reset-paper.policy',
            'packaging/linux/io.github.williamkbukowski94.cryptoW.desktop':'usr/share/applications/io.github.williamkbukowski94.cryptoW.desktop',
            'packaging/linux/cryptow.svg':'usr/share/icons/hicolor/scalable/apps/cryptow.svg',
            'packaging/linux/io.github.williamkbukowski94.cryptoW.metainfo.xml':'usr/share/metainfo/io.github.williamkbukowski94.cryptoW.metainfo.xml',
            'README.md':'usr/share/doc/cryptow/README.md',
            'docs/INSTALL.md':'usr/share/doc/cryptow/INSTALL.md',
        }
        for source,target in files.items():
            destination=stage/target
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(ROOT/source,destination)
        (stage/'usr/share/doc/cryptow/copyright').write_text(
            'Copyright 2026 cryptoW contributors.\nAll rights reserved.\n'
            'No open-source license has been selected for the application code.\n'
            'AppStream metadata is dedicated to the public domain under CC0-1.0.\n')
        control=stage/'DEBIAN'
        control.mkdir()
        size=sum(p.stat().st_size for p in (stage/'usr').rglob('*') if p.is_file())//1024+1
        (control/'control').write_text(f'''Package: cryptow
Version: {version}
Section: utils
Priority: optional
Architecture: all
Maintainer: williamkbukowski94 <283448923+williamkbukowski94@users.noreply.github.com>
Depends: python3 (>= 3.11), python3-tk, ca-certificates, fonts-dejavu-core, tzdata, polkitd
Installed-Size: {size}
Homepage: https://github.com/williamkbukowski94/cryptoW
Description: Kraken crypto portfolio rotation paper trader
 Native desktop dashboard with 24-hour price charts, a simulated portfolio,
 and a trade journal. This version cannot place real-money orders.
''')
        for path in stage.rglob('*'):
            path.chmod(0o755 if path.is_dir() else 0o644)
        (stage/'usr/bin/cryptoW').chmod(0o755)
        target=output/f'cryptow_{version}_all.deb'
        subprocess.run(['dpkg-deb','--root-owner-group','--build',str(stage),str(target)],check=True)
        return target

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'dist')
    print(build(parser.parse_args().output))
