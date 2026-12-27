"""Offline checks for the v2.1.0 main-area attribution and help layout."""
import ast
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
APP = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
BACKEND = ast.parse((ROOT / "topotool.py").read_text(encoding="utf-8"))


def constant(name):
    for node in BACKEND.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"Missing constant: {name}")


def is_st_call(node, method):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "st"
        and node.func.attr == method
    )


class TestReleaseUI(unittest.TestCase):
    def test_main_header_and_collapsed_help(self):
        # Execute only the actual header statements using a mock UI, avoiding
        # all network access and scientific dependencies.
        i = next(i for i, n in enumerate(APP.body)
                 if isinstance(n, ast.Expr) and is_st_call(n.value, "markdown"))
        header = APP.body[i:i+4]
        self.assertEqual(len(header), 4)
        st = MagicMock()
        st.columns.return_value = (MagicMock(), MagicMock())
        with patch("academic_branding.st", st):
            exec(compile(ast.Module(body=header, type_ignores=[]), "header", "exec"),
                 {"st": st, "APP_VERSION": constant("APP_VERSION"),
                  "SOURCE_NOTEBOOK": constant("SOURCE_NOTEBOOK")})
        hero, developer, cse_logo, research, civil_logo, help_text = [c.args[0] for c in st.markdown.call_args_list]
        credits = developer + "\n" + research
        self.assertIn("data:image/webp;base64,", cse_logo)
        self.assertIn("data:image/png;base64,", civil_logo)
        self.assertIn("TopoTool v2.1", hero)
        self.assertIn("mobile-help", hero)
        self.assertIn("Version 2.1.0", credits)
        self.assertIn("[Mohammad Shaito, Ph.D.](https://sites.google.com/view/mohammad-shaito)", credits)
        self.assertIn("Qianjin Zheng, Shihab Uddin & Adnan Rajib", credits)
        self.assertIn("The University of Texas at Arlington", credits)
        self.assertIn("https://tinyurl.com/CT-TWITool", credits)
        self.assertIn("https://www.adnanrajib.com/", credits)
        st.expander.assert_called_once_with(
            "ℹ️ About and how to use TopoTool", expanded=False
        )
        for label in ("**How to use**", "Center drawing map",
                      "Automatic (U.S. or Google)", "Run terrain only",
                      "not a flood-depth prediction"):
            self.assertIn(label, help_text)
        # The attribution and help precede the study area.
        study = next(n for n in APP.body if isinstance(n, ast.Expr)
                     and is_st_call(n.value, "header")
                     and n.value.args[0].value == "1. Study area")
        self.assertLess(header[-1].end_lineno, study.lineno)

    def test_no_duplicate_attribution_in_sidebar(self):
        sidebar = next(n for n in APP.body if isinstance(n, ast.With)
                       and ast.unparse(n.items[0].context_expr) == "st.sidebar")
        sidebar_text = ast.unparse(sidebar)
        for credit in ("Mohammad Shaito", "Original research tool", "Qianjin Zheng"):
            self.assertNotIn(credit, sidebar_text)
        self.assertIn("Analysis settings", sidebar_text)
        self.assertIn("Automatic (U.S. or Google)", sidebar_text)

    def test_version_and_python_target(self):
        self.assertEqual(constant("APP_VERSION"), "2.1.0")
        self.assertEqual((ROOT / ".python-version").read_text().strip(), "3.12")
        page = next(n.value for n in APP.body if isinstance(n, ast.Expr)
                    and is_st_call(n.value, "set_page_config"))
        title = next(k.value.value for k in page.keywords if k.arg == "page_title")
        self.assertIn("TopoTool v2.1", title)


if __name__ == "__main__":
    unittest.main()
