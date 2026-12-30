import unittest
from datetime import date

from tests import support  # noqa: F401  (banco de teste antes do app)
from models.event import Event
from services.recurrence import apply_recurrence, enforce_anchor, expand_occurrences


def ev(**kw):
    kw.setdefault('name', 'e')
    kw.setdefault('recurrence_enabled', False)
    return Event(**kw)


class ExpandOccurrences(unittest.TestCase):
    def test_single_event_with_duration(self):
        e = ev(date_start=date(2026, 12, 20), duration_days=3)
        self.assertEqual(expand_occurrences(e, date(2026, 12, 21), date(2026, 12, 31)),
                         [date(2026, 12, 21), date(2026, 12, 22)])

    def test_outside_range_is_empty(self):
        e = ev(date_start=date(2026, 12, 20))
        self.assertEqual(expand_occurrences(e, date(2027, 1, 1), date(2027, 1, 31)), [])

    def test_interval(self):
        e = ev(date_start=date(2026, 12, 1), recurrence_enabled=True,
               recurrence_type='interval', recurrence_interval=3)
        self.assertEqual(expand_occurrences(e, date(2026, 12, 1), date(2026, 12, 10)),
                         [date(2026, 12, 1), date(2026, 12, 4), date(2026, 12, 7), date(2026, 12, 10)])

    def test_weekdays_and_end(self):
        # 2026-12-21 é segunda (0); seg + qua, até 2026-12-30
        e = ev(date_start=date(2026, 12, 21), recurrence_enabled=True, recurrence_type='weekdays',
               recurrence_weekdays='0,2', recurrence_end=date(2026, 12, 30))
        self.assertEqual(expand_occurrences(e, date(2026, 12, 1), date(2027, 1, 31)),
                         [date(2026, 12, 21), date(2026, 12, 23), date(2026, 12, 28), date(2026, 12, 30)])

    def test_monthday_skips_short_months(self):
        e = ev(date_start=date(2027, 1, 31), recurrence_enabled=True,
               recurrence_type='monthday', recurrence_monthdays='31')
        got = expand_occurrences(e, date(2027, 1, 1), date(2027, 4, 30))
        self.assertIn(date(2027, 1, 31), got)
        self.assertIn(date(2027, 3, 31), got)
        self.assertFalse(any(d.month in (2, 4) for d in got))

    def test_anchor_before_range_still_covers_days(self):
        # âncora 2 dias antes do intervalo, duração 4: ainda cobre 2 dias dentro
        e = ev(date_start=date(2026, 12, 1), duration_days=4, recurrence_enabled=True,
               recurrence_type='interval', recurrence_interval=30)
        self.assertEqual(expand_occurrences(e, date(2026, 12, 3), date(2026, 12, 10)),
                         [date(2026, 12, 3), date(2026, 12, 4)])


class EnforceAnchor(unittest.TestCase):
    def test_start_weekday_always_included(self):
        e = ev(date_start=date(2026, 12, 21), recurrence_enabled=True, recurrence_type='weekdays',
               recurrence_weekdays='2,4')
        enforce_anchor(e)
        self.assertEqual(e.recurrence_weekdays, '0,2,4')

    def test_multiday_duration_keeps_single_anchor(self):
        e = ev(date_start=date(2026, 12, 21), duration_days=3, recurrence_enabled=True,
               recurrence_type='monthday', recurrence_monthdays='5,10')
        enforce_anchor(e)
        self.assertEqual(e.recurrence_monthdays, '21')

    def test_apply_recurrence_only_touches_given_fields(self):
        e = ev(date_start=date(2026, 12, 21), recurrence_type='interval', recurrence_interval=2)
        apply_recurrence(e, {'recurrence_enabled': True, 'recurrence_weekdays': [1, 3]})
        self.assertTrue(e.recurrence_enabled)
        self.assertEqual(e.recurrence_weekdays, '1,3')
        self.assertEqual(e.recurrence_interval, 2)


if __name__ == '__main__':
    unittest.main()
