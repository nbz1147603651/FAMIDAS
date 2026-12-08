import shutil
import tempfile
import unittest
from pathlib import Path

from backend.famidas.latex_report import latex_escape, render_tex, render_pdf
from backend.famidas.euro import design
from backend.famidas.model import build_model
from backend.famidas.source import import_project

ROOT = Path(__file__).resolve().parents[1]
HAS_LATEX = shutil.which("latexmk") is not None


def demo():
    p = import_project("demo.json", (ROOT / "examples/demo.json").read_bytes())
    m = build_model(p)
    return p, m, design(p, m, standard="EUROCODE")


class LatexEscapeTests(unittest.TestCase):
    def test_special_characters(self):
        self.assertEqual(r"a\_b", latex_escape("a_b"))
        self.assertEqual(r"100\%", latex_escape("100%"))
        self.assertEqual(r"A\&B", latex_escape("A&B"))
        self.assertEqual(r"\#1", latex_escape("#1"))
        self.assertEqual(r"a\textbackslash{}b", latex_escape("a\\b"))
        self.assertEqual(r"N1@0710-BS-T/S\_0", latex_escape("N1@0710-BS-T/S_0"))

    def test_none_and_numbers(self):
        self.assertEqual("—", latex_escape(None))
        self.assertEqual("1.5", latex_escape(1.5))


class LatexRenderTests(unittest.TestCase):
    def test_tex_renders_all_chapters(self):
        p, m, r = demo()
        with tempfile.TemporaryDirectory() as d:
            tex = render_tex(p, m, r, None, Path(d))
        for chapter in ["设计依据与工程概况", "有限元模型", "作用、工况与荷载组合",
                        "MIDAS 分析结果", "关键部位验算", "验算覆盖与结论"]:
            self.assertIn(chapter, tex)
        self.assertIn("ctexart", tex)

    @unittest.skipUnless(HAS_LATEX, "本机未安装 latexmk/xelatex")
    def test_demo_compiles_to_pdf(self):
        from backend.famidas.benchmark import benchmark
        p, m, r = demo()
        with tempfile.TemporaryDirectory() as d:
            pdf, tex = render_pdf(p, m, r, {"benchmark": benchmark(p, m, r)}, Path(d))
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 20000)


if __name__ == "__main__":
    unittest.main()