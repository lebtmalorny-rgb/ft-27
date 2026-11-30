"""Pin the newly created test VM to the requested Rocky9.8 snapshot."""
import configparser
from pathlib import Path
import shutil

assert Path('/etc/lun-aio-lab-id').read_text().strip() == 'lun-aio-20261127-vm189'
backup = Path('/root/lun-lab/repos-before-pin')
backup.mkdir(exist_ok=True, mode=0o700)
mapping = {'baseos': 'BaseOS', 'appstream': 'AppStream',
           'extras': 'extras', 'crb': 'CRB'}
found = set()
for path in Path('/etc/yum.repos.d').glob('rocky*.repo'):
    if not (backup / path.name).exists():
        shutil.copy2(path, backup / path.name)
    config = configparser.ConfigParser(interpolation=None)
    config.read(path)
    for section in config.sections():
        if section in mapping:
            config.remove_option(section, 'mirrorlist')
            config.remove_option(section, 'metalink')
            config.set(section, 'baseurl',
                       'https://dl.rockylinux.org/vault/rocky/9.8/' +
                       mapping[section] + '/$basearch/os/')
            config.set(section, 'enabled', '1')
            found.add(section)
        else:
            config.set(section, 'enabled', '0')
    with path.open('w') as stream:
        config.write(stream)
assert found == set(mapping), found
print('Pinned BaseOS/AppStream/extras/CRB to official Rocky9.8 vault; GPG checks retained.')
