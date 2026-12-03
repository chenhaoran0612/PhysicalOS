"""Device read-only transport. SSH credentials never enter model context."""
import base64
import hashlib
import io
import os
import re
import socket
import stat
import threading
import time
from pathlib import PurePosixPath

# Commands are product-owned constants. The model selects a probe identifier,
# never supplies shell text. No package installation, sudo, source, or actuators.
PROBES={
 'system':('系统与处理器',"uname -a; cat /etc/os-release 2>/dev/null; hostname; command -v lscpu >/dev/null && lscpu; head -c 16000 /proc/cpuinfo 2>/dev/null; cat /proc/device-tree/model 2>/dev/null"),
 'memory_storage':('内存与存储',"cat /proc/meminfo 2>/dev/null; df -h; command -v lsblk >/dev/null && lsblk -o NAME,TYPE,SIZE,MODEL"),
 'accelerators':('GPU 与计算加速器',"command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader; command -v lspci >/dev/null && lspci; ls /dev/dri /dev/nvidia* /dev/accel* 2>/dev/null"),
 'buses_sensors':('总线、传感器与设备节点',"command -v lsusb >/dev/null && lsusb; ls -l /dev/video* /dev/ttyUSB* /dev/ttyACM* /dev/i2c-* /dev/spidev* /sys/bus/iio/devices 2>/dev/null; ls /sys/class/net /sys/class/input 2>/dev/null"),
 'network':('网络接口',"ip -brief address 2>/dev/null; ip route 2>/dev/null; ss -lnt 2>/dev/null"),
 'services':('已安装服务与运行进程',"systemctl list-units --type=service --all --no-pager 2>/dev/null; ps -eo comm 2>/dev/null"),
 'software':('软件包与开发环境',"command -v python3 python pip3 ros2 roscore rosversion docker colcon catkin_make gcc cmake 2>/dev/null; python3 --version 2>/dev/null; dpkg-query -W -f='${Package} ${Version}\\n' 2>/dev/null | head -n 1500; rpm -qa 2>/dev/null | head -n 1500"),
 'robotics':('机器人中间件与部署目录',"ls -ld /opt/* /usr/local/share/* /etc/ros /etc/robot* 2>/dev/null; find /opt/ros /etc/ros -maxdepth 3 -type f 2>/dev/null | head -n 250; cat /proc/modules 2>/dev/null"),
 'containers':('已有容器',"command -v docker >/dev/null && docker ps -a --format '{{.Names}} | {{.Image}} | {{.Status}}' 2>/dev/null"),
}
DEFAULT_ROOTS=['/opt/ros','/etc/ros','/etc/robot','/usr/local/share']
# Seconds allowed per phase of an SSH connection. Through a public jump host one round trip
# takes over a second and the agent may offer several keys: measured on a real one, the key
# exchange took 3-5 s and the login 6 s, which the earlier 8 s limits did not always cover.
TCP_TIMEOUT=10;HANDSHAKE_TIMEOUT=20;AUTH_TIMEOUT=20;CHANNEL_TIMEOUT=15
# Seconds a chain of jump hosts may take in all before the next hop is not even tried (issue #15): with
# several hops the limits above add up, and a request must not wait for minutes on a route that crawls.
ROUTE_TIMEOUT=120
# "This machine's keys" (the ``agent`` login): the keys in the SSH agent and the key files ``ssh`` tries by
# itself. Found with a real robot on 2026-12-03: the terminal logged in with ~/.ssh/id_ed25519, the agent
# held no key, and the console was refused. KEY_HOME: the home folder to look in, None for the user's own.
DEFAULT_KEY_FILES=('id_ed25519','id_ecdsa','id_rsa');KEY_HOME=None
RESOLVE_OUTPUT_LIMIT=65536      # bytes of `ssh -G` output read from a jump host
SENSITIVE=re.compile(r'(?:^|/)(?:\.ssh|\.aws|\.config|\.env[^/]*|\.git|credentials?[^/]*|secrets?[^/]*|[^/]*(?:private[._-]?key|id_rsa|id_ed25519)[^/]*)(?:/|$)',re.I)


def redact(text):
    text=str(text)
    text=re.sub(r'(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----','[已隐藏私钥]',text)
    text=re.sub(r'(?im)^([^\n]*(?:password|passwd|api[_-]?key|access[_-]?token|secret|authorization)\s*[:=]\s*).+$',r'\1[已隐藏]',text)
    text=re.sub(r'(?i)Bearer\s+[A-Za-z0-9._~+/-]+=*','Bearer [已隐藏]',text)
    text=re.sub(r'\bsk-[A-Za-z0-9_-]{8,}','[已隐藏模型密钥]',text)
    return text


def _host(value):
    host=value.strip() if isinstance(value,str) else ''
    if not host or len(host)>253 or not re.fullmatch(r'[A-Za-z0-9._:%-]+',host) or host.startswith('-'):
        raise ValueError('请输入主机名或 IP 地址，不包含命令或 URL')
    # DNS labels are 1-63 characters; anything else fails deep inside name resolution with a codec error.
    if ':' not in host and any(not 1<=len(label)<=63 for label in host.removesuffix('.').split('.')):
        raise ValueError('主机名无效：每一段要有 1–63 个字符，例如 robot.example.com')
    return host


def _user(value):
    user=value.strip() if isinstance(value,str) else ''
    if not re.fullmatch(r'[A-Za-z0-9_.@-]{1,80}',user) or user.startswith('-'):raise ValueError('SSH 用户名无效')
    return user


def _port(port):
    if isinstance(port,bool) or not isinstance(port,int) or not 1<=port<=65535:raise ValueError('SSH 端口无效')
    return port


def target(p):return _host(p.get('host')),_port(p.get('port',22)),_user(p.get('username'))


def named_target(p):
    """A target the jump host resolves, as in ``ssh gate 'ssh name'``: user and port may be left to the jump
    host's ssh config (None / ''). The name ends up in a command on the jump host, so it is checked as a host."""
    user=p.get('username');port=p.get('port')
    return _host(p.get('host')),None if port in (None,'') else _port(port),_user(user) if user not in (None,'') else ''


def fingerprint(key):return 'SHA256:'+base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip('=')


def inspect_host(p,sock=None,hop='device',via_jump=False,**where):
    """Read a host key. ``sock`` is a channel through a jump host; without it the host is dialled directly.
    A failure says which hop it was (``hop``, and ``where``: the ``level`` and ``total`` of ConnectError) and
    whether nothing answered or something other than SSH did."""
    import paramiko
    host,port,user=target(p)
    transport=None;started=time.monotonic()
    try:
        if sock is None:
            try:sock=socket.create_connection((host,port),timeout=TCP_TIMEOUT)
            except TimeoutError:raise ConnectError(hop,'timeout',via_jump,**where) from None
            except OSError:raise ConnectError(hop,'unreachable',via_jump,**where) from None
        started=time.monotonic();transport=paramiko.Transport(sock);transport.banner_timeout=HANDSHAKE_TIMEOUT
        transport.start_client(timeout=HANDSHAKE_TIMEOUT);key=transport.get_remote_server_key()
        return {'host':host,'port':port,'username':user,'fingerprint':fingerprint(key),'key_type':key.get_name()}
    except (OSError,EOFError,paramiko.SSHException) as exc:
        # paramiko gives up on a silent host without saying "timeout": the clock tells the two apart.
        slow=_timed_out(exc) or time.monotonic()-started>=HANDSHAKE_TIMEOUT
        raise ConnectError(hop,'timeout' if slow else 'no_ssh',via_jump,**where) from None
    finally:
        if transport:transport.close()


SECRET_FIELDS=('password','private_key','passphrase')     # the saved login of one hop


def jumps_of(record):
    """The jump hosts of a connection record or of a confirmed host check, first hop first; [] means direct.
    Before issue #15 a record had one jump host in a field of its own (``jump``): read as a list of one."""
    jumps=record.get('jumps')
    if jumps is None:jumps=[record['jump']] if record.get('jump') else []
    return list(jumps)


def jump_secrets(secret,count):
    """The saved logins of ``count`` jump hosts, in the order of the hops. Before issue #15 the login of
    the one jump host was in ``jump_*`` fields."""
    saved=secret.get('jumps')
    if saved is None:saved=[{k:secret.get('jump_'+k,'') for k in SECRET_FIELDS}]
    return [{k:saved[i].get(k,'') if i<len(saved) else '' for k in SECRET_FIELDS} for i in range(count)]


def jump_label(level,total):
    """How a message names a jump host: numbered from this machine, unless there is only one."""
    return '跳板机' if total<=1 else f'第 {level} 级跳板机'


class ConnectError(ValueError):
    """An SSH hop did not let us in. ``hop``: 'jump' or 'device'; ``reason``: 'unreachable', 'timeout',
    'no_ssh', 'auth', 'key', 'fingerprint' or 'forbidden'.

    Through several jump hosts (issue #15) ``level`` says which jump host it was, counted from this
    machine (1 is the first); it is None for the device. ``total`` is the number of jump hosts on the
    route: with more than one the message names the level, and the hop before it where that hop is the
    one that could not get through."""
    MESSAGES={('jump','unreachable'):'连不上{jump}；请核对{jump}的地址、端口和网络',
              ('jump','no_ssh'):'{jump}的这个地址和端口没有应答 SSH；请核对{jump}的地址和端口',
              ('jump','timeout'):'{jump}应答超时：可能是地址或端口不通，也可能只是网络慢；请核对后重试',
              ('device','timeout'):'设备应答超时：可能是地址或端口不通，也可能只是网络慢；请核对后重试',
              ('device','no_ssh'):'这个地址和端口没有应答 SSH；请核对设备的地址和端口',
              ('jump','auth'):'{jump}拒绝登录：SSH 认证失败；请核对{jump}的用户名和密码或密钥',
              ('jump','fingerprint'):'{jump}的主机指纹与已确认的不一致；请重新读取并核对指纹',
              ('jump','key'):'{jump}：无法解析 SSH 私钥或解密口令不正确',
              ('device','unreachable'):'SSH 连接超时或设备不可达；请核对地址、端口和网络',
              ('device','key'):'无法解析 SSH 私钥或解密口令不正确',
              ('device','forbidden'):'{via}不允许转发连接（它的 SSH 服务关闭了 TCP 转发）；请让管理员允许转发，或换一台跳板机',
              ('jump','forbidden'):'{via}不允许转发连接（它的 SSH 服务关闭了 TCP 转发），到不了{jump}；请让管理员允许转发，或换一台跳板机',
              ('device','auth'):'设备拒绝登录：SSH 认证失败；请核对用户名和密码或密钥',
              ('device','fingerprint'):'设备的主机指纹与已确认的不一致；设备可能重装过系统，或这个地址现在是另一台机器，请重新读取并核对指纹'}
    # Through a jump host the same failure of the next hop needs different advice: ``via`` is the hop before it.
    VIA_JUMP={('device','unreachable'):'{via}连不上目标机；请核对目标地址，并确认目标机已开机、和{via}在同一网络',
              ('device','no_ssh'):'{via}能连到目标地址，但那里没有应答 SSH；请核对目标机的地址和端口',
              ('device','timeout'):'目标机经{via}应答超时：可能是目标地址不通，也可能只是网络慢；请核对后重试',
              ('jump','unreachable'):'{via}连不上{jump}；请核对{jump}的地址，并确认它已开机、{via}能访问它',
              ('jump','no_ssh'):'{via}能连到{jump}的地址，但那里没有应答 SSH；请核对{jump}的地址和端口',
              ('jump','timeout'):'{jump}经{via}应答超时：可能是它的地址不通，也可能只是网络慢；请核对后重试'}
    FORWARDING_PROHIBITED=1     # SSH channel-open failure code: "administratively prohibited"
    # Issue #39: a refused login says which login it was (``auth``). The form can be on the agent without
    # the user having chosen it (pasting an ssh command sets it); "check the password" then points nowhere.
    REFUSED={'password':'{who}拒绝登录：SSH 认证失败，{who}不接受这个密码；请核对{whose}用户名和密码',
             'key':'{who}拒绝登录：SSH 认证失败，{who}不接受这把私钥；请核对{whose}用户名和私钥',
             'agent':'{who}拒绝登录：SSH 认证失败。这次用的是“本机 SSH 密钥”（SSH Agent 里的密钥，和 ~/.ssh 里不带口令的'
                     '默认密钥文件），{who}都不接受，没有用密码；平时在终端里要输入密码才能登录的话，'
                     '请把{whose}认证方式改为“密码”并填写密码'}
    def __init__(self,hop,reason,via_jump=False,level=None,total=1,auth=None):
        self.hop,self.reason=hop,reason
        self.level=(level or 1) if hop=='jump' else None
        before=total if hop=='device' else self.level-1       # the jump host this hop is reached through
        text=(self.VIA_JUMP if via_jump else {}).get((hop,reason)) or self.MESSAGES[(hop,reason)]
        if reason=='auth' and auth in self.REFUSED:
            who=jump_label(self.level,total) if hop=='jump' else '设备'
            text=self.REFUSED[auth].format(who=who,whose=who+'的' if hop=='jump' else '')
        super().__init__(text.format(jump=jump_label(self.level,total),via=jump_label(before,total)))


class _KeyMismatch(Exception):pass


def _timed_out(exc):
    text=str(exc).lower()
    return isinstance(exc,TimeoutError) or 'timeout' in text or 'timed out' in text


def private_key(secret):
    import paramiko
    for cls in (paramiko.Ed25519Key,paramiko.ECDSAKey,paramiko.RSAKey):
        try:return cls.from_private_key(io.StringIO(secret.get('private_key','')),password=secret.get('passphrase') or None)
        except (ValueError,paramiko.SSHException):continue
    raise ValueError('无法解析 SSH 私钥或解密口令不正确')


def _usable_key_file(path):
    """Whether ``path`` holds a private key that can be used as it is: readable, of a kind we know, no passphrase."""
    import paramiko
    for cls in (paramiko.Ed25519Key,paramiko.ECDSAKey,paramiko.RSAKey):
        try:cls.from_private_key_file(path);return True
        except (OSError,ValueError,paramiko.SSHException):continue      # the wrong kind, locked, damaged, unreadable
    return False


def default_key_files():
    """The key files of this machine that ``ssh`` offers without being told to. One that needs a passphrase
    is passed over (nothing here asks for it), and so is one that cannot be read: a file that is of no use
    must not stand in the way of the agent's keys or of the next file."""
    folder=os.path.join(KEY_HOME or os.path.expanduser('~'),'.ssh')
    return [path for path in (os.path.join(folder,name) for name in DEFAULT_KEY_FILES) if os.path.isfile(path) and _usable_key_file(path)]


def open_client(endpoint,auth,secret,pinned,hop,sock=None,via_jump=False,**where):
    """Authenticated client for one hop. The host key must equal the fingerprint the user confirmed.
    ``where``: the ``level`` and ``total`` of ConnectError, for a route with several jump hosts."""
    import paramiko
    host,port,user=target(endpoint)
    class PinnedKey(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self,client,hostname,key):
            if fingerprint(key)!=pinned:raise _KeyMismatch()
    client=paramiko.SSHClient();client.set_missing_host_key_policy(PinnedKey())
    kwargs=dict(hostname=host,port=port,username=user,timeout=TCP_TIMEOUT if sock is None else HANDSHAKE_TIMEOUT,
                banner_timeout=HANDSHAKE_TIMEOUT,auth_timeout=AUTH_TIMEOUT,allow_agent=auth=='agent',look_for_keys=False,sock=sock)
    if auth=='password':kwargs['password']=secret.get('password','')
    elif auth=='agent':kwargs['key_filename']=default_key_files() or None
    elif auth=='key':
        try:kwargs['pkey']=private_key(secret)
        except ValueError:raise ConnectError(hop,'key',**where) from None
    started=time.monotonic()
    try:
        try:client.connect(**kwargs)
        except paramiko.AuthenticationException as exc:
            if auth!='password' or not _asked_for_password(client,user,kwargs['password'],exc):raise
        return client
    except _KeyMismatch:reason='fingerprint'
    except (OSError,EOFError,paramiko.SSHException) as exc:
        # A host that answers too slowly is neither a wrong password nor a wrong address. paramiko does not
        # always say "timeout" when it gives up waiting (which of its timers fires first varies), so
        # anything short of an explicit refusal that took the whole handshake limit counts as one.
        refused=(isinstance(exc,paramiko.AuthenticationException) or 'authentication' in str(exc).lower()) and not _timed_out(exc)
        if refused:reason='auth'
        elif _timed_out(exc) or time.monotonic()-started>=HANDSHAKE_TIMEOUT:reason='timeout'
        # Found while checking issue #24 against a real robot: paramiko ends the key exchange at the limit it
        # was given for dialling, with an error that does not say so. For the hop dialled directly that is
        # TCP_TIMEOUT, less than the handshake limit above: a call that used it up was late, not misaddressed.
        # As above, the time is that of the whole call: any failure but a refusal that comes this late reads
        # as a timeout, and the message for a timeout allows for a wrong address too.
        elif time.monotonic()-started>=kwargs['timeout']:reason='timeout'
        else:reason='unreachable'
    client.close();raise ConnectError(hop,reason,via_jump,auth=auth,**where) from None


class Route:
    """The jump hosts a session runs through, logged in to one after the other: what ``ssh -J a,b,c`` does.
    Each hop is reached through a channel of the hop before it and pinned to the fingerprint the user
    confirmed. A hop that does not let us in closes the hops before it and raises ConnectError with its level.

    ``jumps``: the hops to log in to, first hop first, each with ``auth`` and ``fingerprint``; ``secrets``:
    their logins in the same order. ``total``: the number of jump hosts of the whole route when ``jumps``
    is only its beginning (reading fingerprints goes one hop further at each step)."""
    def __init__(self,jumps,secrets,total=None):
        if len(jumps)!=len(secrets):raise ValueError('跳板机和登录信息的数量不一致')     # never skip a hop for want of its login
        self.clients=[];self.total=total or len(jumps);self.started=time.monotonic()
        try:
            for level,(jump,secret) in enumerate(zip(jumps,secrets),1):
                self._in_time('jump',level)
                sock=self.tunnel(jump,'jump',level) if self.clients else None
                self.clients.append(open_client(jump,jump['auth'],secret,jump['fingerprint'],'jump',sock,sock is not None,level=level,total=self.total))
        except Exception:
            self.close();raise

    def _in_time(self,hop,level=None):
        """Give up before the next hop when the hops so far used up ROUTE_TIMEOUT: reported as that hop's timeout."""
        if time.monotonic()-self.started<=ROUTE_TIMEOUT:return
        self.close();raise ConnectError(hop,'timeout',bool(level and level>1) or hop=='device',level=level,total=self.total)

    def tunnel(self,endpoint,hop='device',level=None):
        """A channel from the last hop to ``endpoint``: the next jump host (``hop='jump'`` and its level)
        or the device. Closes every hop on failure."""
        import paramiko
        host,port,_=target(endpoint)
        self._in_time(hop,level)
        try:return self.clients[-1].get_transport().open_channel('direct-tcpip',(host,port),('127.0.0.1',0),timeout=CHANNEL_TIMEOUT)
        except (OSError,EOFError,AttributeError,paramiko.SSHException) as exc:
            self.close()
            prohibited=isinstance(exc,paramiko.ChannelException) and exc.code==ConnectError.FORWARDING_PROHIBITED
            reason='forbidden' if prohibited else 'timeout' if _timed_out(exc) else 'unreachable'
            raise ConnectError(hop,reason,True,level=level,total=self.total) from None

    def close(self):
        """Close the hops, the last one first. One that fails to close does not keep the others open."""
        clients,self.clients=self.clients,[]
        for client in reversed(clients):
            try:client.close()
            except Exception:continue     # a session that is already broken has nothing left to close


def _asked_for_password(client,user,password,refusal):
    """Log in by answering the host's own password question, after it refused the plain password method
    (``refusal``). True when that let us in; raises what the host answered when it did not.

    Issue #39: a host can offer both methods and accept the password only when it asks for it itself
    ("keyboard-interactive", what PAM uses). ``ssh`` tries that first, so the same password logged in from
    a terminal and was refused here. One more try on the same connection, and only when it can help:
    paramiko has already answered the question itself when the plain method was not offered at all, a
    host that was too slow has refused nothing, and a host that does not ask is not asked (a second
    refusal of the same wrong password would count twice against the account)."""
    import paramiko
    if isinstance(refusal,paramiko.BadAuthenticationType) or _timed_out(refusal):return False
    transport=client.get_transport()
    if transport is None or not transport.is_active():return False
    # The refusal did not say which methods the host has (paramiko drops the list): the "none" method
    # asks for it, and sshd does not count that as a failed login.
    try:transport.auth_none(user)
    except paramiko.BadAuthenticationType as offered:
        if 'keyboard-interactive' not in offered.allowed_types:return False
    # The password goes to the first set of questions only, and only where the answer stays hidden: a
    # question shown on screen is a one-time code, and what a host asks after the password (a second
    # factor, a new password for an expired one) is not ours to answer. Those get nothing, and the
    # host refuses the login.
    rounds=[]
    def answers(title,instructions,prompts):
        rounds.append(len(prompts))
        return [password if len(rounds)==1 and not echoed else '' for _,echoed in prompts]
    transport.auth_interactive(user,answers)
    return transport.is_authenticated()


def credentials(p,prefix='',label=''):
    """The SSH login of a request: (auth, secret). ``prefix`` selects the jump host's fields."""
    auth=p.get(prefix+'auth')
    if auth not in ('password','key','agent'):raise ValueError(label+'SSH 认证方式无效')
    secret={k:p.get(prefix+k,'') for k in ('password','private_key','passphrase')}
    if any(not isinstance(v,str) or len(v)>30000 for v in secret.values()):raise ValueError(label+'SSH 凭据格式无效')
    if auth=='password' and not secret['password']:raise ValueError('请输入'+label+'SSH 密码')
    if auth=='key' and not secret['private_key']:raise ValueError('请输入'+label+'SSH 私钥')
    return auth,secret


def request_command(channel,command,timeout):
    """Ask the host to run ``command`` on an open session channel. paramiko waits for the answer to this
    request without any time limit, so the channel is closed when none came after ``timeout`` seconds:
    that ends the wait, and TimeoutError is raised. With no time left nothing is asked."""
    if timeout<=0:raise TimeoutError('no time left to ask the host to run a command')
    expired,returned=threading.Event(),threading.Event()
    def give_up():
        expired.set();channel.close()
        # exec_command clears the channel's event just before it waits on it, so a close that landed a
        # moment earlier is forgotten: keep signalling until the call has returned.
        while not returned.wait(.05):channel.event.set()
    watchdog=threading.Timer(timeout,give_up);watchdog.daemon=True;watchdog.start()
    try:channel.exec_command(command)
    except Exception:
        if not expired.is_set():raise              # whatever is raised after the limit is the limit's doing
    finally:returned.set();watchdog.cancel()
    if expired.is_set():raise TimeoutError('the host did not answer the request to run a command')


def resolve_command(name):return 'ssh -G -- '+name       # prints ssh's effective configuration; connects to nothing


def _output_of(client,command):
    """(stdout text, failed) of one short command, within CHANNEL_TIMEOUT overall however the host behaves.
    Output that reaches RESOLVE_OUTPUT_LIMIT counts as failed: part of an answer is not an answer."""
    deadline=time.monotonic()+CHANNEL_TIMEOUT
    channel=client.get_transport().open_session(timeout=CHANNEL_TIMEOUT)
    try:
        request_command(channel,command,deadline-time.monotonic());output=bytearray()
        while len(output)<RESOLVE_OUTPUT_LIMIT:
            # Read to the end of the output: the exit status may arrive before the last of it.
            channel.settimeout(max(deadline-time.monotonic(),0));data=channel.recv(8192)
            if not data:break
            output.extend(data)
        complete=len(output)<RESOLVE_OUTPUT_LIMIT and channel.status_event.wait(max(deadline-time.monotonic(),0))
        return output[:RESOLVE_OUTPUT_LIMIT].decode('utf-8','replace'),not complete or channel.recv_exit_status()!=0
    finally:channel.close()


def jump_spec(text):
    """One entry of a ProxyJump list as ``ssh -G`` prints it: ``[user@]host[:port]``, a numeric address in
    brackets, or an ssh:// URI. User and port may be left to the ssh config of the host ('' / None).
    It comes from a jump host, so it is checked like typed input."""
    spec=text.strip()
    if spec.lower().startswith('ssh://'):spec=spec[len('ssh://'):].split('/')[0]
    user,_,rest=spec.rpartition('@')
    bracketed=re.fullmatch(r'\[([^\]]+)\](?::(.*))?',rest)
    if bracketed:host,port=bracketed.group(1),bracketed.group(2)
    elif rest.count(':')==1:host,port=rest.split(':')
    else:host,port=rest,None
    if port is not None and not re.fullmatch(r'[0-9]{1,5}',port):raise ValueError('SSH 端口无效')
    return dict(zip(('host','port','username'),named_target({'host':host,'port':int(port) if port else None,'username':user})))


def _proxy_jumps(settings,name,where):
    """The jump hosts that a name's ssh config puts in front of it (its ProxyJump), first hop first."""
    value=settings.get('proxyjump','none')
    if value.lower()!='none':
        try:return [jump_spec(spec) for spec in value.split(',')]
        except ValueError as exc:raise ValueError(f'{where}的 SSH 配置里，“{name}”的 ProxyJump 无效：{exc}') from None
    if settings.get('proxycommand','none').lower()!='none':
        raise ValueError(f'“{name}”在{where}上配置了 ProxyCommand，这里不能照着执行；请改用 ProxyJump，或把中间的跳板机逐级填写')
    return []


def resolve_on_jump(client,p,where='跳板机'):
    """Where ``ssh <name>`` would go from a jump host (``client``; ``where`` names it in messages): its
    ssh config decides, aliases included. Returns the request with the real host, port and user filled
    in, and the jump hosts that config puts in front of the name (its ProxyJump; issue #15). With
    ``p['plain']`` the route to the name was given on the command line: its config's proxy does not count."""
    import paramiko
    name,port,user=named_target(p)
    try:text,failed=_output_of(client,resolve_command(name))
    except (OSError,EOFError,AttributeError,paramiko.SSHException):     # AttributeError: the session is already gone
        raise ValueError(f'没能在{where}上解析“{name}”；请重试，或直接填写它的地址') from None
    settings={}
    for line in text.splitlines():
        # ssh -G prints each setting once, and a login script prints before the command runs, so the last
        # value of a setting is ssh's. A line printed after ssh's output would count if it reads as a
        # setting; what was resolved is shown to the user next to the fingerprint, and checked like typed input.
        key,_,value=line.strip().partition(' ');settings[key.lower()]=value.strip()
    if failed or not settings.get('hostname'):raise ValueError(f'{where}上的 ssh 没能解析“{name}”（ssh -G 没有给出结果）；请直接填写它的地址')
    proxies=[] if p.get('plain') else _proxy_jumps(settings,name,where)
    try:port=port or int(settings.get('port') or 22)
    except ValueError:raise ValueError(f'{where}的 SSH 配置里，“{name}”的端口无效') from None
    resolved={k:v for k,v in p.items() if k not in ('resolve_on','plain')}
    return {**resolved,'host':settings['hostname'],'port':port,'username':user or settings.get('user',''),'alias':name},proxies


def validate_roots(roots):
    if not isinstance(roots,list) or not 1<=len(roots)<=12:raise ValueError('请指定 1–12 个允许调查的机器人配置目录')
    valid=[]
    for root in roots:
        if not isinstance(root,str) or not root.startswith('/') or '\x00' in root:raise ValueError('配置目录必须为绝对路径')
        path=PurePosixPath(root)
        if '..' in path.parts or len(path.parts)<3 or SENSITIVE.search(root) or str(path).startswith(('/proc/','/sys/','/dev/')):
            raise ValueError('配置目录范围过大或包含敏感位置')
        valid.append(str(path))
    return valid


def command_request(args):
    """Validate shape, not shell safety. Every arbitrary command needs approval."""
    command=args.get('command');purpose=args.get('purpose');timeout=args.get('timeout_seconds',20)
    if not isinstance(command,str) or not command.strip() or len(command)>12000 or '\x00' in command:
        raise ValueError('SSH 命令必须为 1–12000 字符的文本')
    if not isinstance(purpose,str) or not purpose.strip() or len(purpose)>1000:
        raise ValueError('请说明这条命令要确认什么信息')
    if isinstance(timeout,bool) or not isinstance(timeout,int) or not 1<=timeout<=60:
        raise ValueError('命令超时须为 1–60 秒')
    return {'command':command,'purpose':purpose,'timeout_seconds':timeout}


def secret_values(secret):
    """The saved logins of a connection as plain values: what must never show in anything read from a device."""
    values=[]
    for value in secret.values():
        if isinstance(value,str) and value:values.append(value)
        elif isinstance(value,list):                      # issue #15: the logins of the jump hosts, one per hop
            for hop in value:
                if isinstance(hop,dict):values.extend(secret_values(hop))
    return values


class SSHDevice:
    def __init__(self,connection,secret):
        self.roots=list(connection['read_roots']);self.stop_event=None
        self.secrets=secret_values(secret)
        self.fingerprint=connection['fingerprint']     # issue #12: the machine this session was opened for
        jumps=jumps_of(connection);self.jump=None;sock=None
        if jumps:
            # Every hop is pinned to the fingerprint the user confirmed; the device session runs inside the last tunnel.
            # ``jump`` holds all of them (issue #15) and closes them together.
            self.jump=Route(jumps,jump_secrets(secret,len(jumps)))
            sock=self.jump.tunnel(connection)
        try:self.client=open_client(connection,connection['auth'],secret,connection['fingerprint'],'device',sock,bool(jumps),total=len(jumps))
        except Exception:
            if self.jump:self.jump.close()
            raise

    def probe(self,name):
        if name not in PROBES:raise ValueError('不允许的调查项')
        return {'probe':name,'label':PROBES[name][0],**self.execute(PROBES[name][1],18)}

    def clean(self,text):
        for value in self.secrets:text=text.replace(value,'[已隐藏连接凭据]')
        return redact(text)

    def execute(self,command,timeout=20,redact=True):
        """Only product probes or an individually approved command may call this."""
        clean=self.clean if redact else str
        channel=self.client.get_transport().open_session(timeout=CHANNEL_TIMEOUT)
        try:
            channel.settimeout(2);deadline=min(time.monotonic()+timeout,getattr(self,'deadline',float('inf')))
            output=bytearray();error=bytearray();limited=False;unanswered=False
            try:request_command(channel,command,deadline-time.monotonic())
            except TimeoutError:unanswered=True;deadline=0     # reported like a command that did not finish in time
            while time.monotonic()<deadline:
                if self.stop_event and self.stop_event.is_set():break
                for ready,read,buffer in [(channel.recv_ready,channel.recv,output),(channel.recv_stderr_ready,channel.recv_stderr,error)]:
                    if ready():
                        data=read(8192)
                        room=max(0,48000-len(buffer));buffer.extend(data[:room])
                        if len(data)>room:limited=True
                if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():break
                if limited:break
                time.sleep(.02)
            timed_out=unanswered or not channel.exit_status_ready()    # the closed channel of an unanswered request reads as exited
            code=channel.recv_exit_status() if not timed_out else None
            return {'stdout':clean(output.decode('utf-8','replace')),
                    'stderr':clean(error.decode('utf-8','replace')),'exit_code':code,'truncated':limited,'timed_out':timed_out,
                    'cancelled':bool(self.stop_event and self.stop_event.is_set())}
        finally:channel.close()

    def config(self,path,listing=False,offset=0):
        if not isinstance(path,str) or not path.startswith('/') or '\x00' in path or len(path)>1000 or '..' in PurePosixPath(path).parts or SENSITIVE.search(path):
            raise ValueError('配置路径无效或属于敏感文件')
        if isinstance(offset,bool) or not isinstance(offset,int) or not 0<=offset<=20_000_000:raise ValueError('读取偏移无效')
        sftp=self.client.open_sftp()
        try:
            sftp.get_channel().settimeout(8)
            canonical=sftp.normalize(path)
            if SENSITIVE.search(canonical) or not any(canonical==root or canonical.startswith(root+'/') for root in self.roots):
                raise ValueError('配置路径或符号链接超出授权目录')
            if listing:
                if offset>10000:raise ValueError('目录分页最多读取 10000 项')
                from itertools import islice
                entries=[x for x in islice(sftp.listdir_iter(canonical),offset,offset+201)]
                return {'path':canonical,'entries':[{'name':x.filename,'size':x.st_size,'mode':x.st_mode} for x in entries[:200] if not SENSITIVE.search(canonical+'/'+x.filename)],
                        'offset':offset,'next_offset':offset+200 if len(entries)>200 else None,'truncated':len(entries)>200}
            info=sftp.stat(canonical)
            if not stat.S_ISREG(info.st_mode):raise ValueError('只允许读取普通文本文件，不能读取设备或管道')
            with sftp.open(canonical,'rb') as f:
                f.seek(offset);data=f.read(48001)
            if b'\0' in data:raise ValueError('该文件为二进制数据')
            return {'path':canonical,'text':self.clean(data[:48000].decode('utf-8','replace')),'offset':offset,
                    'next_offset':offset+48000 if len(data)>48000 else None,'truncated':len(data)>48000}
        except OSError:raise ValueError('配置路径不可读或不存在') from None
        finally:sftp.close()

    def grant_root(self,path):
        root=validate_roots([path])[0]
        sftp=self.client.open_sftp()
        try:
            sftp.get_channel().settimeout(8)
            canonical=sftp.normalize(root)
            if canonical!=root:raise ValueError('目录是链接或别名，请针对实际路径重新申请：'+canonical)
            if not stat.S_ISDIR(sftp.stat(root).st_mode):raise ValueError('申请的路径不是目录')
        finally:sftp.close()
        if root not in self.roots:self.roots.append(root)
        return root

    def close(self):
        try:self.client.close()
        finally:
            if self.jump:self.jump.close()     # whatever closing the device session did, no hop stays connected
