"""Un reloj: encuentra la computadora en la red de casa y se conecta sin que nadie escriba la contraseña."""
import hashlib, json, secrets, socket, unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from tests.base import surco
from tests.browser import CHROME
from tests.test_page import PageBase
from tests.test_subsonic import free_port


def pi(bits):
    """⌊π·2^bits⌋, con la fórmula de Machin."""
    def atan(n):
        t = s = (1 << bits + 32) // n
        k, sign = 3, -1
        while t:
            t //= n * n
            s, k, sign = s + sign * (t // k), k + 2, -sign
        return s
    return 4 * (4 * atan(5) - atan(239)) >> 32


P = 2 ** 2048 - 2 ** 1984 - 1 + 2 ** 64 * (pi(1918) + 124476)  # el grupo 14, como lo define el RFC 3526
wide = lambda n: n.to_bytes(256, "big")


class Watch:
    """El reloj, escrito aparte de lo que se prueba."""

    def __init__(self, base, name="Reloj de prueba"):
        self.base, self.name, self.secret = base, name, secrets.randbits(256) + 2
        self.mine = pow(2, self.secret, P)

    def say(self, body, kind="application/json"):
        with urlopen(Request(self.base + "/enlace", json.dumps(body).encode(), {"Content-Type": kind}), timeout=10) as r:
            return json.loads(r.read())

    def ask(self):
        r = self.say({"name": self.name, "hash": hashlib.sha256(wide(self.mine)).hexdigest()})
        if "key" in r:
            self.id, self.theirs = r["id"], int(r["key"], 16)
            self.code = f"{int.from_bytes(hashlib.sha256(wide(self.mine) + wide(self.theirs)).digest()[:4], 'big') % 10000:04}"
        return r

    def wait(self):
        r = self.say({"id": self.id, "key": f"{self.mine:0512x}"})
        if "password" in r:
            pad = hashlib.sha256(b"surco" + wide(pow(self.theirs, self.secret, P))).digest()
            return bytes(a ^ b for a, b in zip(bytes.fromhex(r["password"]), pad)).decode()
        return r


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        surco.sub_set(port=free_port())
        cls.was, surco.SUB_HELLO = surco.SUB_HELLO, free_port()
        cls.key = surco.sub_post("config", {"enabled": True})["password"]
        cls.port = surco.sub_cfg()["port"]
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        surco.sub_post("config", {"enabled": False})
        surco.SUB_HELLO = cls.was


class Find(Base):
    def shout(self, what=b"surco?"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1)
            s.sendto(what, ("127.0.0.1", surco.SUB_HELLO))  # siempre el mismo, aunque se cambie el del servidor
            try:
                return s.recvfrom(1000)[0]
            except (TimeoutError, ConnectionError):
                return None

    def test_it_says_who_it_is(self):
        self.assertEqual(json.loads(self.shout()), {"app": "surco", "name": socket.gethostname(), "port": self.port})

    def test_nothing_to_anyone_else(self):
        self.assertIsNone(self.shout(b"hola"))
        with mock.patch.object(surco, "at_home", return_value=False):
            self.assertIsNone(self.shout())

    def test_who_is_at_home(self):
        for ip, home in (("192.168.1.7", True), ("10.0.0.4", True), ("172.17.0.2", True), ("127.0.0.1", True), ("100.101.2.3", True),
                         ("8.8.8.8", False), ("187.190.1.1", False)):
            self.assertEqual(surco.at_home(ip), home, ip)

    def test_silent_while_off(self):
        surco.sub_post("config", {"enabled": False})
        try:
            self.assertIsNone(self.shout())
        finally:
            surco.sub_post("config", {"enabled": True})
        self.assertIsNotNone(self.shout())

    def test_the_server_works_even_if_that_port_is_taken(self):
        surco.sub_post("config", {"enabled": False})
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("0.0.0.0", surco.SUB_HELLO))
            st = surco.sub_post("config", {"enabled": True})
            self.assertEqual((st["running"], st["error"]), (True, ""))
        surco.sub_post("config", {"enabled": True})


class Meet(Base):
    def setUp(self):
        surco.sub_post("meet", {"open": True})

    def state(self):
        return surco.sub_state()["meet"]

    def test_the_numbers_are_the_same_and_the_password_arrives(self):
        w = Watch(self.base)
        w.ask()
        self.assertEqual(self.state()["asks"], [])  # todavía falta su parte: no hay número que enseñar
        self.assertEqual(w.wait(), {"wait": True})
        self.assertEqual(self.state()["asks"], [{"id": w.id, "name": "Reloj de prueba", "code": w.code}])
        surco.sub_post("answer", {"id": w.id, "ok": True})
        self.assertEqual(w.wait(), self.key)
        self.assertEqual(w.wait(), self.key)  # se perdió la respuesta: la vuelve a pedir
        self.assertEqual(self.state(), {"open": False, "asks": [], "done": "Reloj de prueba"})
        self.assertEqual(Watch(self.base).ask(), {"closed": True})  # uno y ya

    def test_the_password_never_travels_in_the_clear(self):
        w = Watch(self.base)
        w.ask()
        w.wait()
        surco.sub_post("answer", {"id": w.id, "ok": True})
        r = w.say({"id": w.id, "key": f"{w.mine:0512x}"})
        self.assertEqual(list(r), ["password"])
        self.assertNotIn(self.key, bytes.fromhex(r["password"]).decode("latin-1"))

    def test_no(self):
        w = Watch(self.base)
        w.ask()
        w.wait()
        surco.sub_post("answer", {"id": w.id, "ok": False})
        self.assertEqual(w.wait(), {"no": True})
        self.assertEqual(self.state(), {"open": True, "asks": [], "done": ""})

    def test_closed_until_someone_opens_it(self):
        w = Watch(self.base)
        w.ask()
        w.wait()
        surco.sub_post("meet", {"open": False})
        self.assertEqual(w.wait(), {"closed": True})
        self.assertEqual(Watch(self.base).ask(), {"closed": True})
        self.assertEqual(self.state(), {"open": False, "asks": [], "done": ""})

    def test_it_closes_by_itself(self):
        with mock.patch("time.time", return_value=surco.time.time() + surco.MEET_OPEN + 1):
            self.assertFalse(self.state()["open"])
            self.assertEqual(surco.meet_hear({"name": "x", "hash": "0" * 64}), {"closed": True})

    def test_a_watch_that_left_is_forgotten(self):
        w = Watch(self.base)
        w.ask()
        w.wait()
        with mock.patch("time.time", return_value=surco.time.time() + surco.MEET_QUIET + 1):
            self.assertEqual(self.state()["asks"], [])
            self.assertEqual(surco.meet_hear({"id": w.id, "key": f"{w.mine:0512x}"}), {"gone": True})

    def test_the_key_must_be_the_one_it_promised(self):
        """Si alguien en medio pudiera escoger su parte después de ver la nuestra, buscaría una que diera el mismo número."""
        w, other = Watch(self.base), Watch(self.base)
        w.ask()
        w.mine = other.mine
        self.assertEqual(w.wait(), {"gone": True})
        self.assertEqual(self.state()["asks"], [])

    def test_nobody_can_try_until_the_numbers_match(self):
        """El de en medio también puede empezar, ver que no le salió el mismo número y dejarlo ahí, sin que nadie lo note. Son diez mil."""
        for _ in range(surco.MEET_TRIES):
            self.assertIn("key", Watch(self.base).ask())
        self.assertEqual(Watch(self.base).ask(), {"closed": True})
        self.assertFalse(self.state()["open"])
        surco.sub_post("meet", {"open": True})
        self.assertIn("key", Watch(self.base).ask())

    def test_a_key_that_gives_the_secret_away(self):
        for bad in (0, 1, P - 1, P, P + 1):
            w = Watch(self.base)
            w.mine = bad
            w.ask()
            self.assertEqual(w.wait(), {"gone": True}, hex(bad)[:9])

    def test_only_a_few_at_a_time(self):
        first = Watch(self.base)
        first.ask()
        first.wait()
        for i in range(surco.MEET_MANY):
            w = Watch(self.base, f"Reloj {i}")
            w.ask()
            w.wait()
        self.assertEqual([a["name"] for a in self.state()["asks"]], [f"Reloj {i}" for i in range(surco.MEET_MANY)])
        self.assertEqual(first.wait(), {"gone": True})

    def test_nonsense(self):
        for body in ([], "x", {}, {"name": "x"}, {"hash": "zz"}, {"hash": 5}, {"id": "no", "key": "zz"}, {"id": ["x"], "key": 3}, {"name": 5, "hash": "g" * 64}):
            with self.assertRaises(HTTPError, msg=str(body)) as e:
                Watch(self.base).say(body)
            self.assertEqual(e.exception.code, 400, body)
        with self.assertRaises(HTTPError) as e:  # una página ajena no puede mandar esto sin permiso, y sí un formulario
            Watch(self.base).say({"name": "x", "hash": "0" * 64}, kind="text/plain")
        self.assertEqual(e.exception.code, 400)
        self.assertEqual(self.state()["asks"], [])

    def test_a_name_too_long_or_missing(self):
        for name, seen in (("x" * 500, "x" * 40), ("", "Reloj"), (None, "Reloj"), ("  Mi\nreloj  ", "Mi reloj")):
            surco.sub_post("meet", {"open": True})
            w = Watch(self.base, name)
            w.ask()
            w.wait()
            self.assertEqual(self.state()["asks"][-1]["name"], seen)

    def test_a_new_password_forgets_who_was_waiting(self):
        w = Watch(self.base)
        w.ask()
        w.wait()
        type(self).key = surco.sub_post("newkey", {})["password"]
        self.assertEqual(self.state(), {"open": False, "asks": [], "done": ""})
        self.assertEqual(w.wait(), {"closed": True})


@unittest.skipUnless(CHROME, "hace falta Chromium o Chrome")
class Page(PageBase):
    def setUp(self):
        surco.sub_set(port=free_port())
        surco.sub_post("config", {"enabled": True})
        self.addCleanup(surco.sub_post, "config", {"enabled": False})
        super().setUp()
        self.b.js("setView('set')")
        self.b.tap("#sbMeet")
        self.b.wait("!!document.querySelector('#sbBody .meet')")

    def watch(self, name="Reloj <b>de</b> prueba"):
        w = Watch(f"http://127.0.0.1:{surco.sub_cfg()['port']}", name)
        w.ask()
        w.wait()
        return w

    def test_yes(self):
        self.b.wait("document.querySelector('#sbBody .meet').textContent.includes('En tu reloj, abre Surco')")
        w = self.watch()
        self.b.wait(f"document.querySelector('.meet .num')?.textContent==='{w.code}'")
        self.assertIn("Reloj <b>de</b> prueba", self.b.js("document.querySelector('.meet').textContent"))
        self.b.tap(".meet [data-meet=yes]")
        self.b.wait("document.querySelector('#sbBody').textContent.includes('ya está conectado')")
        self.assertEqual(w.wait(), surco.sub_cfg()["key"])
        self.b.wait("!!document.querySelector('#sbMeet')")  # para agregar otro

    def test_no(self):
        w = self.watch()
        self.b.tap(".meet [data-meet=no]")
        self.b.wait("!document.querySelector('.meet .num')")
        self.assertEqual(w.wait(), {"no": True})
        self.b.tap(".meet [data-meet=stop]")
        self.b.wait("!document.querySelector('.meet')")
        self.assertFalse(surco.sub_state()["meet"]["open"])

    def test_the_keyboard_stays_where_it_was(self):
        """El panel se vuelve a dibujar cuando llega el reloj."""
        self.watch()
        self.b.wait("!!document.querySelector('.meet .num')")
        self.b.js("document.querySelector('.meet [data-meet=yes]').focus()")
        self.watch("Otro")
        self.b.wait("document.querySelectorAll('.meet .num').length===2")
        self.assertEqual(self.b.js("document.activeElement.dataset.meet"), "yes")


if __name__ == "__main__":
    unittest.main()
