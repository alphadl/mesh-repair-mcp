import contextlib
import io
from pathlib import Path
import re
import unittest


DOC = Path(__file__).resolve().parents[1] / "docs" / "cad.md"


class UnitExampleTest(unittest.TestCase):
    def test_documented_metre_export_fails_the_drawing(self):
        text = DOC.read_text(encoding="utf-8")
        section = text.split("### Confirm the export unit", 1)[1].split("\n### ", 1)[0]
        code = re.search(r"```python\n(.*?)```", section, re.S).group(1)
        expected = re.search(r"```text\n(.*?)```", section, re.S).group(1)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exec(compile(code, str(DOC), "exec"), {})
        self.assertEqual(output.getvalue(), expected)


if __name__ == "__main__":
    unittest.main()
