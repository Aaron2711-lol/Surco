import os, re, tempfile, unittest
from tests.base import surco, sample, KINDS


class Base(unittest.TestCase):
    def test_version_format(self):
        self.assertRegex(surco.VERSION, r"^\d+\.\d+\.\d+$")

    def test_samples_exist(self):
        d = tempfile.mkdtemp()
        for k in KINDS:
            p = sample(k, d, title="t")
            o = surco.read_tags(p, os.path.getsize(p))
            self.assertGreater(o.get("duration", 0), 0.5, k)


if __name__ == "__main__":
    unittest.main()
