import codecs
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import termios
import time
from datetime import datetime


QA_CONNECTION = {"hostname": "10.124.0.202", "port": "6611", "proxyjump": "enlacesfo3"}
QA_JUMP = {"hostname": "143.110.158.101", "port": "6611"}
LOCAL_HOSTS = [f"{env}.{app}.local" for env in ("dev", "qa") for app in ("redgps", "reportes", "partners")]
APP_REPOSITORIES = {"redgps": "plataformas", "partners": "plataformas", "reportes": "plataformas", "atomic": "plataformas", "commons": "consola"}
LOCAL_TCP_PORTS = {80: "web", 8001: "web", 18080: "web", 18081: "dev_web", 18082: "qa_web"}


def parse_port_listeners(text):
    listeners = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 5 or fields[0] != "LISTEN":
            continue
        address, separator, port = fields[3].rpartition(":")
        if not separator or not port.isdigit() or int(port) not in LOCAL_TCP_PORTS:
            continue
        port = int(port)
        address = address.strip("[]")
        if LOCAL_TCP_PORTS[port] == "web" and ("v6only:1" in fields or (":" in address and address != "::" and not address.startswith("::ffff:"))):
            continue
        inode = re.search(r"\bino:(\d+)", line)
        cgroup = re.search(r"\bcgroup:(\S+)", line)
        listeners.append({
            "port": port, "address": address, "endpoint": fields[3],
            "processes": [(name, int(pid)) for name, pid in re.findall(r'\("([^"\n]+)",pid=(\d+)', line)],
            "inode": inode[1] if inode else "", "cgroup": cgroup[1] if cgroup else "",
        })
    return listeners


def published_tcp_ports(text):
    ports = set()
    for match in re.finditer(r":(\d+)(?:-(\d+))?->\d+(?:-\d+)?/tcp\b", text):
        first, last = int(match[1]), int(match[2] or match[1])
        ports.update(port for port in LOCAL_TCP_PORTS if first <= port <= last)
    return ports


@contextmanager
def preserve_terminal():
    terminal = None
    settings = None
    try:
        terminal = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
        settings = termios.tcgetattr(terminal)
    except (OSError, termios.error):
        pass
    try:
        yield
    finally:
        if terminal is not None:
            try:
                if settings is not None:
                    termios.tcsetattr(terminal, termios.TCSANOW, settings)
            except (OSError, termios.error):
                pass
            finally:
                os.close(terminal)


def run_setup_command(cmd, *, cwd, timeout, input_text=None, on_output=None, on_wait=None, isolated=False, progress_interval=15):
    started = time.monotonic()
    next_report = started + progress_interval
    offsets = [0, 0]
    decoders = [codecs.getincrementaldecoder("utf-8")(errors="replace") for _ in offsets]

    def publish(output, final=False):
        if on_output is not None:
            for index, content in enumerate(output):
                content = content or b""
                text = decoders[index].decode(content[offsets[index]:], final=final)
                offsets[index] = len(content)
                if text:
                    on_output(text)

    with preserve_terminal():
        try:
            process = subprocess.Popen(
                list(cmd), cwd=cwd, stdin=subprocess.PIPE if input_text is not None else None,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=isolated,
                env={**os.environ, "BUILDKIT_PROGRESS": "plain", "COMPOSE_ANSI": "never", "COMPOSE_PROGRESS": "plain", "PYTHONUNBUFFERED": "1"},
            )
        except FileNotFoundError:
            return subprocess.CompletedProcess(list(cmd), 127, "", "command not found")

        def stop():
            def send(sig):
                try:
                    if isolated:
                        os.killpg(process.pid, sig)
                    else:
                        process.send_signal(sig)
                except ProcessLookupError:
                    pass
            send(signal.SIGTERM)
            try:
                output = process.communicate(timeout=2)
            except subprocess.TimeoutExpired as error:
                output = (error.output, error.stderr)
            finally:
                send(signal.SIGKILL)
            try:
                return process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                return output

        pending_input = input_text.encode() if input_text is not None else None
        try:
            while True:
                remaining = timeout - (time.monotonic() - started)
                if remaining <= 0:
                    output = stop()
                    publish(output, final=True)
                    reason = f"Tiempo limite agotado tras {timeout} s."
                    return subprocess.CompletedProcess(list(cmd), 124, (output[0] or b"").decode(errors="replace"), (output[1] or b"").decode(errors="replace") + "\n" + reason)
                try:
                    output = process.communicate(input=pending_input, timeout=min(0.25 if on_output else progress_interval, remaining))
                    publish(output, final=True)
                    return subprocess.CompletedProcess(list(cmd), process.returncode, *(content.decode(errors="replace") for content in output))
                except subprocess.TimeoutExpired as error:
                    pending_input = None
                    publish((error.output, error.stderr))
                    now = time.monotonic()
                    if on_wait is not None and now >= next_report:
                        on_wait(int(now - started))
                        next_report = now + progress_interval
        except BaseException:
            stop()
            raise


def ssh_profile(config, alias):
    command = ["ssh", "-F", str(config) if config.exists() else os.devnull, "-G", alias]
    result = subprocess.run(command, capture_output=True, text=True, timeout=15, check=True)
    values = {}
    for line in result.stdout.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            values.setdefault(parts[0], []).append(parts[1])
    return values


def profile_connection(profile):
    keys = {"hostname", "port", "user", "identityfile", "identitiesonly", "proxyjump", "proxycommand", "hostkeyalias", "hostkeyalgorithms", "pubkeyacceptedalgorithms", "userknownhostsfile"}
    return {key: values for key, values in profile.items() if key in keys and values != ["none"]}


def ssh_directive(line):
    parts = re.split(r"[=\s]+", line.strip(), maxsplit=1)
    if not parts or parts[0].startswith("#"):
        return "", []
    return parts[0].lower(), shlex.split(parts[1], comments=True) if len(parts) > 1 else []


def has_ssh_alias(text, alias):
    return any(key == "host" and alias.lower() in [value.lower() for value in values] for key, values in map(ssh_directive, text.splitlines()))


def prepend_ssh_host(text, alias, values, extra_lines=""):
    lines = text.splitlines(keepends=True)
    remaining = []
    skip = False
    for line in lines:
        key, patterns = ssh_directive(line)
        if key in {"host", "match"}:
            skip = False
        if key == "host" and alias.lower() in [value.lower() for value in patterns]:
            patterns = [value for value in patterns if value.lower() != alias.lower()]
            if not patterns:
                skip = True
                continue
            line = "Host " + " ".join(patterns) + "\n"
        if not skip:
            remaining.append(line)
    block = [f"Host {alias}\n"]
    labels = {"hostname": "HostName", "identityfile": "IdentityFile", "proxyjump": "ProxyJump"}
    for key, entries in values.items():
        for value in entries if isinstance(entries, list) else [entries]:
            value = str(value)
            if "\n" in value or "\r" in value:
                raise ValueError("Una opción SSH contiene saltos de línea.")
            if key == "identityfile":
                value = '"' + value.replace('"', '\\"') + '"'
            block.append(f"    {labels.get(key, key)} {value}\n")
    return "".join(block) + extra_lines + "\nHost *\n" + "".join(remaining)


def ssh_host_extras(text, alias, managed):
    output = []
    active = False
    for line in text.splitlines(keepends=True):
        key, values = ssh_directive(line)
        if key in {"host", "match"}:
            active = key == "host" and alias.lower() in [value.lower() for value in values]
        elif active and key not in managed:
            output.append(line)
    return "".join(output)


def migrate_qa_config(text, old_profile, target, jump, user, identities, jump_access=None):
    old_host = old_profile.get("hostname", ["qa"])[0]
    old_port = old_profile.get("port", ["22"])[0]
    migrated = old_host != "qa" and (old_host, old_port) != (target["hostname"], target["port"])
    aliases = []
    if migrated:
        if has_ssh_alias(text, "qa-anterior"):
            alias = "qa-anterior-2"
            number = 2
            while has_ssh_alias(text, alias):
                number += 1
                alias = f"qa-anterior-{number}"
            text = re.sub(r"(?im)^(\s*Host\s+)([^\r\n]+)", lambda match: match[1] + " ".join(alias if value.lower() == "qa-anterior" else value for value in match[2].split()), text)
            aliases.append(alias)
        connection = profile_connection(old_profile)
        text = prepend_ssh_host(text, "qa-anterior", connection, ssh_host_extras(text, "qa", connection))
        aliases.append("qa-anterior")
    access = {"user": user}
    if identities:
        access["identityfile"] = identities
    compatibility = {"hostkeyalgorithms": "+ssh-rsa", "pubkeyacceptedalgorithms": "+ssh-rsa", "stricthostkeychecking": "accept-new"}
    if target.get("proxyjump") == "enlacesfo3":
        text = prepend_ssh_host(text, "enlacesfo3", {**jump, **(jump_access or access), **compatibility})
    text = prepend_ssh_host(text, "qa", {**target, **access, **compatibility})
    return text, aliases


def save_ssh_config(config, text):
    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    backup = None
    if config.exists():
        backup = config.with_name(f"config.redgps-{datetime.now():%Y%m%d-%H%M%S-%f}.bak")
        shutil.copy2(config, backup)
        backup.chmod(0o600)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=config.parent, delete=False) as temporary:
        path = Path(temporary.name)
        temporary.write(text)
    try:
        subprocess.run(["ssh", "-F", str(path), "-G", "qa"], capture_output=True, check=True)
        path.chmod(0o600)
        path.replace(config)
    finally:
        path.unlink(missing_ok=True)
    return backup


def missing_hosts(text):
    found = set()
    conflicts = set()
    for line in text.splitlines():
        fields = line.split("#", 1)[0].split()
        if fields and fields[0] == "127.0.0.1":
            found.update(fields[1:])
        elif fields:
            conflicts.update(set(fields[1:]) & set(LOCAL_HOSTS))
    return [host for host in LOCAL_HOSTS if host not in found or host in conflicts]


def repair_hosts(text):
    lines = []
    for line in text.splitlines(keepends=True):
        active, separator, comment = line.partition("#")
        fields = active.split()
        if fields and fields[0] != "127.0.0.1" and set(fields[1:]) & set(LOCAL_HOSTS):
            remaining = [name for name in fields[1:] if name not in LOCAL_HOSTS]
            line = (fields[0] + " " + " ".join(remaining) if remaining else "")
            if separator:
                line += " #" + comment.rstrip("\n")
            line += "\n"
        lines.append(line)
    content = "".join(lines)
    missing = missing_hosts(content)
    if missing:
        content = content.rstrip("\n") + "\n\n# REDGPS Docker local\n" + "".join(f"127.0.0.1 {host}\n" for host in missing)
    return content
