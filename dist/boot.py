#!/usr/bin/env python3
"""Lançador de um clique: cria a venv no Python fixado em .python-version
(recriando se a existente for de outra versão), instala as dependências (se a
última instalação não terminou ou o requirements.txt mudou) e abre o app —
sem terminal visível.

Pode ser aberto com qualquer Python 3: ele procura o 3.14 sozinho (py
launcher no Windows, python3.14 no PATH no Linux).

Uso pretendido no Windows: um atalho apontando pro pythonw.exe (do
sistema, na primeira vez) chamando este arquivo. pythonw.exe não tem
console nenhum — nem esse script nem o app que ele abre em seguida
mostram janela preta.

Se algo falhar (sem internet pra instalar dependências, por exemplo), o
erro cai em bootup.log ao lado deste arquivo — sem console, não tem outro
jeito de saber o que deu errado.
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

# Este arquivo mora em dist/ — a pasta real do projeto (venv, app.py,
# requirements.txt) é um nível acima.
BASE_DIR = Path(__file__).resolve().parent.parent
VENV_DIR = BASE_DIR / "venv"
LOG_FILE = Path(__file__).resolve().parent / "bootup.log"
REQUIREMENTS = BASE_DIR / "requirements.txt"
# Gravado só depois de um pip install que terminou bem: se faltar (instalação
# interrompida) ou o requirements.txt mudar (dependência nova), instala de novo.
STAMP_FILE = VENV_DIR / ".requirements.sha256"
PYTHON_VERSION_FILE = BASE_DIR / ".python-version"
IS_WINDOWS = os.name == "nt"
# sem janela preta piscando a cada subprocesso quando aberto pelo pythonw
_NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if IS_WINDOWS else {}


def _venv_python(pythonw=False):
    if IS_WINDOWS:
        name = "pythonw.exe" if pythonw else "python.exe"
        return VENV_DIR / "Scripts" / name
    return VENV_DIR / "bin" / "python"


def _log(message):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(message + "\n")


def _requirements_hash():
    return hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()


def _wanted_version():
    """(3, 14) lido de .python-version: fonte única da versão do Python."""
    text = PYTHON_VERSION_FILE.read_text(encoding="utf-8").strip()
    major, minor = text.split(".")[:2]
    return int(major), int(minor)


def _version_of(python):
    """(major, minor) de um executável Python, ou None se não rodar."""
    try:
        out = subprocess.run(
            [str(python), "-c", "import sys; print(*sys.version_info[:2])"],
            capture_output=True, text=True, timeout=30, **_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    parts = out.stdout.split()
    return (int(parts[0]), int(parts[1])) if out.returncode == 0 and len(parts) == 2 else None


def _find_python(wanted):
    """Caminho de um Python na versão pedida, ou None."""
    tag = f"{wanted[0]}.{wanted[1]}"
    candidates = []
    if tuple(sys.version_info[:2]) == wanted:
        candidates.append(sys.executable)
    if IS_WINDOWS:
        # py launcher (vem com o instalador do python.org) e o local padrão
        try:
            out = subprocess.run(
                ["py", f"-{tag}", "-c", "import sys; print(sys.executable)"],
                capture_output=True, text=True, timeout=30, **_NO_WINDOW,
            )
            if out.returncode == 0:
                candidates.append(out.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.append(Path(local) / "Programs" / "Python" / f"Python{wanted[0]}{wanted[1]}" / "python.exe")
    else:
        candidates.append(shutil.which(f"python{tag}"))
    for c in candidates:
        if c and Path(c).exists() and _version_of(c) == wanted:
            return str(c)
    return None


def _venv_version():
    """(major, minor) da venv atual pelo pyvenv.cfg, ou None se não existir."""
    cfg = VENV_DIR / "pyvenv.cfg"
    if not cfg.exists() or not _venv_python().exists():
        return None
    m = re.search(r"^version(?:_info)?\s*=\s*(\d+)\.(\d+)", cfg.read_text(encoding="utf-8"), re.M)
    return (int(m.group(1)), int(m.group(2))) if m else None


def ensure_venv():
    wanted = _wanted_version()
    current = _venv_version()
    if current != wanted:
        python = _find_python(wanted)
        if not python:
            raise RuntimeError(
                f"Python {wanted[0]}.{wanted[1]} não encontrado. Instale pelo python.org "
                f"(Windows) ou pelo gerenciador de pacotes (Linux) e abra o boot de novo."
            )
        if current:
            _log(f"Venv em Python {current[0]}.{current[1]}: recriando no {wanted[0]}.{wanted[1]}...")
        else:
            _log(f"Criando ambiente virtual (Python {wanted[0]}.{wanted[1]})...")
        # --clear: zera uma venv antiga (de outra versão) no mesmo lugar;
        # o carimbo some junto, então as dependências são reinstaladas.
        subprocess.run(
            [python, "-m", "venv", "--clear", str(VENV_DIR)],
            check=True,
            cwd=BASE_DIR,
            **_NO_WINDOW,
        )
    req_hash = _requirements_hash()
    if STAMP_FILE.exists() and STAMP_FILE.read_text(encoding="utf-8").strip() == req_hash:
        return
    _log("Instalando dependências (requirements.txt)...")
    subprocess.run(
        [str(_venv_python()), "-m", "pip", "install", "--disable-pip-version-check",
         "-r", str(REQUIREMENTS)],
        check=True,
        cwd=BASE_DIR,
        **_NO_WINDOW,
    )
    STAMP_FILE.write_text(req_hash, encoding="utf-8")
    _log("Ambiente pronto.")


def launch_app():
    # pythonw.exe (Windows) não tem console de propósito — evita ter que
    # mexer com creationflags/CREATE_NO_WINDOW. No Linux não existe
    # equivalente (não precisa: o binário normal já não abre console
    # nenhum, isso é só um problema de terminal do Windows).
    python = _venv_python(pythonw=True) if IS_WINDOWS else _venv_python()
    kwargs = {"cwd": BASE_DIR}
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([str(python), str(BASE_DIR / "app.py")], **kwargs)


if __name__ == "__main__":
    try:
        ensure_venv()
        launch_app()
    except Exception:
        _log("ERRO:\n" + traceback.format_exc())
