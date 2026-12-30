"""Recorrência de eventos: gravar os campos, a trava do dia âncora e
expandir as ocorrências num intervalo.

Fonte única pros dois lugares que gravam recorrência: o form de Eventos
(routes/events.py) e o prazo de lista (routes/tasks.py, _apply_deadline).
"""
from datetime import date, timedelta

from routes.common import parse_date


RECURRENCE_FIELDS = ('recurrence_type', 'recurrence_end', 'recurrence_interval',
                     'recurrence_weekdays', 'recurrence_monthdays')


def apply_recurrence(event, data):
    """Copia pro evento só os campos de recorrência presentes em data."""
    if 'recurrence_enabled' in data:
        event.recurrence_enabled = bool(data['recurrence_enabled'])
    if 'recurrence_type' in data:
        event.recurrence_type = data['recurrence_type'] or None
    if 'recurrence_end' in data:
        event.recurrence_end = parse_date(data['recurrence_end'])
    if 'recurrence_interval' in data:
        event.recurrence_interval = int(data['recurrence_interval']) if data['recurrence_interval'] else None
    if 'recurrence_weekdays' in data:
        weekdays = data['recurrence_weekdays'] or []
        event.recurrence_weekdays = ','.join(str(int(w)) for w in weekdays) if weekdays else None
    if 'recurrence_monthdays' in data:
        monthdays = data['recurrence_monthdays'] or []
        event.recurrence_monthdays = ','.join(str(int(d)) for d in monthdays) if monthdays else None


def enforce_anchor(event):
    """Regra do form valendo também no back: o dia de date_start sempre faz
    parte da recorrência semanal/mensal; com duração > 1 dia, só ele."""
    # Trava de consistência (mesma regra decidida pro form): numa recorrência
    # semanal/mensal, o dia da semana/mês de date_start SEMPRE faz parte do
    # conjunto marcado — nunca dá pra criar uma regra cujo próprio dia de
    # início não dispara. E com Duração ativa (>1 dia), um único anchor por
    # regra (o do date_start) — múltiplos anchors + duração multi-dia geram
    # blocos sobrepostos entre si (ex: anchor de segunda com duração 3 dias
    # colide com o anchor de quarta, que também cobre a quarta-feira).
    if event.recurrence_enabled and event.recurrence_type == 'weekdays':
        anchor_weekday = event.date_start.weekday()
        if event.duration_days and event.duration_days > 1:
            event.recurrence_weekdays = str(anchor_weekday)
        else:
            weekdays = set(int(x) for x in (event.recurrence_weekdays or '').split(',') if x != '')
            weekdays.add(anchor_weekday)
            event.recurrence_weekdays = ','.join(str(w) for w in sorted(weekdays))
    if event.recurrence_enabled and event.recurrence_type == 'monthday':
        anchor_day = event.date_start.day
        if event.duration_days and event.duration_days > 1:
            event.recurrence_monthdays = str(anchor_day)
        else:
            monthdays = set(int(x) for x in (event.recurrence_monthdays or '').split(',') if x != '')
            monthdays.add(anchor_day)
            event.recurrence_monthdays = ','.join(str(d) for d in sorted(monthdays))


def _find_interval_anchors(event, search_start, search_end):
    step = event.recurrence_interval or 1
    if search_start <= event.date_start:
        cur = event.date_start
    else:
        days_since = (search_start - event.date_start).days
        steps_needed = -(-days_since // step)  # ceil division
        cur = event.date_start + timedelta(days=steps_needed * step)
    anchors = []
    while cur <= search_end:
        anchors.append(cur)
        cur += timedelta(days=step)
    return anchors


def _find_weekday_anchors(event, search_start, search_end):
    weekdays = set(int(x) for x in (event.recurrence_weekdays or '').split(',') if x != '')
    anchors = []
    cur = search_start
    while cur <= search_end:
        # date.weekday(): 0=segunda...6=domingo — mesma convenção do model.
        if cur.weekday() in weekdays:
            anchors.append(cur)
        cur += timedelta(days=1)
    return anchors


def _find_monthday_anchors(event, search_start, search_end):
    days = set(int(x) for x in (event.recurrence_monthdays or '').split(',') if x != '')
    anchors = []
    y, m = search_start.year, search_start.month
    while date(y, m, 1) <= search_end:
        for day in days:
            try:
                occ = date(y, m, day)
                if search_start <= occ <= search_end:
                    anchors.append(occ)
            except ValueError:
                pass  # mês sem esse dia (ex: 31 em abril) — sem ocorrência
        m += 1
        if m > 12:
            m = 1
            y += 1
    return sorted(anchors)


def _find_yearday_anchors(event, search_start, search_end):
    month, day = event.date_start.month, event.date_start.day
    anchors = []
    for y in range(search_start.year, search_end.year + 1):
        try:
            occ = date(y, month, day)
            if search_start <= occ <= search_end:
                anchors.append(occ)
        except ValueError:
            pass  # 29 de fevereiro em ano não bissexto
    return anchors


_ANCHOR_FINDERS = {
    'interval': _find_interval_anchors,
    'weekdays': _find_weekday_anchors,
    'monthday': _find_monthday_anchors,
    'yearday':  _find_yearday_anchors,
}


def _expand_occurrences(event, range_start, range_end):
    """Datas (date) em que `event` ocorre dentro de [range_start, range_end].

    Uma linha de Event = uma REGRA (não uma ocorrência por linha) — isso
    aqui expande a regra em datas de verdade pro intervalo pedido. Cada
    "anchor" (dia em que a regra dispara) por sua vez se expande em
    `duration_days` dias consecutivos (faixa diária com o mesmo horário
    em cada um, não um bloco contínuo sem interrupção entre os dias).
    """
    duration = event.duration_days or 1

    if not event.recurrence_enabled:
        span_start = event.date_start
        span_end = span_start + timedelta(days=duration - 1)
        lo, hi = max(range_start, span_start), min(range_end, span_end)
        if lo > hi:
            return []
        return [lo + timedelta(days=i) for i in range((hi - lo).days + 1)]

    end_limit = range_end
    if event.recurrence_end and event.recurrence_end < end_limit:
        end_limit = event.recurrence_end
    if event.date_start > end_limit:
        return []

    # anchors podem cair até (duration-1) dias antes do início do range
    # pedido e ainda assim ter dias dentro dele (ex: anchor 2 dias antes,
    # duration 5 -> ainda cobre 3 dias dentro do range).
    search_start = max(event.date_start, range_start - timedelta(days=duration - 1))
    search_end = end_limit
    if search_start > search_end:
        return []

    finder = _ANCHOR_FINDERS.get(event.recurrence_type)
    anchors = finder(event, search_start, search_end) if finder else []

    occurrences = set()
    for anchor in anchors:
        for i in range(duration):
            d = anchor + timedelta(days=i)
            if range_start <= d <= range_end:
                occurrences.add(d)
    return sorted(occurrences)


def occurrence_ends(event, range_start, range_end):
    """Último dia de cada ocorrência (âncora + duração - 1) que cai dentro de
    [range_start, range_end]. Diferente de expand_occurrences, ocorrências
    coladas (ex: diária) continuam separadas: cada uma tem o seu fim."""
    duration = event.duration_days or 1
    if not event.recurrence_enabled:
        end = event.date_start + timedelta(days=duration - 1)
        return [end] if range_start <= end <= range_end else []
    search_start = max(event.date_start, range_start - timedelta(days=duration - 1))
    search_end = range_end
    if event.recurrence_end and event.recurrence_end < search_end:
        search_end = event.recurrence_end
    if search_start > search_end:
        return []
    finder = _ANCHOR_FINDERS.get(event.recurrence_type)
    anchors = finder(event, search_start, search_end) if finder else []
    ends = {a + timedelta(days=duration - 1) for a in anchors}
    return sorted(e for e in ends if range_start <= e <= range_end)


# nome público
expand_occurrences = _expand_occurrences
