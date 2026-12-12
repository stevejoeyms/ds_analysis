import importlib.util
import tempfile
import unittest
from pathlib import Path


MODULE = Path(__file__).resolve().parents[1] / "scripts" / "build_plugin_package.py"
SPEC = importlib.util.spec_from_file_location("build_plugin_package", MODULE)
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class PluginPackageSafetyTests(unittest.TestCase):
    def test_rejects_archive_traversal(self):
        root = Path(tempfile.gettempdir()).resolve() / "data-expert-vendor"
        for name in ("C:/outside.py", r"..\outside.py", "../outside.py", "/absolute.py", "pkg/../../outside.py"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                builder._safe_target(root, name)

    def test_accepts_nested_package_path(self):
        root = Path(tempfile.gettempdir()).resolve() / "data-expert-vendor"
        target = builder._safe_target(root, "yaml/loader.py")
        self.assertEqual(target, root / "yaml/loader.py")


if __name__ == "__main__":
    unittest.main()
