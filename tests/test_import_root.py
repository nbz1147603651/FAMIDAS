"""The workbench must have exactly one import root.

The same file used to be reachable as ``famidas.x`` and as
``backend.famidas.x``. Python treats those as two different modules, so the
hydro pipeline could hold a second, independent copy of the stage classes
whose base class came from the other copy. These tests pin the invariant that
makes that impossible: one package name, one module object, one stage registry.
"""
import importlib
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ImportRootTests(unittest.TestCase):
    def test_package_is_importable_from_the_repository_root(self):
        import famidas

        self.assertEqual(Path(famidas.__file__).resolve().parent.parent, ROOT)

    def test_no_module_is_loaded_twice_under_two_names(self):
        for name in list(sys.modules):
            if not name.startswith("famidas."):
                continue
            other = "backend." + name
            self.assertNotIn(other, sys.modules,
                             f"{name} 和 {other} 同时存在于 sys.modules，模块被加载了两次")

    def test_the_old_backend_prefix_does_not_resolve(self):
        self.assertFalse((ROOT / "backend").exists(),
                         "backend/ 目录已删除，旧的导入前缀不再存在")

    def test_hydro_stages_load_once_and_share_their_base_class(self):
        from famidas.hydro.pipeline import load_default_stages
        from famidas.hydro.stage import Stage

        stages, errors = load_default_stages()
        self.assertEqual({}, errors, "阶段组未能全部导入")
        self.assertEqual(16, len(stages), "阶段数量与实现不符")
        for stage in stages:
            self.assertIsInstance(stage, Stage)
            self.assertTrue(type(stage).__module__.startswith("famidas."),
                            f"阶段类来自 {type(stage).__module__}，不是唯一的包")

    def test_a_subprocess_also_finds_the_stages(self):
        """The stage loader must not depend on how the process was started."""
        code = (
            "import sys; sys.path.insert(0, %r);"
            "from famidas.hydro.pipeline import load_default_stages;"
            "from famidas.hydro.stage import Stage;"
            "s, e = load_default_stages();"
            "print(len(s), len(e), all(isinstance(x, Stage) for x in s))"
            % str(ROOT)
        )
        result = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                                capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("16 0 True", result.stdout.strip())


class PackageLayoutTests(unittest.TestCase):
    def test_every_subpackage_declares_itself(self):
        import famidas

        root = Path(famidas.__file__).resolve().parent
        missing = []
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            if path.parent == root:
                continue
            # Only directories that hold modules are packages.
            if not any(p.suffix == ".py" for p in path.parent.iterdir()):
                continue
            if not (path.parent / "__init__.py").exists():
                missing.append(str(path.parent.relative_to(root)))
        self.assertEqual([], missing, "缺少 __init__.py 的包")

    def test_the_package_compiles_as_a_whole(self):
        """The Jython scripts are Python 2 and are excluded on purpose.

        They are executed by HEC-HMS, not by CPython, so they are the only
        files in the package that must not compile under Python 3.
        """
        import compileall

        root = Path(__import__("famidas").__file__).resolve().parent
        jython = {root / "hydro/hms/jython"}
        ok = compileall.compile_dir(str(root), quiet=2, force=True,
                                    rx=__import__("re").compile(r"\\jython\\"))
        self.assertTrue(ok, "famidas 包中存在无法编译的模块")

    def test_jython_scripts_stay_python_2(self):
        """They run inside HEC-HMS' Jython, so they must keep `print` statements."""
        import famidas.hydro.hms.jython as pkg

        root = Path(pkg.__file__).resolve().parent
        scripts = sorted(root.glob("*.py"))
        self.assertTrue(scripts)
        for script in scripts:
            source = script.read_text(encoding="utf-8")
            with self.subTest(script=script.name):
                self.assertNotIn("print(", source,
                                 "Jython 脚本是 Python 2 代码，不应使用 Python 3 的 print()")


if __name__ == "__main__":
    unittest.main()
