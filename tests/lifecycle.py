import json, os, subprocess, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    prefix = home / 'isolated installation'
    current = prefix / 'current'
    policy = prefix / 'policy.json'
    sid = '11111111-1111-4111-8111-111111111111'
    cli = home / 'fixture'
    cli.write_text("""#!/usr/bin/env python3
import sys,json
result = {'workers': [], 'page': {'hasMore': False}} if 'worker-list' in sys.argv else {
    'chats': [{'id': '%s', 'closed': False}] if '测试工程师' in sys.argv else []}
print(json.dumps({'ok': True, 'result': result}))
""" % sid)
    cli.chmod(0o700)
    env = dict(PATH=os.environ['PATH'], HOME=tmp, ORCA_CLI_COMMAND=str(cli),
               ORCA_AGENT_SESSION_ID=sid)

    def manage(action, success=True, target=prefix, **extra):
        proc = subprocess.run([root/'scripts'/action, *(['--legacy-read-only'] if action=='install' else []), '--prefix', target],
                              env={**env, **extra}, capture_output=True)
        assert (proc.returncode == 0) == success, proc.stderr

    def plan():
        return json.loads(subprocess.check_output(['node', current/'start.mjs'], env=env))

    manage('uninstall', False, home)
    manage('install')
    manage('doctor')
    first = current.resolve()
    assert plan()['state'] == 'off'
    assert not (current/'pi-probe.ts').exists()
    cfg = json.loads(policy.read_text())
    cfg['enabled'] = True
    policy.write_text(json.dumps(cfg))
    assert plan()['state'] == 'off'
    manage('doctor', False)
    cfg['allowedRootSessions'] = [sid]
    policy.write_text(json.dumps(cfg))
    manage('doctor')
    assert plan() == dict(state='bound', role='bot', user='qa-bot')
    for roots, valid in [([sid], True), (["other"], False), (sid, False)]:
        policy.write_text(json.dumps(dict(cfg, memoryGuidanceRoots=roots)))
        manage("doctor", valid)
    policy.write_text(json.dumps(cfg))
    # Existing bridges in either host must suppress injection.
    import runpy
    select_args = runpy.run_path(str(current/'overlay-wrapper.py'))['select']
    for agent, args, filename, contents in [
        ('codex', ['app-server'], 'config.toml', '[mcp_servers.orca_openviking]'),
        ('omp', ['acp'], 'mcp.json', '{"mcpServers":{"orca_openviking":{}}}'),
    ]:
        settings = home/filename
        settings.write_text(contents)
        from unittest.mock import patch
        with patch.dict(os.environ, dict(CODEX_HOME=tmp, PI_CODING_AGENT_DIR=tmp)):
            launch_env = dict(env, ORCA_STRUCTURED_SESSION='1', CODEX_HOME=tmp, PI_CODING_AGENT_DIR=tmp)
            assert select_args(agent, args, launch_env) == args
            assert 'OV_ORCA_USER' not in launch_env
            cfg['isolatedAgentHomes'] = True
            policy.write_text(json.dumps(cfg))
            key = 'CODEX_HOME' if agent == 'codex' else 'PI_CODING_AGENT_DIR'
            original = dict(launch_env)
            ordinary = dict(original, ORCA_STRUCTURED_SESSION='0')
            assert select_args(agent, args, ordinary) == args and ordinary[key] == tmp
            assert select_args(agent, args, launch_env) != args
            profile = prefix/'profiles'/'qa-bot'/agent
            assert Path(launch_env[key]) == profile and launch_env['HOME'] == tmp
            assert profile.stat().st_mode & 0o777 == 0o700
            assert not list(profile.iterdir())
            assert settings.read_text() == contents
            (profile/filename).write_text(contents)
            blocked = original.copy()
            assert select_args(agent, args, blocked) == args and blocked == original
            (profile/filename).unlink()
            (profile/'marker').touch()
            cfg['isolatedAgentHomes'] = False
            policy.write_text(json.dumps(cfg))
            launch_env = original.copy()
            settings.unlink()
            assert select_args(agent, args, launch_env) != args
    adapt = runpy.run_path(str(current/'overlay-wrapper.py'))['thread_config']
    for method in ('thread/start','thread/resume','thread/fork','turn/start'):
        keep = {'mcp_servers.openviking-test-extra.args': ['keep'], 'model':'fixture'}
        config = dict(keep, **{'mcp_servers.openviking-test.command':'false',
                              'mcp_servers.orca_openviking.url':'http://localhost'})
        message = dict(method=method, id=12, params=dict(config=config, cwd='/tmp'))
        raw = json.dumps(message).encode()+b'\n'
        if method=='turn/start':
            assert adapt(raw)==raw
        else:
            message['params']['config'] = keep
            assert json.loads(adapt(raw)) == message
    cfg.update(isolatedAgentHomes=True, sharedCodexHome=True, filterQaThreadMcp=True)
    policy.write_text(json.dumps(cfg))
    shared = home/'.openviking'/'orca-codex'
    shared.mkdir(parents=True,mode=0o700)
    for bot, user in [('测试工程师','qa-bot'), ('全栈工程师','fullstack-bot')]:
        cli.write_text(cli.read_text().replace('测试工程师', bot))
        launch_env = dict(env, ORCA_STRUCTURED_SESSION='1')
        runtime = {}
        assert select_args('codex', ['app-server'], launch_env, runtime=runtime) != ['app-server']
        assert bool(runtime.get('filter')) == (user=='qa-bot')
        assert launch_env['CODEX_HOME'] == str(shared)
        assert launch_env['OV_ORCA_USER'] == user
    shared.chmod(0o755)
    blocked = dict(env, ORCA_STRUCTURED_SESSION='1')
    assert select_args('codex', ['app-server'], blocked) == ['app-server']
    assert 'CODEX_HOME' not in blocked
    cfg['disabledSessions'] = [sid]
    policy.write_text(json.dumps(cfg))
    assert plan()['state'] == 'off'
    fake = home/'node'
    fake.write_text('#!/bin/sh\nexit 1\n')
    fake.chmod(0o700)
    manage('install', False, PATH=tmp+':'+env['PATH'])
    assert current.resolve() == first and plan()['state'] == 'off'
    manage('install')
    assert current.resolve() != first and (prefix/'previous').resolve() == first
    manage('rollback')
    assert current.resolve() == first and json.loads(policy.read_text()) == cfg
    assert (profile/'marker').exists()
    manage('uninstall')
    assert not prefix.exists()
    assert json.loads(next(home.glob('*.uninstalled-*/policy.json')).read_text()) == cfg
    print('Lifecycle passed')
