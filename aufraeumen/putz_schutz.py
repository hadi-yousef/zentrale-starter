"""Schutz für Projekte, die als MCP-Werkzeuge eingerichtet sind."""
import json
import os
import re
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python 3.9 und 3.10
    tomllib = None


# Der Ersatzleser braucht nur die lokalen MCP-Tabellen und deren Pfadfelder.
_TOML_TOKEN = re.compile(
    r'''"""(?:\\[\s\S]|"(?!"")|[^"\\])*?"""|'''
    + r"'''[\s\S]*?'''|"
    + r'''"(?:\\.|[^"\\\n])*"|'[^'\n]*'|#[^\n]*|\n|[A-Za-z0-9_-]+|[^\s#]'''
)


def _schluessel(token):
    if not token or len(token) % 2 == 0 or any(t != "." for t in token[1::2]):
        raise ValueError("TOML-Schlüssel erwartet")
    return [_toml_text(t) for t in token[::2]]


def _toml_text(t):
    if t.startswith(("'", '"')):
        if t.startswith("'"):
            return t[3:-3].lstrip("\n") if t.startswith("'''") else t[1:-1]
        if t.startswith('"""'):
            innen = re.sub(r"\\[ \t]*\n\s*", "", t[3:-3].lstrip("\n"))
            t = '"' + innen.replace("\n", r"\n").replace("\t", r"\t") + '"'
        # TOML kennt neben den JSON-Escapes auch achtstellige Unicode-Escapes.
        t = re.sub(r'\\\\|\\U([0-9a-fA-F]{8})',
                   lambda m: json.dumps(chr(int(m[1], 16)))[1:-1] if m[1] else m[0], t)
        return json.loads(t)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", t):
        raise ValueError("Ungültiger TOML-Schlüssel")
    return t


def _toml_zeilen(text):
    zeile, offen = [], []
    for t in _TOML_TOKEN.findall(text):
        if t.startswith("#"):
            continue
        if t == "\n":
            if not offen and zeile:
                yield zeile
                zeile = []
            continue
        if t in ("[", "{"):
            offen.append("]" if t == "[" else "}")
        elif t in ("]", "}"):
            if not offen or offen.pop() != t:
                raise ValueError("Ungültige TOML-Klammer")
        zeile.append(t)
    if offen:
        raise ValueError("Offene TOML-Klammer")
    if zeile:
        yield zeile


def _toml_werte(token):
    if not token or len(token) % 2 == 0:
        raise ValueError("TOML-Text erwartet")
    if any(t != "," for t in token[1::2]) or any(t[0] not in "'\"" for t in token[::2]):
        raise ValueError("TOML-Text erwartet")
    return [_toml_text(t) for t in token[::2]]


def _codex_mcp_alt(text):
    """Liest die benötigten MCP-Felder auf Python vor 3.11."""
    tabelle, server = [], {}
    for z in _toml_zeilen(text):
        if z[0] == "[":
            tabelle = [] if z[1] == "[" else _schluessel(z[1:-1])
            continue
        if "=" not in z:
            raise ValueError("TOML-Zuweisung erwartet")
        i = z.index("=")
        pfad = tabelle + _schluessel(z[:i])
        if len(pfad) < 3 or pfad[0] != "mcp_servers":
            continue
        werte = z[i + 1:]
        s = server.setdefault(pfad[1], {})
        feld = pfad[2:]
        if feld in (["command"], ["cwd"]):
            s[feld[0]], = _toml_werte(werte)
        elif feld == ["args"] and werte[:1] == ["["] and werte[-1:] == ["]"]:
            eintraege = werte[1:-1]
            if eintraege[-1:] == [","]:
                eintraege.pop()
            s["args"] = _toml_werte(eintraege) if eintraege else []
        elif feld == ["args"]:
            raise ValueError("TOML-Liste erwartet")
        elif feld[:1] == ["env"]:
            env = s.setdefault("env", {})
            if len(feld) == 2:
                env[feld[1]], = _toml_werte(werte)
            elif feld == ["env"] and werte[:1] == ["{"] and werte[-1:] == ["}"]:
                eintrag = []
                for t in werte[1:-1] + [","]:
                    if t == "," and eintrag:
                        i = eintrag.index("=")
                        name, = _schluessel(eintrag[:i])
                        env[name], = _toml_werte(eintrag[i + 1:])
                        eintrag = []
                    else:
                        eintrag.append(t)
            else:
                raise ValueError("TOML-Umgebung erwartet")
    return {"mcp_servers": server}


def _objekt(wert):
    if not isinstance(wert, dict):
        raise ValueError("Objekt erwartet")
    return wert


def _pfad(wert, basis, heim, *, arbeitsordner=False):
    if not isinstance(wert, str):
        raise ValueError("Pfad als Text erwartet")
    wert = wert.strip().strip("\"'")
    if wert.startswith("--") and "=" in wert:
        wert = wert.partition("=")[2].strip("\"'")
    if not wert or wert.startswith("-") or "://" in wert or "\0" in wert:
        return None
    if wert == "~" or wert.startswith(("~/", "~\\") if os.name == "nt" else ("~/",)):
        return Path(os.path.abspath(heim / wert[2:]))
    pfad = Path(wert)
    if not pfad.is_absolute():
        pfad = basis / pfad
        if not arbeitsordner and not any(t in wert for t in (("/", "\\") if os.name == "nt" else ("/",))) and not pfad.exists():
            return None
    # Path vergleicht unter Windows unabhängig von Großschreibung und Art des Schrägstrichs.
    return Path(os.path.abspath(pfad))


def _server_pfade(server, basis, heim):
    for serverdaten in _objekt(server).values():
        s = _objekt(serverdaten)
        cwd = _pfad(s.get("cwd", ""), basis, heim, arbeitsordner=True)
        args = s.get("args", [])
        if not isinstance(args, list):
            raise ValueError("MCP-Argumentliste erwartet")
        env = _objekt(s.get("env", {}))
        werte = [s.get("command", ""), *args, *env.values()]
        suchpfad = next((v for k, v in env.items() if k.upper() == "PATH"), "")
        if isinstance(suchpfad, str):
            werte.extend(suchpfad.split(os.pathsep))
        for wert in werte:
            pfad = _pfad(wert, cwd or basis, heim)
            if pfad is not None:
                yield pfad
        if cwd is not None:
            yield cwd


def konfigurationspfade(datei, heim, meldungen):
    """Liest nur MCP-Pfade. Meldungen enthalten keine Inhalte aus der Konfiguration."""
    try:
        text = datei.read_text(encoding="utf-8-sig")
        if datei.suffix == ".toml":
            config = tomllib.loads(text) if tomllib else _codex_mcp_alt(text)
            return list(_server_pfade(config.get("mcp_servers", {}), heim, heim))
        config = _objekt(json.loads(text))
        basis = datei.parent
        pfade = list(_server_pfade(config.get("mcpServers", {}), basis, heim))
        if datei.name == ".claude.json":
            for projekt, eintrag in _objekt(config.get("projects", {})).items():
                basis = Path(os.path.abspath(heim / projekt))
                pfade.extend(_server_pfade(_objekt(eintrag).get("mcpServers", {}), basis, heim))
        return pfade
    except FileNotFoundError:
        meldungen.append(f"{datei}: fehlt")
    except (OSError, ValueError):
        meldungen.append(f"{datei}: ungültig oder nicht lesbar")
    return []
