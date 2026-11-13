import unittest
from langchain_core.messages import AIMessage, ToolMessage
from a2a_server.mcp_agent import MCPAgentServer

class TestEmptyReply(unittest.TestCase):
    def test_normal_reply(self):
        self.assertEqual(MCPAgentServer.extract_answer([AIMessage(content="查到余票")]),"查到余票")

    def test_preserves_order_result_when_final_reply_empty(self):
        messages=[ToolMessage(content='{"simulated":true,"status":"success"}',tool_call_id="1",name="order_train"),AIMessage(content="")]
        result=MCPAgentServer.extract_answer(messages)
        self.assertIn("order_train",result)
        self.assertIn('"simulated":true',result)

    def test_empty_without_tool_result_is_failure(self):
        with self.assertRaises(ValueError):
            MCPAgentServer.extract_answer([AIMessage(content="")])
