import logging
import threading
from datetime import datetime, timedelta, timezone

from flask import Blueprint, render_template, request, jsonify

from db.database import SessionLocal
from models.focus_timer import FocusTimer
from routes.settings import get_settings_dict
from routes.common import json_body

focus_bp = Blueprint('focus', __name__)
log = logging.getLogger(__name__)

# Pomodoro: 3 linhas fixas (models/focus_timer.py), uma ativa por vez.
# Tudo que a tela mostra sai de "duração - tempo desde iniciado_em"; o
# banco só é escrito ao iniciar/pausar/retomar/reiniciar/avançar.
# Ciclo fixo (o desenho de /focus): trabalho, curto, trabalho, longo
REPETICOES = 2

FASES = {
    'trabalho': {'rotulo': 'Trabalho',       'chave': 'foco.tempo_trabalho', 'padrao': 25, 'icone': 'bi-laptop'},
    'curto':    {'rotulo': 'Descanso curto', 'chave': 'foco.descanso_curto', 'padrao': 5,  'icone': 'bi-cup-hot'},
    'longo':    {'rotulo': 'Descanso longo', 'chave': 'foco.descanso_longo', 'padrao': 15, 'icone': 'bi-book-half'},
}


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _int_setting(settings, key, default, lo, hi):
    try:
        return max(lo, min(hi, int(str(settings.get(key, '')).strip())))
    except ValueError:
        return default


def _duracao_s(settings, tipo):
    f = FASES[tipo]
    return _int_setting(settings, f['chave'], f['padrao'], 1, 240) * 60


def _proxima(tipo, ciclos, repeticoes):
    if tipo != 'trabalho':
        return 'trabalho'
    # este trabalho, ao terminar, vira o (ciclos + 1)-ésimo do ciclo
    return 'longo' if (ciclos + 1) % repeticoes == 0 else 'curto'


def _rows(db):
    rows = {r.tipo: r for r in db.query(FocusTimer).all()}
    ativo = next((r for r in rows.values() if r.ativo), rows['trabalho'])
    return rows, ativo


def _state(db, settings=None):
    settings = settings or get_settings_dict()
    rows, ativo = _rows(db)
    duracao = _duracao_s(settings, ativo.tipo)
    if ativo.iniciado_em is None:
        status, restante = 'pronto', duracao
    else:
        ref = ativo.pausado_em or _now()
        restante = max(0, duracao - int((ref - ativo.iniciado_em).total_seconds()))
        status = 'pausado' if ativo.pausado_em else ('terminado' if restante <= 0 else 'rodando')
    repeticoes = REPETICOES
    ciclos = rows['trabalho'].ciclos or 0
    proxima = _proxima(ativo.tipo, ciclos, repeticoes)
    termina_em = None
    if ativo.iniciado_em is not None:
        fim = ativo.iniciado_em + timedelta(seconds=duracao)
        termina_em = int(fim.replace(tzinfo=timezone.utc).timestamp() * 1000)
    return {
        'fase': ativo.tipo, 'rotulo': FASES[ativo.tipo]['rotulo'], 'icone': FASES[ativo.tipo]['icone'],
        'status': status,            # pronto | rodando | pausado | terminado
        'duracao_s': duracao,
        'restante_s': restante,      # o cliente conta a partir daqui (sem depender do relógio dele)
        'termina_em': termina_em,    # epoch ms, só pra mostrar "terminou às"
        'proxima': proxima, 'proxima_rotulo': FASES[proxima]['rotulo'],
        'proxima_duracao_s': _duracao_s(settings, proxima),
        'ciclos': ciclos, 'repeticoes': repeticoes,
        'fases': {k: {'rotulo': v['rotulo'], 'icone': v['icone'], 'duracao_s': _duracao_s(settings, k)} for k, v in FASES.items()},
        'widget': settings.get('customizacao.widgets', 'true') == 'true',
    }


def focus_state():
    with SessionLocal() as db:
        return _state(db)


# ---------- Notificação do fim da fase ----------
# Quem avisa é o Python (o processo fica vivo com a janela minimizada; o
# JS de uma página escondida é freado pelo navegador). Um único Timer,
# refeito a cada mudança de estado; ao disparar ele confere o banco de novo
# (a duração pode ter mudado em Settings no meio).
_timer = None
_timer_lock = threading.Lock()
_scheduled_boot = False


def _reschedule(state):
    global _timer
    with _timer_lock:
        if _timer:
            _timer.cancel()
            _timer = None
        if state['status'] == 'rodando':
            _timer = threading.Timer(state['restante_s'] + 0.5, _on_timer)
            _timer.daemon = True
            _timer.start()


def _on_timer():
    settings = get_settings_dict()
    with SessionLocal() as db:
        state = _state(db, settings)
    if state['status'] == 'rodando':          # duração aumentou no meio
        _reschedule(state)
        return
    if state['status'] != 'terminado' or settings.get('foco.notificacoes', 'true') != 'true':
        return
    _notify(f"{state['rotulo']} terminou",
            f"Próximo: {state['proxima_rotulo']} ({state['proxima_duracao_s'] // 60} min). Abra o Foco pra começar.",
            settings.get('foco.alarmes', 'true') == 'true')


def _notify(title, message, sound):
    # desktop-notifier: toast nativo no Windows, D-Bus no Linux, macOS.
    # Se faltar (ou o SO recusar), o timer segue funcionando só sem aviso.
    try:
        from desktop_notifier import DesktopNotifierSync, DEFAULT_SOUND
        DesktopNotifierSync(app_name='Planner Py').send(
            title=title, message=message, sound=DEFAULT_SOUND if sound else None)
    except Exception:
        log.exception('notificação do Foco falhou')


@focus_bp.before_app_request
def _schedule_on_boot():
    # App reaberto com uma fase rodando: re-agenda o aviso na 1ª request
    global _scheduled_boot
    if not _scheduled_boot:
        _scheduled_boot = True
        try:
            _reschedule(focus_state())
        except Exception:
            log.exception('agendamento do Foco no boot falhou')


@focus_bp.app_context_processor
def _inject_focus():
    # base.html embute isto como window.__focus: o anel da barra lateral
    # já nasce com o tempo certo, sem esperar um fetch a cada navegação.
    try:
        return {'focus_state': focus_state()}
    except Exception:
        return {}


# ---------- Página + API ----------
@focus_bp.route('/focus')
def focus():
    return render_template('focus.html', active_page='focus')


@focus_bp.route('/api/focus', methods=['GET'])
def get_focus():
    state = focus_state()
    _reschedule(state)
    return jsonify(state)


def _avancar(rows, ativo, iniciar):
    proxima = _proxima(ativo.tipo, rows['trabalho'].ciclos or 0, REPETICOES)
    if ativo.tipo == 'trabalho':
        rows['trabalho'].ciclos = (rows['trabalho'].ciclos or 0) + 1
    elif ativo.tipo == 'longo':
        rows['trabalho'].ciclos = 0
    ativo.ativo, ativo.iniciado_em, ativo.pausado_em = False, None, None
    nxt = rows[proxima]
    nxt.ativo, nxt.iniciado_em, nxt.pausado_em = True, (_now() if iniciar else None), None


@focus_bp.route('/api/focus/<acao>', methods=['POST'])
def focus_action(acao):
    with SessionLocal() as db:
        rows, ativo = _rows(db)
        status = _state(db)['status']
        now = _now()
        if acao == 'iniciar':
            # um botão só: começa, retoma, ou (fase terminada) começa a próxima
            if status == 'pronto':
                ativo.iniciado_em = now
            elif status == 'pausado':
                ativo.iniciado_em += now - ativo.pausado_em
                ativo.pausado_em = None
            elif status == 'terminado':
                _avancar(rows, ativo, iniciar=True)
        elif acao == 'pausar':
            if status == 'rodando':
                ativo.pausado_em = now
        elif acao == 'reiniciar':
            ativo.iniciado_em, ativo.pausado_em = None, None
        elif acao == 'pular':
            _avancar(rows, ativo, iniciar=False)
        elif acao == 'fase':
            tipo = (json_body()).get('fase')
            if tipo not in FASES:
                return jsonify({'error': 'fase inválida'}), 422
            if tipo != ativo.tipo:
                ativo.ativo, ativo.iniciado_em, ativo.pausado_em = False, None, None
                rows[tipo].ativo, rows[tipo].iniciado_em, rows[tipo].pausado_em = True, None, None
        elif acao == 'zerar':
            # recomeça o ciclo inteiro: trabalho pronto, contagem zerada
            for r in rows.values():
                r.ativo, r.iniciado_em, r.pausado_em = r.tipo == 'trabalho', None, None
            rows['trabalho'].ciclos = 0
        else:
            return jsonify({'error': 'ação desconhecida'}), 404
        db.commit()
        state = _state(db)
    _reschedule(state)
    return jsonify(state)
