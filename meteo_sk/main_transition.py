"""One-time, explicitly requested migration from the retired updater branch.

This module is shipped only in the transitional legacy snapshot. The root
launcher's original update machinery is unchanged on both branches. A working
legacy snapshot remains available while the main launcher performs its own trial.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from . import updates
from .config import write_private

APPROVED_MAIN = '4c9e7d28b277a05fccc14a8aa678306fa43bf720'
LEGACY = 'tuya-internet'
REF = 'refs/meteo-updates/main'
BACKUP = 'legacy-to-main-state.backup.json'
APP_ROOT = Path(__file__).resolve().parents[1]


class MigrationError(Exception):
    """Fixed safe messages for the authenticated web UI."""


def _files(path):
    root=path.parent.resolve()
    folder=updates.directory(path)
    if (path.name!='config.json' or path.is_symlink() or not path.is_file()
            or folder.is_symlink() or not folder.is_dir()
            or (root/'.git').is_symlink() or not (root/'.git').is_dir()):
        raise MigrationError('Neštandardná inštalácia. Prechod bezpečne odmietnutý.')
    return root,folder


def _state(path):
    try:
        data=updates.read_state(path)
    except updates.ERRORS:
        raise MigrationError('Stav aktualizátora nie je platný.') from None
    if not data.get('base') or not data.get('active'):
        raise MigrationError('Aktualizátor ešte nie je pripravený.')
    return data


def available(path, app_root=APP_ROOT):
    try:
        root,folder=_files(path);data=_state(path)
        running=folder/data['active']
        if not os.environ.get('METEO_LAUNCHER') or os.geteuid()==0:
            return {'available':False,'target':APPROVED_MAIN[:12],'message':'Prechod vyžaduje bežný systémový launcher.'}
        if data.get('trial') or (folder/'request').exists():
            return {'available':False,'target':APPROVED_MAIN[:12],'message':'Počkajte na dokončenie aktuálnej skúšky.'}
        if running!=app_root.resolve() or running.is_symlink() or not running.is_dir():
            return {'available':False,'target':APPROVED_MAIN[:12],'message':'Najprv musí bežať potvrdená prechodová verzia starej vetvy.'}
        if data['base']==APPROVED_MAIN:
            if not (folder/BACKUP).is_file() or (folder/BACKUP).is_symlink():
                return {'available':False,'target':APPROVED_MAIN[:12],'message':'Pôvodný stav prechodu nie je dostupný.'}
            message='Beží záložná verzia. Skúšku Main môžeš zopakovať.'
        else:
            message='Prechodová verzia je pripravená. Po spustení sa overí presná verzia Main.'
        return {'available':True,'target':APPROVED_MAIN[:12],'message':message}
    except (MigrationError,*updates.ERRORS):
        return {'available':False,'target':APPROVED_MAIN[:12],'message':'Prechod zatiaľ nie je pripravený.'}


def _head(root):return updates.git(root,'rev-parse','HEAD')
def _branch(root):return updates.git(root,'branch','--show-current')
def _clean(root):return not updates.git(root,'status','--porcelain','--untracked-files=no')


def _common_dir(folder):
    p=Path(updates.git(folder,'rev-parse','--git-common-dir'))
    return (p if p.is_absolute() else folder/p).resolve()


def _validate_root(path,data,app_root):
    root,folder=_files(path)
    if data.get('trial') or (folder/'request').exists():
        raise MigrationError('Iná aktualizácia ešte prebieha.')
    active=folder/data['active']
    if (active!=app_root.resolve() or active.is_symlink() or not active.is_dir()
            or active==root or not _clean(active) or _head(active)!=data['active']
            or _branch(active) or _common_dir(active)!=(root/'.git').resolve()):
        raise MigrationError('Aktívna prechodová verzia nie je čistá alebo potvrdená.')
    if not _clean(root) or _head(root)!=data['base'] or _common_dir(root)!=(root/'.git').resolve():
        raise MigrationError('Pôvodná inštalácia má lokálne úpravy. Nič nemením.')
    branch=_branch(root)
    if branch==LEGACY and data['base']!=APPROVED_MAIN:
        return root,folder,False
    if branch=='main' and data['base']==APPROVED_MAIN:
        # A failed main trial leaves precisely this main checkout and the still
        # confirmed legacy snapshot. A retry is explicit; never boot-migrate.
        backup=folder/BACKUP
        if backup.is_symlink() or not backup.is_file():
            raise MigrationError('Chýba pôvodná záloha prechodu.')
        try:original=json.loads(backup.read_text())
        except (OSError,ValueError):raise MigrationError('Pôvodná záloha prechodu nie je platná.') from None
        if (not isinstance(original,dict) or not updates.SHA.fullmatch(str(original.get('base','')))
                or original.get('active')!=data['active'] or original['base']==APPROVED_MAIN
                or updates.git(root,'rev-parse','refs/heads/'+LEGACY)!=original['base']):
            raise MigrationError('Záložná vetva sa zmenila; nič nemením.')
        return root,folder,True
    raise MigrationError('Vetva a stav aktualizátora sa nezhodujú. Nič nemením.')


def _blob(root,rev,name):
    return subprocess.run(['git','-c','core.hooksPath=/dev/null','show',rev+':'+name],cwd=root,
        capture_output=True,check=True,timeout=90,env={**os.environ,'GIT_TERMINAL_PROMPT':'0'}).stdout


def _verify_non_app(root,legacy_rev,target):
    # File content AND mode of system unit, installer, requirements must match.
    for name in updates.NON_APP:
        before=updates.git(root,'ls-tree',legacy_rev,'--',name)
        after=updates.git(root,'ls-tree',target,'--',name)
        if not before or not after or before.split()[0]!=after.split()[0]:
            raise MigrationError('Inštalačné súbory sa líšia. Prechod odmietnutý.')
        if name!='meteo_sk/updates.py':
            if before!=after:
                raise MigrationError('Inštalátor, služba alebo závislosti sa zmenili. Prechod odmietnutý.')
        else:
            a=_blob(root,legacy_rev,name);b=_blob(root,target,name)
            if a.count(b'BRANCH = "tuya-internet"')!=1 or a.count('Vyžaduje inštaláciu z vetvy tuya-internet'.encode())!=1:
                raise MigrationError('Starý launcher nemá očakávanú podobu.')
            expected=a.replace(b'BRANCH = "tuya-internet"',b'BRANCH = "main"').replace(
                'Vyžaduje inštaláciu z vetvy tuya-internet'.encode(),'Vyžaduje inštaláciu z vetvy main'.encode())
            if expected!=b:
                raise MigrationError('Launcher obsahuje ďalšie zmeny. Prechod odmietnutý.')


def _fetch(root):
    if not updates.SHA.fullmatch(APPROVED_MAIN):raise MigrationError('Verzia Main nie je pevne schválená.')
    updates.git(root,'-c','http.followRedirects=false','-c','protocol.file.allow=never','-c','protocol.ext.allow=never',
        'fetch','--no-tags','--no-recurse-submodules','--no-write-fetch-head',updates.REMOTE,'refs/heads/main:'+REF)
    tip=updates.git(root,'rev-parse',REF+'^{commit}')
    if not updates.SHA.fullmatch(tip):raise MigrationError('GitHub nevrátil platný Main.')
    # If Main advanced after bridge publication, use the exact approved ancestor;
    # the usual main updater handles its descendants after the trial succeeds.
    updates.git(root,'merge-base','--is-ancestor',APPROVED_MAIN,tip)
    return APPROVED_MAIN


def _local_main(root,target):
    names=updates.git(root,'for-each-ref','--format=%(refname)','refs/heads/main').splitlines()
    if 'refs/heads/main' not in names:return None
    old=updates.git(root,'rev-parse','refs/heads/main')
    try:updates.git(root,'merge-base','--is-ancestor',old,target)
    except subprocess.SubprocessError:
        raise MigrationError('Lokálna main je odlišná alebo novšia. Bez prepisovania ju nezmením.') from None
    return old


def _smoke(path,root,folder,target):
    with tempfile.TemporaryDirectory(prefix='main-transition-',dir=folder) as temp:
        tree=Path(temp)/'candidate';output=Path(temp)/'demo';output.mkdir()
        updates.git(root,'worktree','add','--detach',str(tree),target)
        try:
            if (tree.is_symlink() or _head(tree)!=target or updates.git(tree,'status','--porcelain')
                    or any((tree/f).exists() or (tree/f).is_symlink() for f in ('config.json','.meteo-admin','touch_calibration.json','.meteo-updates'))):
                raise MigrationError('Skúšobný pracovný strom nie je bezpečný.')
            subprocess.run([sys.executable,'main.py','--config',str(path),'--render-demo',str(output)],
                cwd=tree,check=True,timeout=120,capture_output=True,
                env={**os.environ,'PYTHONPATH':'','PYTHONDONTWRITEBYTECODE':'1','METEO_DATA_DIR':str(root)})
            if not (output/'view_launcher.png').is_file():
                raise MigrationError('Main nevykreslil skúšobnú obrazovku.')
            if not _clean(tree):raise MigrationError('Skúška zmenila súbory zdrojov.')
        finally:
            try:updates.git(root,'worktree','remove',str(tree))
            except updates.ERRORS:
                # Only this newly created isolated temporary worktree may be
                # removed forcibly; never the original or active snapshot.
                updates.git(root,'worktree','remove','--force',str(tree))


def migrate(path,lock,app_root=APP_ROOT):
    if not os.environ.get('METEO_LAUNCHER') or os.geteuid()==0:
        raise MigrationError('Túto inštaláciu nespustil podporovaný launcher.')
    root,folder=_files(path);data=_state(path)
    root,folder,retry=_validate_root(path,data,app_root)
    original=(folder/'state.json').read_bytes()
    config=path.read_bytes()
    target=_fetch(root)
    if retry:
        legacy_base=json.loads((folder/BACKUP).read_text())['base']
    else:
        legacy_base=data['base']
    _verify_non_app(root,legacy_base,target)
    _verify_non_app(root,data['active'],target)
    local=_local_main(root,target)
    _smoke(path,root,folder,target)
    with lock:
        # Revalidate state and checkout after the long read-only smoke test;
        # do not override changed settings or another actor's local checkout.
        if (folder/'state.json').read_bytes()!=original or path.read_bytes()!=config:
            raise MigrationError('Nastavenia alebo stav boli medzitým zmenené. Skús znova.')
        _validate_root(path,data,app_root)
        if _local_main(root,target)!=local:raise MigrationError('Lokálna Main sa medzitým zmenila.')
        if not retry:write_private(folder/BACKUP,original)
        prospective=dict(data,base=target,trial=target,message='Overujem prechod na Main')
        prospective.pop('blocked',None);prospective.pop('previous',None)
        # State first: even an interruption cannot boot an untested main with
        # no trial flag. Until a successful switch, the old checkout is intact.
        updates.save_state(path,prospective)
        try:
            if not retry:
                if local is None:
                    updates.git(root,'switch','--no-overwrite-ignore','--create','main',target)
                else:
                    updates.git(root,'switch','--no-overwrite-ignore','main')
                    if local!=target:
                        updates.git(root,'merge','--ff-only','--no-overwrite-ignore',target)
            if (_branch(root)!='main' or _head(root)!=target or not _clean(root)
                    or _head(folder/data['active'])!=data['active'] or path.read_bytes()!=config):
                raise MigrationError('Kontrola po prepnutí zlyhala.')
        except (MigrationError,*updates.ERRORS):
            if not retry and _branch(root)!=LEGACY:
                # A switch/FF can refuse ignored/untracked collisions. Restore
                # the original clean branch; never force/reset the local main.
                updates.git(root,'switch','--no-overwrite-ignore',LEGACY)
            if (not retry and _branch(root)==LEGACY and _head(root)==legacy_base) or (retry and _branch(root)=='main' and _head(root)==target):
                write_private(folder/'state.json',original)
            raise
    return {'target':target[:12]}
