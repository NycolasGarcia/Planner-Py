"""Reinício de lista com prazo recorrente: modelo "entrega" (2026-12-23).

O período vigente vai do dia seguinte ao prazo anterior até o fim do dia do
prazo atual; à meia-noite seguinte vira pro próximo prazo.
"""
import unittest
from datetime import date

from tests import support  # noqa: F401  (banco de teste antes do app)
from models.event import Event
from routes.tasks import _period_start, _recurring_bounds

FRI = date(2026, 12, 25)   # sexta


def weekly_friday(**kw):
    # toda sexta, começando numa sexta anterior
    return Event(id=None, name='semanal', date_start=date(2026, 11, 6), recurrence_enabled=True,
                 recurrence_type='weekdays', recurrence_weekdays='4', **kw)


def is_done(event, last_check, today):
    start = _period_start(event, today)
    return start is None or last_check >= start


class WeeklyDeadline(unittest.TestCase):
    def test_done_before_deadline_counts_on_deadline_day(self):
        # feito na quinta 24: na sexta 25 (dia do prazo) continua feito
        ev = weekly_friday()
        self.assertTrue(is_done(ev, date(2026, 12, 24), today=FRI))

    def test_resets_the_day_after_the_deadline(self):
        # sábado 26: virou pro prazo de 01/01/27, o feito na quinta não vale mais
        ev = weekly_friday()
        self.assertFalse(is_done(ev, date(2026, 12, 24), today=date(2026, 12, 26)))
        self.assertTrue(is_done(ev, date(2026, 12, 26), today=date(2026, 12, 26)))

    def test_period_runs_saturday_to_friday(self):
        ev = weekly_friday()
        self.assertEqual(_period_start(ev, FRI), date(2026, 12, 19))
        self.assertEqual(_period_start(ev, date(2026, 12, 30)), date(2026, 12, 26))
        self.assertEqual(_recurring_bounds(ev, date(2026, 12, 26))[2], date(2027, 1, 1))


class DailyDeadline(unittest.TestCase):
    def test_period_is_the_day(self):
        ev = Event(id=None, name='diária', date_start=date(2026, 12, 1), recurrence_enabled=True,
                   recurrence_type='interval', recurrence_interval=1)
        self.assertEqual(_period_start(ev, FRI), FRI)
        self.assertFalse(is_done(ev, date(2026, 12, 24), today=FRI))
        self.assertTrue(is_done(ev, FRI, today=FRI))


class EdgeCases(unittest.TestCase):
    def test_multiday_deadline_ends_on_last_day(self):
        # bloco sex-dom: tudo até domingo conta pro mesmo prazo, sem zerar no sábado
        ev = weekly_friday(duration_days=3)
        self.assertTrue(is_done(ev, date(2026, 12, 25), today=date(2026, 12, 27)))
        self.assertFalse(is_done(ev, date(2026, 12, 27), today=date(2026, 12, 28)))

    def test_before_first_deadline_never_resets(self):
        ev = weekly_friday()
        self.assertIsNone(_period_start(ev, date(2026, 11, 2)))

    def test_ended_series_stays_in_last_period(self):
        ev = weekly_friday(recurrence_end=date(2026, 12, 25))
        # depois do último prazo (25/12) não reinicia: o que valeu pra ele fica
        self.assertTrue(is_done(ev, date(2026, 12, 24), today=date(2027, 1, 10)))


if __name__ == '__main__':
    unittest.main()
