#!/usr/bin/env python3
"""
Genera el repositorio de Kodi a partir de addons_src/.

Uso (desde la carpeta del repo):  python3 build_repo.py

Para cada addon de addons_src/ crea repo/<id>/<id>-<versión>.zip con su .md5,
copia el icono, regenera addons.xml + addons.xml.md5 con la última versión de
cada addon, y actualiza repository.acestream-channels.zip en la raíz.
Para publicar una versión nueva: sube el número en addon.xml, ejecuta esto y sube todo a GitHub.
"""
import hashlib, os, re, shutil, zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, 'addons_src')
OUT = os.path.join(ROOT, 'repo')
SKIP = ('__pycache__', '.pyc', '.DS_Store', '.git')
REPO_ID = 'repository.acestream-channels'


def md5_of(path):
    with open(path, 'rb') as f:
        return hashlib.md5(f.read()).hexdigest()


def build_zip(addon_dir, dest):
    addon_id = os.path.basename(addon_dir)
    with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in os.walk(addon_dir):
            dirs[:] = sorted(d for d in dirs if not any(s in d for s in SKIP))
            for name in sorted(files):
                if any(name.endswith(s) or s == name for s in SKIP):
                    continue
                full = os.path.join(base, name)
                z.write(full, os.path.join(addon_id, os.path.relpath(full, addon_dir)))


def main():
    entries = []
    for addon_id in sorted(os.listdir(SRC)):
        addon_dir = os.path.join(SRC, addon_id)
        xml_path = os.path.join(addon_dir, 'addon.xml')
        if not os.path.isfile(xml_path):
            continue
        xml = open(xml_path, encoding='utf-8').read()
        version = re.search(r'<addon[^>]*\bversion="([^"]+)"', xml).group(1)
        out_dir = os.path.join(OUT, addon_id)
        os.makedirs(out_dir, exist_ok=True)
        zip_path = os.path.join(out_dir, '%s-%s.zip' % (addon_id, version))
        build_zip(addon_dir, zip_path)
        with open(zip_path + '.md5', 'w') as f:
            f.write(md5_of(zip_path))
        for asset in ('icon.png', 'fanart.jpg'):
            if os.path.isfile(os.path.join(addon_dir, asset)):
                shutil.copy(os.path.join(addon_dir, asset), out_dir)
        if addon_id == REPO_ID:
            shutil.copy(zip_path, os.path.join(ROOT, REPO_ID + '.zip'))
        body = re.sub(r'^\s*<\?xml[^>]*\?>\s*', '', xml).strip()
        entries.append(body)
        print('OK  %s %s' % (addon_id, version))

    addons_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n'
                  + '\n\n'.join(entries) + '\n</addons>\n')
    with open(os.path.join(ROOT, 'addons.xml'), 'w', encoding='utf-8') as f:
        f.write(addons_xml)
    with open(os.path.join(ROOT, 'addons.xml.md5'), 'w') as f:
        f.write(md5_of(os.path.join(ROOT, 'addons.xml')))
    print('addons.xml y addons.xml.md5 regenerados')


if __name__ == '__main__':
    main()
