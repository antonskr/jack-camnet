import asyncio
import json
import time
import unittest

from worm import agent


def cfg(**over):
    built = {"secret": "ab" * 16, "id": "unit", "c2": ["http://127.0.0.1:9"],
             "ports": "23, 2323-2325"}
    for key in ("c2", "id", "secret", "ports"):
        if key in over:
            built[key] = over.pop(key)
    parsed = agent.parse_args([])
    for key, value in over.items():
        setattr(parsed, key, value)
    return agent.Config(built, parsed)


class Helpers(unittest.TestCase):
    def test_expand_int(self):
        self.assertEqual(agent.expand_int("23, 80-82, x", 1, 65535),
                         [23, 80, 81, 82])
        self.assertEqual(agent.expand_int([1, 1, 70000], 1, 65535), [1])

    def test_recent_set_evicts(self):
        recent = agent.RecentSet(2)
        recent.add("a")
        recent.add("b")
        recent.add("c")
        self.assertNotIn("a", recent)
        self.assertIn("c", recent)

    def test_slug_keeps_endpoint_chars(self):
        self.assertEqual(agent.slug("10.0.0.1:23"), "10.0.0.1:23")
        self.assertEqual(agent.slug("a b/c"), "a_b_c")


class ConfigTests(unittest.TestCase):
    def test_ports_and_site(self):
        conf = cfg()
        self.assertEqual(conf.ports, [23, 2323, 2324, 2325])
        self.assertEqual(conf.site, "%s:%d" % (agent.socket.gethostname(),
                                               agent.os.getpid()))

    def test_bad_url(self):
        with self.assertRaises(agent.AppError):
            cfg(c2=["127.0.0.1:9"])

    def test_cli_overrides(self):
        conf = cfg(subnet="127.0.0.0/29", site="127.0.0.1:1")
        self.assertEqual(conf.subnet, "127.0.0.0/29")

    def test_parse_specs(self):
        pairs = agent.parse_host_specs("10.0.0.5, 10.0.0.6:2323", [23, 2323])
        self.assertEqual(pairs, [("10.0.0.5", 23), ("10.0.0.5", 2323),
                                 ("10.0.0.6", 2323)])

    def test_local_specs_excludes_own_site(self):
        conf = cfg(subnet="127.0.0.0/30", site="127.0.0.1:23")
        pairs = agent.local_specs(conf)
        self.assertIn(("127.0.0.2", 23), pairs)
        self.assertNotIn(("127.0.0.1", 23), pairs)


class EnvelopeTests(unittest.TestCase):
    def setUp(self):
        self.conf = cfg()
        self.body = {"ts": int(time.time()), "nonce": "n1", "commands": []}

    def seal(self, body):
        return json.dumps({"sig": agent.sign(self.conf.secret, body),
                           "body": body}).encode()

    def test_accepts_fresh(self):
        self.assertEqual(agent.envelope(self.seal(self.body), self.conf),
                         self.body)

    def test_rejects_replay(self):
        raw = self.seal(self.body)
        agent.envelope(raw, self.conf)
        with self.assertRaises(agent.AppError):
            agent.envelope(raw, self.conf)

    def test_rejects_tamper(self):
        raw = json.loads(self.seal(self.body))
        raw["body"]["commands"] = [{"m": "kill"}]
        with self.assertRaises(agent.AppError):
            agent.envelope(json.dumps(raw).encode(), self.conf)

    def test_rejects_stale(self):
        self.body["ts"] = int(time.time()) - agent.WINDOW - 10
        with self.assertRaises(agent.AppError):
            agent.envelope(self.seal(self.body), self.conf)


class VaultTests(unittest.TestCase):
    def test_order_prefers_wins(self):
        vault = agent.Vault()
        vault.add_user("ceo")
        vault.add_win("root", "toor")
        order = vault.order()
        self.assertEqual(order[0], ("root", "toor"))
        self.assertIn(("ceo", "ceo"), order)
        self.assertEqual(len(order), len(set(order)))

    def test_duplicate_win_moves_to_front(self):
        vault = agent.Vault()
        vault.add_win("a", "1")
        vault.add_win("b", "2")
        vault.add_win("a", "1")
        self.assertEqual(vault.order()[0], ("a", "1"))

    def test_pairs_only_wins(self):
        vault = agent.Vault()
        vault.add_user("user")
        vault.add_win("admin", "admin")
        self.assertEqual(vault.pairs(), [("admin", "admin")])


class DispatchTests(unittest.TestCase):
    def test_command_id_runs_once(self):
        async def scenario():
            worm = agent.Worm(cfg())
            calls = []

            async def fake(worm_, arg):
                calls.append(arg)
                return "ok"

            agent.MODULES["fake"] = fake
            try:
                first = {"id": "c1", "m": "fake", "a": "one"}
                second = {"id": "c2", "m": "fake", "a": "two"}
                await worm.dispatch([first, first])
                await worm.dispatch([first, second])
            finally:
                agent.MODULES.pop("fake")
            return calls

        self.assertEqual(asyncio.run(scenario()), ["one", "two"])


if __name__ == "__main__":
    unittest.main()
