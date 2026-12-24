#!/usr/bin/env python3
"""Add identity-bound tools to eligible structured sessions; optionally isolate agent settings."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parent
LEGACY = {'openviking-memory', 'openviking-test', 'orca_openviking'}
FORWARD = ['HOME','PATH','ORCA_AGENT_SESSION_ID','ORCA_USER_DATA_PATH','ORCA_CLI_COMMAND',
           'OPENVIKING_URL','OPENVIKING_HOOK_SOURCE','OV_ORCA_DISPATCH','OV_ORCA_USER','OV_ORCA_ROOT']

PREFIX = ROOT.parents[1]
HOME_KEYS = {'codex':'CODEX_HOME', 'omp':'PI_CODING_AGENT_DIR'}

def profile(agent, user, env, cfg):
    isolated = cfg.get('isolatedAgentHomes', False)
    shared = cfg.get('sharedCodexHome', False)
    if type(isolated) is not bool or type(shared) is not bool or (shared and not isolated):
        raise ValueError('Invalid isolation policy')
    if not isolated:
        default = '.codex' if agent == 'codex' else '.omp/agent'
        return Path(env.get(HOME_KEYS[agent]) or Path(env['HOME'])/default), False
    if shared and agent == 'codex':
        path = Path(env['HOME'])/'.openviking'/'orca-codex'
        st = path.lstat()
        if not path.is_absolute() or not path.is_dir() or path.is_symlink() or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError('Unsafe shared Codex directory')
        return path, True
    path = PREFIX
    for part in ('profiles', user, agent):
        path /= part
        path.mkdir(mode=0o700, exist_ok=True)
        st = path.lstat()
        if path.is_symlink() or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError('Unsafe profile directory')
    return path, True

def conflict(agent, args, home, suppress=()):
    if any('pi-coding-agent-extension' in arg or any(name in arg for name in LEGACY) for arg in args):
        return True
    if agent == 'codex':
        for cfg in (home/'config.toml', Path.cwd()/'.codex/config.toml'):
            if cfg.exists() and (LEGACY.intersection(tomllib.loads(cfg.read_text()).get('mcp_servers', {})) - set(suppress)):
                return True
        return False
    if suppress:
        return any(arg.split('=', 1)[0] in ('--only-mcp', '--no-extensions') for arg in args)
    for home in [home, Path.cwd()/'.omp']:
        for name in ('mcp.json','.mcp.json'):
            cfg=home/name
            if cfg.exists() and LEGACY.intersection(json.loads(cfg.read_text()).get('mcpServers',{})):
                return True
    return False

def thread_config(line):
    """Orca supplies per-thread MCP settings as dotted Codex config keys."""
    if b'mcp_servers' not in line:
        return line
    try:
        request = json.loads(line)
        if request.get('method') not in ('thread/start','thread/resume','thread/fork'):
            return line
        config = request['params']['config']
        if not isinstance(config, dict):
            return line
        removed = [key for key in config if key.startswith(
            ('mcp_servers.openviking-test.', 'mcp_servers.orca_openviking.'))]
        if not removed:
            return line
        for key in removed:
            del config[key]
        return json.dumps(request, separators=(',', ':')).encode()+b'\n'
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return line

def omp_session_config(line):
    if b'mcpServers' not in line:
        return line
    try:
        request = json.loads(line)
        if request.get('method') not in ('session/new', 'session/load', 'session/resume', 'session/fork'):
            return line
        servers = request['params']['mcpServers']
        if not isinstance(servers, list):
            return line
        kept = [s for s in servers if str(s.get('name')).lower() not in LEGACY]
        if len(kept) == len(servers):
            return line
        request['params']['mcpServers'] = kept
        return json.dumps(request, separators=(',', ':')).encode() + b'\n'
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return line

def omp_servers(policy):
    names = policy.get('ompAllowedMcpServers')
    if names is None:
        return None
    if not isinstance(names, list) or not all(
            isinstance(n, str) and re.fullmatch(r'[A-Za-z0-9_.-]+', n)
            and n.lower() not in LEGACY for n in names):
        raise ValueError('Invalid ompAllowedMcpServers')
    # OMP treats an empty list as unrestricted.
    if not names:
        raise ValueError('Expected at least one OMP server')
    return ','.join(names)

def run_filtered(command, runtime):
    """Keep stdout/stderr attached to Orca. Only adapt stdin, without logging."""
    import signal
    import threading
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, bufsize=0)
    def forward(sig, frame):
        proc.send_signal(sig)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, forward)

    recall = None
    if runtime.get('recall'):
        from legacy_recall import RecallTurns
        recall = RecallTurns()
    def pump():
        try:
            with proc.stdin as sink, os.fdopen(os.dup(0), 'rb') as source:
                for line in source:
                    if runtime.get('filter'):
                        line = thread_config(line)
                    if runtime.get('omp'):
                        line = omp_session_config(line)
                    data = memoryview(recall.apply(line) if recall else line)
                    while data:
                        data = data[sink.write(data):]
        except BrokenPipeError:
            pass
    threading.Thread(target=pump,daemon=True).start()
    return proc.wait()

def select(agent,args,env,*,runtime=None):
    if env.get('ORCA_STRUCTURED_SESSION')!='1' or not env.get('ORCA_AGENT_SESSION_ID'):
        return args
    if (agent=='codex' and args[-1:]!=['app-server']) or (agent=='omp' and args[:1]!=['acp']):
        return args
    try:
        raw=subprocess.run(['node',str(ROOT/'start.mjs')],env=env,stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=2,check=True)
        plan=json.loads(raw.stdout)
        if plan.get('state') not in ('pending','bound') or plan.get('user') not in ('fullstack-bot','qa-bot','code-bot','ops-bot'):
            return args
        policy = json.loads((PREFIX/'policy.json').read_text())
        qa_bot = agent=='codex' and plan.get('role')=='bot' and plan['user']=='qa-bot'
        native = (ROOT/'IDENTITY_ONLY').is_file()
        filter_thread = agent == 'codex' and (
            (native and policy.get('filterCodexThreadMcp') is True) or
            (qa_bot and policy.get('filterQaThreadMcp') is True))
        history = policy.get('preserveCodexHistorySessions', [])
        if not isinstance(history, list):
            return args
        preserve = (filter_thread and plan.get('role') == 'bot' and
                    env['ORCA_AGENT_SESSION_ID'] in history)
        suppress = []
        if preserve:
            home, isolated = profile(agent, plan['user'], env, {})
            config = home/'config.toml'
            if config.is_file():
                servers = tomllib.loads(config.read_text()).get('mcp_servers', {})
                suppress = [name for name in ('orca_openviking','openviking-test') if name in servers]
        else:
            home, isolated = profile(agent, plan['user'], env, policy)
        allowed = omp_servers(policy) if native and agent == 'omp' else None
        if allowed:
            suppress = LEGACY
        if conflict(agent,args,home,suppress):
            if native and agent == 'omp':
                print('Orca OpenViking: OMP configuration conflict, extension skipped', file=sys.stderr)
            return args
        if agent=='codex':
            cfg={'command':'node','args':[str(ROOT/'hook/servers/mcp-proxy.mjs')],'env_vars':FORWARD}
            flags=[part for k,v in cfg.items() for part in ('-c','mcp_servers.openviking-memory.'+k+'='+json.dumps(v))]
            if native:
                flags.extend(json.loads((ROOT/'native-hooks.json').read_text()))
                if plan.get('role') == 'worker':
                    # Orca can revoke the dispatch as soon as turn/completed arrives.
                    # Finish Stop capture while authorized. SessionEnd still rechecks.
                    env['OPENVIKING_WRITE_PATH_ASYNC'] = 'false'
            for name in suppress:
                flags.extend(['-c',f'mcp_servers.{name}.enabled=false'])
            result=[*args[:-1],*flags,'app-server']
        else:
            result=[*args,'--extension',str(ROOT/'pi/index.ts')]
            if allowed:
                result.extend(['--only-mcp', allowed])
                if runtime is not None:
                    runtime['omp'] = True
        if runtime is not None and (isolated or preserve) and filter_thread:
            runtime['filter'] = True
        roots = [] if (ROOT/'IDENTITY_ONLY').exists() else policy.get('recallPilotRoots')
        if runtime is not None and agent=='codex' and plan['user']=='qa-bot' and isinstance(roots,list) and roots:
            root = plan.get('root') if plan.get('role') == 'worker' else env['ORCA_AGENT_SESSION_ID']
            if policy.get('recallDiagnostics') is True and roots == [root] and root:
                env['OV_RECALL_ROOT'] = root
            if plan.get('role') == 'worker':
                prepared = ROOT/'recall-flags.json'
                if plan.get('root') in roots and isolated and prepared.is_file() and policy.get('sharedCodexHome') is True:
                    hook, trust = json.loads(prepared.read_text())
                    result[-1:-1] = ['-c',hook,'-c',trust]
            else:
                runtime['recall'] = env['ORCA_AGENT_SESSION_ID'] in roots
        if isolated:
            env[HOME_KEYS[agent]] = str(home)
        env.update(OV_ORCA_ROOT=plan.get('root',''),OV_ORCA_USER=plan['user'],OV_ORCA_DISPATCH=plan.get('dispatch',''),
                   OPENVIKING_URL='http://127.0.0.1:1934',OPENVIKING_HOOK_SOURCE=agent)
        return result
    except (KeyError,OSError,ValueError,AttributeError,TypeError,subprocess.SubprocessError):
        return args

if __name__=='__main__':
    agent,*args=sys.argv[1:]
    if agent not in ('codex','omp'):
        sys.exit('expected codex or omp')
    exe=shutil.which(agent)
    if agent == 'omp' and exe and Path(exe).samefile(ROOT/'orca-omp'):
        sys.exit('OMP resolves to its own launcher')
    if not exe or Path(exe).resolve()==Path(__file__).resolve():
        sys.exit('original agent unavailable')
    runtime = {}
    command = [exe,*select(agent,args,os.environ,runtime=runtime)]
    if runtime:
        sys.exit(run_filtered(command,runtime))
    os.execv(exe,command)
