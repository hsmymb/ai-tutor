"""第四章 稳定性 — LaTeX 公式转纯文本测试。

验证 latex_to_plain() 能正确处理《自动控制原理》稳定性章节常见公式：
劳斯判据、赫尔维茨判据、特征方程、稳定条件等。
"""

import unittest

from ai_tutor.integrations.wechat import latex_to_plain


class StabilityCharacteristicEquationTests(unittest.TestCase):
    """特征方程与基本稳定条件。"""

    def test_characteristic_equation(self):
        # D(s) = s^n + a_{n-1}s^{n-1} + ... + a_1 s + a_0
        src = r"特征方程 $D(s) = s^n + a_{n-1}s^{n-1} + a_1 s + a_0 = 0$"
        result = latex_to_plain(src)
        self.assertIn("a₁", result)
        self.assertIn("a₀", result)
        self.assertNotIn("\\", result)

    def test_stability_condition_all_roots_left_half(self):
        # 所有特征根实部小于零：Re{s_i} < 0
        src = r"系统稳定的充要条件：$\mathrm{Re}\{s_i\} < 0$"
        result = latex_to_plain(src)
        self.assertIn("<", result)
        self.assertNotIn("\\mathrm", result)

    def test_second_order_system_natural_response(self):
        # y(t) = A e^{s_1 t} + B e^{s_2 t}
        src = r"$y(t) = A e^{s_1 t} + B e^{s_2 t}$"
        result = latex_to_plain(src)
        self.assertNotIn("\\", result)
        self.assertIn("e", result)


class RouthCriterionTests(unittest.TestCase):
    """劳斯（Routh）稳定判据相关公式。"""

    def test_routh_table_second_order(self):
        # 二阶系统：a_2 s^2 + a_1 s + a_0，全部系数大于零
        src = r"二阶系统特征方程 $a_2 s^2 + a_1 s + a_0 = 0$，稳定的必要条件：$a_2 > 0, a_1 > 0, a_0 > 0$"
        result = latex_to_plain(src)
        self.assertIn("a₂", result)
        self.assertIn("a₁", result)
        self.assertIn("a₀", result)
        self.assertIn(">", result)

    def test_routh_table_third_order(self):
        # 三阶：a_3 s^3 + a_2 s^2 + a_1 s + a_0
        # 充要条件：a_3, a_2, a_1, a_0 同号，且 a_2 a_1 > a_3 a_0
        src = (
            r"三阶系统 $a_3 s^3 + a_2 s^2 + a_1 s + a_0 = 0$，"
            r"稳定条件：$a_2 \cdot a_1 > a_3 \cdot a_0$"
        )
        result = latex_to_plain(src)
        self.assertIn("a₃", result)
        self.assertIn("a₂", result)
        self.assertIn("a₁", result)
        self.assertIn("a₀", result)
        self.assertIn("·", result)

    def test_routh_first_column(self):
        # 劳斯表第一列元素全部为正
        src = r"若劳斯表第一列元素 $b_1, c_1, d_1, \ldots$ 全部大于零，则系统稳定"
        result = latex_to_plain(src)
        self.assertIn("b₁", result)
        self.assertNotIn("\\ldots", result)

    def test_routh_auxiliary_equation(self):
        # 辅助方程 A(s) = 0
        src = r"辅助方程 $A(s) = a_2 s^2 + a_0 = 0$，对 $A(s)$ 求导得补充行"
        result = latex_to_plain(src)
        self.assertIn("a₂", result)
        self.assertIn("a₀", result)


class HurwitzCriterionTests(unittest.TestCase):
    """赫尔维茨（Hurwitz）稳定判据。"""

    def test_hurwitz_determinant_form(self):
        # D_n = | a_1  a_3  a_5 ... |
        #       | a_0  a_2  a_4 ... |
        src = r"赫尔维茨行列式 $\Delta_3 = a_1 a_2 a_3 - a_0 a_3^2 - a_1^2 a_4$"
        result = latex_to_plain(src)
        self.assertNotIn("\\Delta", result)
        self.assertIn("Δ", result)

    def test_hurwitz_all_positive(self):
        # 所有赫尔维茨行列式大于零
        src = r"系统稳定的充要条件：$\Delta_1 > 0, \Delta_2 > 0, \ldots, \Delta_n > 0$"
        result = latex_to_plain(src)
        self.assertNotIn("\\Delta", result)
        self.assertNotIn("\\ldots", result)
        self.assertIn(">", result)


class MarginalStabilityTests(unittest.TestCase):
    """临界稳定与不稳定相关公式。"""

    def test_pure_imaginary_roots(self):
        # 纯虚根 s = ±jω
        src = r"临界稳定时存在共轭纯虚根 $s = \pm j\omega$"
        result = latex_to_plain(src)
        self.assertIn("±", result)
        self.assertNotIn("\\pm", result)

    def test_right_half_plane_poles(self):
        # 右半平面极点数
        src = r"闭环传递函数 $G(s) = \frac{N(s)}{D(s)}$，若 $D(s)$ 有根在右半平面则系统不稳定"
        result = latex_to_plain(src)
        self.assertIn("N(s)/D(s)", result)
        self.assertNotIn("\\frac", result)

    def test_steady_state_error_and_stability(self):
        # 稳态误差：e_ss = lim_{s→0} sE(s)
        src = r"稳态误差 $e_{ss} = \lim_{s \to 0} s E(s)$"
        result = latex_to_plain(src)
        self.assertIn("e", result)
        self.assertNotIn("\\", result)

    def test_gain_range_for_stability(self):
        # 使系统稳定的 K 值范围
        src = r"使系统稳定的增益范围：$0 < K < K_{cr}$，其中 $K_{cr}$ 为临界增益"
        result = latex_to_plain(src)
        self.assertIn("K", result)
        self.assertIn("<", result)


class StabilityLatexEdgeCasesTests(unittest.TestCase):
    """稳定性公式中可能出现的 LaTeX 边界情况。"""

    def test_nested_superscript(self):
        # s^2 里嵌套下标
        src = r"$s^2 + 2\zeta\omega_n s + \omega_n^2 = 0$"
        result = latex_to_plain(src)
        self.assertIn("ζ", result)
        self.assertNotIn("\\zeta", result)
        self.assertNotIn("\\omega", result)
        self.assertNotIn("\\", result)

    def test_overline_for_conjugate(self):
        # 共轭极点 s_{1,2} = -\sigma \pm j\omega_d
        src = r"$s_{1,2} = -\sigma \pm j\omega_d$"
        result = latex_to_plain(src)
        self.assertIn("σ", result)
        self.assertIn("±", result)
        self.assertIn("₁", result)

    def test_display_math_stability(self):
        # 块级公式 $$...$$
        src = r"$$G(s) = \frac{K}{s(Ts + 1)}$$"
        result = latex_to_plain(src)
        self.assertIn("K", result)
        self.assertIn("/", result)
        self.assertNotIn("$$", result)
        self.assertNotIn("\\frac", result)

    def test_multiple_formulas_in_one_line(self):
        # 同一行多个公式
        src = r"由 $a_1 > 0$ 和 $a_0 > 0$ 且 $a_1 a_2 > a_0 a_3$ 可知系统稳定"
        result = latex_to_plain(src)
        self.assertNotIn("\\", result)
        self.assertIn("a₁", result)
        self.assertIn("a₀", result)


if __name__ == "__main__":
    unittest.main()
