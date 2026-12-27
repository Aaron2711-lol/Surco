"""Que ninguna prueba toque la biblioteca de verdad de quien las corre."""
import glob, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Apart(unittest.TestCase):
    def alone(self, code):
        """Corre code en una carpeta personal vacía: (cómo terminó, lo que dejó en ella, lo que dijo)."""
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if k not in ("XDG_DATA_HOME", "APPDATA")}
            env.update(HOME=home, USERPROFILE=home)
            r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=os.path.dirname(HERE), env=env, capture_output=True, text=True)
            return r.returncode, os.listdir(home), r.stderr

    def test_each_file_alone(self):
        """Al correrlas todas, la primera ya mandó los datos a un temporal; corrido solo, cada archivo tiene que hacerlo por su cuenta."""
        for f in sorted(glob.glob(os.path.join(HERE, "*.py"))):
            name = os.path.basename(f)[:-3]
            with self.subTest(name):
                self.assertEqual(self.alone(f"import tests.{name}")[:2], (0, []))

    def test_too_late(self):
        """Si surco se cargó antes, sus datos son los de verdad: no debe correr nada."""
        code, _, said = self.alone("import surco, tests.base")
        self.assertNotEqual(code, 0)
        self.assertIn("biblioteca de verdad", said)
