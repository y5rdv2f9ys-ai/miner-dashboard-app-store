"""Every local module the services import must be copied into the image,
otherwise the container crashes on start."""
import re
import unittest
from pathlib import Path

HERE = Path(__file__).parent


class ImageContentsTests(unittest.TestCase):
    def test_dockerfile_copies_every_imported_local_module(self):
        dockerfile = (HERE / "Dockerfile").read_text()
        line = next(l for l in dockerfile.splitlines() if l.startswith("COPY app_v2.py"))
        copied = set(line.split()[1:-1])
        for service in ("app_v2.py", "miner_thermal_mode.py", "dgb_recovery_bridge.py"):
            for module in re.findall(r"^(?:from|import) (\w+)", (HERE / service).read_text(), re.M):
                if (HERE / f"{module}.py").exists():
                    with self.subTest(service=service, module=module):
                        self.assertIn(f"{module}.py", copied)


if __name__ == "__main__":
    unittest.main()
