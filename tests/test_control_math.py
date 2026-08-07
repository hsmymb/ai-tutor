from __future__ import annotations

import json
import unittest


class ControlMathGoldenTests(unittest.TestCase):
    def test_supported_control_operations(self):
        from ai_tutor.agent.tools.control_math import run_control_math

        simplified = run_control_math(
            "simplify_transfer",
            {"numerator": [1], "denominator": [1, 3, 2]},
        )
        self.assertEqual(simplified["denominator"], [1, 3, 2])

        poles_zeros = run_control_math(
            "poles_zeros",
            {"numerator": [1], "denominator": [1, 3, 2]},
        )
        self.assertEqual(poles_zeros["poles"], ["-2", "-1"])
        self.assertEqual(poles_zeros["zeros"], [])

        routh = run_control_math("routh", {"coefficients": [1, 3, 2]})
        self.assertEqual(routh["sign_changes"], 0)

        solved = run_control_math(
            "solve",
            {"expression": "s**2 + 3*s + 2", "symbol": "s"},
        )
        self.assertEqual(solved["solutions"], ["-2", "-1"])

        steady_state = run_control_math(
            "steady_state_error",
            {
                "numerator": [1],
                "denominator": [1, 1, 0],
                "input": "step",
            },
        )
        self.assertEqual(steady_state["steady_state_error"], "0")

    def test_langchain_tool_returns_json(self):
        from ai_tutor.agent.tools.control_math import control_math

        payload = json.loads(
            control_math.invoke(
                {
                    "operation": "poles_zeros",
                    "arguments": {"numerator": [1], "denominator": [1, 3, 2]},
                }
            )
        )
        self.assertEqual(payload["kind"], "calculation")


class ControlMathRejectionTests(unittest.TestCase):
    def assert_rejected(self, operation, arguments):
        from ai_tutor.agent.tools.control_math import ControlMathInputError, run_control_math

        with self.assertRaises(ControlMathInputError):
            run_control_math(operation, arguments)

    def test_rejects_unknown_or_unsafe_operations_and_expressions(self):
        self.assert_rejected("shell", {})
        self.assert_rejected("solve", {"expression": "x + y", "symbol": "x"})
        self.assert_rejected("solve", {"expression": "__import__('os')", "symbol": "s"})
        self.assert_rejected("solve", {"expression": "s.__class__", "symbol": "s"})
        self.assert_rejected("solve", {"expression": "C:/secret.txt", "symbol": "s"})

    def test_rejects_malformed_or_oversized_coefficients(self):
        self.assert_rejected("routh", {"coefficients": [1, [2, 3], 4]})
        self.assert_rejected("routh", {"coefficients": [1] * 33})
        self.assert_rejected(
            "poles_zeros",
            {"numerator": [1], "denominator": [0, 0]},
        )


if __name__ == "__main__":
    unittest.main()
