"""La ventana: Chromium y parecidos; si no hay, Firefox sin barras; si tampoco, el motor web del sistema, en Linux; y si no, el navegador de siempre."""
import os, tempfile, unittest
from pathlib import Path
from unittest import mock
from tests.base import surco

URL = "http://127.0.0.1:8642/"


class Window(unittest.TestCase):
    def open(self, chromium, firefox, webkit=None, **popen):
        with mock.patch.object(surco, "find_browser", lambda: chromium), mock.patch.object(surco, "find_firefox", lambda: firefox), \
             mock.patch.object(surco, "find_webkit", lambda: webkit), mock.patch.object(surco.subprocess, "Popen", **popen) as run, mock.patch.object(surco.webbrowser, "open") as web:
            surco.open_window(URL)
        return [c.args[0] for c in run.call_args_list], web.called

    def test_chromium_first(self):
        (cmd,), web = self.open("/x/chromium", "/x/firefox")
        self.assertEqual((cmd[0], cmd[1], web), ("/x/chromium", "--app=" + URL, False))

    def test_firefox_gets_its_own_profile_without_bars(self):
        (cmd,), web = self.open(None, "/x/firefox")
        self.assertEqual((cmd[0], cmd[-1], web), ("/x/firefox", URL, False))
        prof = Path(cmd[cmd.index("--profile") + 1])
        self.assertIn("navigator-toolbox", (prof / "chrome" / "userChrome.css").read_text("utf-8"))
        prefs = (prof / "user.js").read_text("utf-8")
        self.assertIn('user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);', prefs)
        self.assertIn('user_pref("media.autoplay.default", 0);', prefs)

    def test_the_web_engine_of_the_system(self):
        (cmd,), web = self.open(None, None, "/x/python3")
        self.assertEqual((cmd[0], cmd[2], cmd[3], web), ("/x/python3", surco.GTK_WINDOW, URL, False))
        compile(surco.GTK_WINDOW, "ventana", "exec")

    def test_the_python_of_the_system_does_not_get_our_libraries(self):
        with mock.patch.dict(os.environ, {"LD_LIBRARY_PATH": "/tmp/_MEI", "LD_LIBRARY_PATH_ORIG": "/suya"}):
            self.assertEqual(surco.own_env()["LD_LIBRARY_PATH"], "/tmp/_MEI")
            with mock.patch.object(surco.sys, "frozen", True, create=True):
                self.assertEqual(surco.own_env()["LD_LIBRARY_PATH"], "/suya")
                del os.environ["LD_LIBRARY_PATH_ORIG"]
                self.assertNotIn("LD_LIBRARY_PATH", surco.own_env())

    def test_otherwise_the_usual_browser(self):
        self.assertEqual(self.open(None, None), ([], True))
        self.assertTrue(self.open(None, "/x/firefox", side_effect=OSError)[1])  # está, pero no arranca

    @unittest.skipIf(os.name == "nt", "solo en Linux")
    def test_the_ubuntu_snap_cannot_read_hidden_folders(self):
        real, home = os.path.exists, Path(tempfile.mkdtemp())
        with mock.patch.object(surco.os.path, "exists", lambda p: p == "/snap/bin/firefox" or real(p)), \
             mock.patch.object(surco.shutil, "which", lambda n: None), mock.patch.object(surco.Path, "home", lambda: home):
            self.assertEqual(surco.firefox_profile(), home / "snap/firefox/common/surco")


if __name__ == "__main__":
    unittest.main()
