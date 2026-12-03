import unittest

from aether.agents.builtins import default_agents
from aether.agents.executor import Executor
from aether.agents.planner import Planner
from aether.agents.registry import AgentRegistry
from aether.agents.tools import build_tools

from tests.helpers import runtime


class PlanningTests(unittest.TestCase):
    def test_summarise_decomposes_into_read_then_summarise(self):
        with runtime() as rt:
            interp = rt.interpreter.interpret("summarise report.md")
            plan = Planner(rt.memory).plan("summarise report.md", interp)
            best = plan.best
            self.assertIsNotNone(best)
            tools = [step.tool for step in best.steps]
            self.assertIn("fs.read", tools)
            self.assertIn("text.summarise", tools)

    def test_ambiguous_goal_has_multiple_hypotheses(self):
        with runtime() as rt:
            interp = rt.interpreter.interpret("summarise report.md")
            plan = Planner(rt.memory).plan("summarise report.md", interp)
            self.assertGreaterEqual(len(plan.hypotheses), 2)
            confidences = [h.confidence for h in plan.hypotheses]
            self.assertEqual(confidences, sorted(confidences, reverse=True))


class ExecutionTests(unittest.TestCase):
    def test_executor_backtracks_when_a_tool_is_missing(self):
        with runtime() as rt:
            rt.sandbox.write_text("report.md", "Q3 revenue grew by 12 percent.")
            interp = rt.interpreter.interpret("summarise report.md")
            plan = Planner(rt.memory).plan("summarise report.md", interp)

            agents = [agent for agent in default_agents() if agent.name != "files"]
            outcome = Executor(AgentRegistry(agents)).run(plan, rt._context(rt.sessions[rt.session_id], True))
            self.assertTrue(outcome.ok)
            self.assertGreaterEqual(outcome.backtracks, 1)
            self.assertIn("fallback", outcome.hypothesis.name)

    def test_sandbox_blocks_reads_outside_root(self):
        with runtime() as rt:
            tools = {tool.name: tool for tool in build_tools()}
            ctx = rt._context(rt.sessions[rt.session_id], True)
            result = tools["fs.read"](ctx, path="/etc/passwd")
            self.assertFalse(result.ok)

    def test_delegation_to_child_orchestrator(self):
        with runtime() as rt:
            rt.sandbox.write_text("report.md", "Aether is an agentic operating system.")
            ctx = rt._context(rt.sessions[rt.session_id], True)
            outcome = rt.orchestrator.children["research"].handle_goal("summarise report.md", ctx)
            self.assertTrue(outcome.ok)
            self.assertTrue(outcome.output)

    def test_registry_reports_capabilities(self):
        registry = AgentRegistry(default_agents())
        stats = registry.stats()
        self.assertGreaterEqual(stats["agents"], 8)
        self.assertGreaterEqual(stats["tools"], 15)
        self.assertIn("text.summarise", registry.capability_index())


if __name__ == "__main__":
    unittest.main()
