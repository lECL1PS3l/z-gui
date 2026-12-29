from __future__ import annotations

import re
from pathlib import Path

VAR_RE = re.compile(r"%([^%\s]+)%")
WINWS_RE = re.compile(r"winws2?\.exe", re.IGNORECASE)

YT_WS_MODES: dict[str, tuple[str, str]] = {
    "disabled": ("", ""),
    "ws-fake": (
        "--lua-desync=fake:blob=gz:tcp_seq=-10000:tcp_ack=-66000:ip_id=zero:repeats=5 "
        "--lua-desync=multidisorder:pos=1,midsld:ip_id=zero",
        "--blob=gz:0x00000000",
    ),
    "ws-disorder": (
        "--lua-desync=multidisorder:pos=1,midsld-1:ip_id=zero",
        "",
    ),
    "ws-disorder2": (
        "--lua-desync=multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero",
        "",
    ),
}


class BatParseError(ValueError):
    pass


def split_windows_args(text: str) -> list[str]:
    result: list[str] = []
    index = 0
    length = len(text)
    while True:
        while index < length and text[index] in " \t":
            index += 1
        if index >= length:
            break
        current: list[str] = []
        quoted = False
        while index < length:
            char = text[index]
            if char == "\\":
                start = index
                while index < length and text[index] == "\\":
                    index += 1
                count = index - start
                if index < length and text[index] == '"':
                    current.append("\\" * (count // 2))
                    if count % 2:
                        current.append('"')
                        index += 1
                    else:
                        quoted = not quoted
                        index += 1
                else:
                    current.append("\\" * count)
            elif char == '"':
                quoted = not quoted
                index += 1
            elif not quoted and char in " \t":
                break
            else:
                current.append(char)
                index += 1
        result.append("".join(current))
    return result


def _skipped(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if stripped.startswith("::"):
        return True
    lowered = stripped.lower()
    return lowered.startswith("rem ") or lowered == "rem"


def logical_lines(text: str) -> list[str]:
    result: list[str] = []
    buffer = ""
    pending = False
    for raw in text.splitlines():
        line = raw.rstrip()
        if pending:
            if not line.strip():
                continue
            buffer += line
        else:
            if _skipped(line):
                continue
            buffer = line
        stripped = buffer.rstrip()
        if stripped.endswith("^"):
            buffer = stripped[:-1]
            pending = True
            continue
        pending = False
        full = buffer
        buffer = ""
        if not _skipped(full):
            result.append(full)
    if buffer.strip():
        result.append(buffer)
    return result


def substitute(text: str, variables: dict[str, str]) -> str:
    lookup = {key.upper(): value for key, value in variables.items()}

    def replace(match: re.Match[str]) -> str:
        key = match.group(1).upper()
        return lookup.get(key, "")

    return VAR_RE.sub(replace, text)


def youtube_ws_vars(base_dir: Path) -> tuple[str, str]:
    root = Path(base_dir)
    mode = "ws-disorder"
    path = root / "utils" / "youtube_ws.enabled"
    try:
        for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            line = raw.strip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip().lower() == "mode":
                mode = value.strip().lower()
    except OSError:
        pass
    if mode not in YT_WS_MODES:
        mode = "disabled"
    actions, extra = YT_WS_MODES[mode]
    if mode == "disabled":
        return "", ""
    lua = root / "lua"
    options = (
        "--wf-tcp-empty=1 --ipcache-hostname=1 "
        f'--lua-init=@"{lua / "wssize-compensate.lua"}" '
        f'--lua-init=@"{lua / "wssize-retry.lua"}"'
    )
    if extra:
        options += " " + extra
    profile = (
        "--name=GooglevideoWS --filter-tcp=443 --hostlist-domains=googlevideo.com "
        "--payload=all --in-range=-s1 --lua-desync=wssize_first_retry "
        "--lua-desync=wssize_compensate --in-range=x --lua-desync=wssize:wsize=1:scale=1 "
        f"--payload=tls_client_hello {actions} --new"
    )
    return options, profile


def extract_argv(
    text: str,
    base_dir: Path,
    bin_dir: Path,
    lists_dir: Path,
    game_tcp: str,
    game_udp: str,
) -> list[str]:
    base = str(base_dir)
    if not base.endswith("\\"):
        base += "\\"
    bindir = str(bin_dir)
    if not bindir.endswith("\\"):
        bindir += "\\"
    lists = str(lists_dir)
    if not lists.endswith("\\"):
        lists += "\\"
    lua = str(Path(base_dir) / "lua")
    if not lua.endswith("\\"):
        lua += "\\"
    game = game_tcp if game_tcp != "12" else game_udp
    yt_options, yt_profile = youtube_ws_vars(base_dir)
    variables = {
        "~dp0": base,
        "BIN": bindir,
        "LISTS": lists,
        "LUA": lua,
        "GameFilterTCP": game_tcp,
        "GameFilterUDP": game_udp,
        "GameFilter": game,
        "YoutubeWSOptions": yt_options,
        "YoutubeWSProfile": yt_profile,
    }
    for line in logical_lines(text):
        match = WINWS_RE.search(line)
        if not match:
            continue
        rest = line[match.end():]
        if rest.startswith('"'):
            rest = rest[1:]
        rest = substitute(rest, variables)
        argv = split_windows_args(rest)
        if not argv:
            raise BatParseError("пустая команда запуска")
        return argv
    raise BatParseError("в файле нет запуска winws.exe")


def parse_file(
    path: Path,
    game_tcp: str = "12",
    game_udp: str = "12",
) -> list[str]:
    text = Path(path).read_text(encoding="utf-8-sig")
    base = Path(path).resolve().parent
    return extract_argv(
        text,
        base_dir=base,
        bin_dir=base / "bin",
        lists_dir=base / "lists",
        game_tcp=game_tcp,
        game_udp=game_udp,
    )
