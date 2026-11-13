import json
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

from utils.format import default_encoder


class TestDefaultEncoder(unittest.TestCase):
    def test_date_to_string(self):
        result = default_encoder(date(2026, 11, 14))
        self.assertEqual(result, "2026-11-14")

    def test_datetime_to_string(self):
        result = default_encoder(datetime(2026, 11, 14, 9, 30))
        self.assertEqual(result, "2026-11-14T09:30:00")

    def test_timedelta_to_string(self):
        result = default_encoder(timedelta(hours=2, minutes=30))
        self.assertEqual(result, "2:30:00")

    def test_decimal_to_float(self):
        result = default_encoder(Decimal("89.50"))
        self.assertIsInstance(result, float)
        self.assertEqual(result, 89.5)

    def test_unhandled_type_is_unchanged(self):
        self.assertEqual(default_encoder("hello"), "hello")

    def test_json_dumps_with_default_encoder(self):
        row = {"date": date(2026, 11, 14), "price": Decimal("89.50")}
        encoded = json.dumps(row, default=default_encoder)
        self.assertEqual(json.loads(encoded), {"date": "2026-11-14", "price": 89.5})
