import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
from datetime import datetime


QA_CONNECTION = {"hostname": "10.124.0.202", "port": "6611", "proxyjump": "enlacesfo3"}
QA_JUMP = {"hostname": "143.110.158.101", "port": "6611"}
LOCAL_HOSTS = [f"{env}.{app}.local" for env in ("dev", "qa") for app in ("redgps", "reportes", "partners")]
APP_REPOSITORIES = {"redgps": "plataformas", "partners": "plataformas", "reportes": "plataformas", "atomic": "plataformas", "commons": "consola"}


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
