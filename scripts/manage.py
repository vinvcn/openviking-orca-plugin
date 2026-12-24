#!/usr/bin/env python3
"""Package immutable releases under a dedicated, explicitly selected prefix."""
import re, argparse, gzip, json, os, shutil, subprocess, tempfile, uuid, hashlib
from pathlib import Path

SRC=Path(__file__).resolve().parents[1]
MARK='.orca-openviking-v1'
def require(ok,reason):
    if not ok: raise SystemExit(reason)

def build(dest,native=False):
    version=(SRC/'VERSION').read_text().strip()
    require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',version),'Invalid adapter version')
    (dest/'VERSION').write_text(version+'\n')
    patch='identity.patch' if native else 'read-only.patch'
    if native: (dest/'IDENTITY_ONLY').touch()
    for name,source in [('hook','agent-hook-plugin'),('pi','pi-coding-agent-extension')]:
        shutil.copytree(SRC/'upstream/examples'/source,dest/source)
        (dest/name).symlink_to(source)
    subprocess.run(['patch','--batch','--fuzz=0','-s','-p1','-i',str(SRC/'patches'/patch)],cwd=dest,check=True)
    for path in (SRC/'identity').glob('*.mjs'):
        if native and path.name in ('catalog.mjs','remember.mjs','legacy-config.mjs','pilot.mjs'):
            continue
        shutil.copy2(path,dest/'hook/lib')
    launchers = ['orca-codex','orca-omp','overlay-wrapper.py','plan.mjs','start.mjs']
    if native: launchers.append('omp-worker.mjs')
    if not native:
        launchers.extend(['legacy_recall.py','recall.mjs'])
    for name in launchers:
        shutil.copy2(SRC/'launcher'/name,dest)
    (dest/'pi/shared').symlink_to('../agent-hook-plugin/lib')
    sdk=(SRC/'vendor/sdk.mjs.gz').read_bytes()
    require(hashlib.sha256(sdk).hexdigest()==(SRC/'vendor/sdk.sha256').read_text().strip(),'Invalid SDK checksum')
    (dest/'pi/sdk.mjs').write_bytes(gzip.decompress(sdk))
    legacy=[] if native else ['recall.mjs','hook/lib/pilot.mjs','hook/lib/legacy-config.mjs']
    for f in [*legacy, *(['omp-worker.mjs'] if native else []),'start.mjs','hook/lib/binding.mjs','hook/lib/backend.mjs','hook/lib/mcp-proxy-core.mjs','pi/lib/mcp-bridge.mjs']:
        subprocess.run(['node','--check',str(dest/f)],check=True)
    if native:
        from native_hooks import prepare
        prepare(dest)
    (dest/'REVISION').write_text((SRC/'upstream/REVISION').read_text())

def release(prefix,key):
    path=prefix/key
    if not path.is_symlink():
        require(not path.exists(),'Unexpected path '+key)
        return None
    target=path.resolve()
    require(target.parent==prefix/'releases' and (target/'REVISION').is_file(),'Invalid release pointer')
    return target

def link(prefix,key,target):
    tmp=prefix/('.next-'+uuid.uuid4().hex)
    tmp.symlink_to(target.relative_to(prefix))
    os.replace(tmp,prefix/key)

def manage(action,prefix,native=None):
    require(not prefix.is_symlink(),'Refusing symlink prefix')
    prefix=prefix.resolve()
    marker=prefix/MARK
    if action=='install' and not prefix.exists():
        prefix.mkdir(parents=True,mode=0o700)
        marker.write_text(str(prefix))
        (prefix/'releases').mkdir()
        shutil.copyfile(SRC/'config/policy.json',prefix/'policy.json')
    require(marker.is_file() and marker.read_text()==str(prefix) and not marker.is_symlink(),'Unmanaged prefix')
    require(not (prefix/'releases').is_symlink(),'Invalid releases directory')
    current=release(prefix,'current')
    previous=release(prefix,'previous')
    if action=='install':
        if native is None:
            native = current is None or (current/'IDENTITY_ONLY').is_file()
        require(not current or (current/'IDENTITY_ONLY').exists()==native,'Use a separate prefix for a different adapter mode')
        dest=Path(tempfile.mkdtemp(dir=prefix/'releases',prefix='v-'))
        try: build(dest,native)
        except BaseException:
            shutil.rmtree(dest)
            raise
        if current:link(prefix,'previous',current)
        link(prefix,'current',dest)
        print('Installed',(dest/'VERSION').read_text().strip(),dest.name,'native' if native else 'legacy-read-only','No host settings changed')
    elif action=='doctor':
        require(current,'Not installed')
        cfg=json.loads((prefix/'policy.json').read_text())
        allowed=json.loads((SRC/'config/policy.json').read_text())['bots']
        if (current/'omp-worker.mjs').is_file() and (current/'IDENTITY_ONLY').is_file():
            allowed.update({'代码 Bot':'code-bot','运维 Bot':'ops-bot'})
        bots=cfg.get('bots')
        require(type(cfg.get('enabled'))==bool and isinstance(cfg.get('disabledSessions'),list)
                and isinstance(bots,dict) and bots and all(k in allowed and allowed[k]==v for k,v in bots.items()),'Invalid policy')
        require(type(cfg.get('isolatedAgentHomes',False))==bool,'Invalid isolatedAgentHomes')
        idle=cfg.get('workerIdleSeconds')
        require(idle is None or (type(idle) is int and 300 <= idle <= 604800),'Invalid workerIdleSeconds')
        if cfg.get('ompAllowedMcpServers') is not None:
            import runpy
            require((current/'IDENTITY_ONLY').is_file(), 'OMP filtering requires native mode')
            try:
                runpy.run_path(str(SRC/'launcher/overlay-wrapper.py'))['omp_servers'](cfg)
            except ValueError as exc:
                raise SystemExit(str(exc))
        filtering=cfg.get('filterQaThreadMcp',False)
        require(type(filtering)==bool and (not filtering or cfg.get('isolatedAgentHomes')), 'Invalid filterQaThreadMcp')
        native_filter=cfg.get('filterCodexThreadMcp',False)
        require(type(native_filter)==bool and (not native_filter or (cfg.get('isolatedAgentHomes') and (current/'IDENTITY_ONLY').is_file())), 'Invalid filterCodexThreadMcp')
        filtering=filtering or native_filter
        shared=cfg.get('sharedCodexHome',False)
        require(type(shared)==bool and (not shared or cfg.get('isolatedAgentHomes')), 'Invalid sharedCodexHome')
        all_chats=cfg.get('allMappedBotChats',False)
        require(type(all_chats)==bool and (not all_chats or (current/'IDENTITY_ONLY').is_file()), 'Invalid allMappedBotChats')
        roots=cfg.get('allowedRootSessions')
        require(isinstance(roots,list) and (roots or not cfg['enabled']) and all(isinstance(x,str) and re.fullmatch(r'(?:bot-group-member-)?[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}',x) for x in roots + cfg['disabledSessions']), 'Invalid session policy')
        bot_only=cfg.get("memoryGuidanceBotsOnly",False)
        require(type(bot_only)==bool and not (bot_only and cfg.get("memoryGuidanceWorkersOnly")), "Invalid Bot guidance mode")
        guidance=cfg.get("memoryGuidanceRoots",[])
        require(type(cfg.get("memoryGuidanceWorkersOnly",False))==bool, "Invalid memory guidance mode")
        require(isinstance(guidance,list) and all(x in roots and x not in cfg["disabledSessions"] for x in guidance), "Invalid memory guidance roots")
        recall=cfg.get('recallPilotRoots',[])
        require(isinstance(recall,list) and all(x in roots for x in recall), 'Invalid recall pilot roots')
        preserve=cfg.get('preserveCodexHistorySessions',[])
        require(isinstance(preserve,list) and all(x in roots for x in preserve) and (not preserve or filtering), 'Invalid history selection')
        if (current/'IDENTITY_ONLY').exists():
            require((current/'native-hooks.json').is_file(),'Missing native hook settings')
            require(not recall and not cfg.get('rememberPilot'),'Legacy pilots do not apply to native installs')
        for f in ['node','codex','omp','orca-ide']:
            require(shutil.which(f),'Missing '+f)
        for f in ['orca-codex','orca-omp','overlay-wrapper.py']:
            require(os.access(current/f,os.X_OK),'Missing executable '+f)
        for f in ['pi/sdk.mjs','hook/lib/backend.mjs','pi/shared/binding.mjs' if (current/'IDENTITY_ONLY').exists() else 'pi/shared/pilot.mjs']:
            require((current/f).is_file(),'Missing '+f)
        subprocess.run(['node','start.mjs'],cwd=current,env={'PATH':os.environ['PATH'],'HOME':str(Path.home())},check=True,stdout=subprocess.DEVNULL)
        version=(current/'VERSION').read_text().strip() if (current/'VERSION').is_file() else 'unversioned'
        print('Offline checks passed',version,current.name,'enabled=',cfg['enabled'])
    elif action=='rollback':
        require(previous and current,'No previous release')
        link(prefix,'current',previous)
        link(prefix,'previous',current)
        print('Restored',previous.name)
    elif action=='uninstall':
        require(current,'Not installed')
        dest=prefix.with_name(prefix.name+'.uninstalled-'+uuid.uuid4().hex[:8])
        prefix.rename(dest)
        print('Archived',dest)

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('action',choices=['install','doctor','rollback','uninstall'])
    args.add_argument('--prefix',type=Path,required=True)
    mode=args.add_mutually_exclusive_group()
    mode.add_argument('--native', action='store_true',default=None)
    mode.add_argument('--legacy-read-only',dest='native',action='store_false',default=None)
    a=args.parse_args()
    manage(a.action,a.prefix,a.native)
