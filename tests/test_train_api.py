import unittest
from unittest.mock import Mock, patch
import requests
import pymysql
from mcp_server import mcp_ticket_server as ticket


class TestTrainAPI(unittest.TestCase):
    def test_mysql_hit_skips_api(self):
        with patch.object(ticket.service, "query_train", return_value=[{"train_number":"G1"}]), patch.object(ticket.requests,"get") as get:
            self.assertEqual(ticket.query_train("北京","上海","2026-11-16")["source"],"mysql")
            get.assert_not_called()

    def test_fallback_filters_seats_and_preserves_unknowns(self):
        payload={"code":1,"data":{"trains":[{"code":"G547","from":"北京南","to":"上海虹桥","start":"06:18","arrive":"12:11","can_buy":True,"seats":[{"name":"二等座","left":-1,"value":"有","ok":True},{"name":"一等座","left":0,"value":"无","ok":False}]}]}}
        for database in ([], pymysql.OperationalError("offline")):
            with patch.object(ticket.service,"query_train") as sql, patch.object(ticket.requests,"get",return_value=Mock(json=Mock(return_value=payload))) as get:
                if isinstance(database,Exception): sql.side_effect=database
                else: sql.return_value=database
                result=ticket.query_train("北京","上海","2026-11-16","二等座")
                self.assertEqual(result["source"],"train_api")
                self.assertEqual(len(result["data"]),1)
                self.assertIsNone(result["data"][0]["price"])
                self.assertIsNone(result["data"][0]["remaining_seats"])
                self.assertEqual(get.call_args.kwargs["params"]["date"],"2026-11-16")
                self.assertNotIn("type",get.call_args.kwargs["params"])

    def test_empty_failure_and_malformed(self):
        with patch.object(ticket.service,"query_train",return_value=[]):
            for payload,status in [({"code":1,"data":{"trains":[]}},"no_data"),({"code":0},"error"),({"code":1,"data":{}},"error")]:
                with patch.object(ticket.requests,"get",return_value=Mock(json=Mock(return_value=payload))):
                    self.assertEqual(ticket.query_train("北京","上海","2026-11-16")["status"],status)
            with patch.object(ticket.requests,"get",side_effect=requests.Timeout()):
                self.assertEqual(ticket.query_train("北京","上海","2026-11-16")["status"],"error")
