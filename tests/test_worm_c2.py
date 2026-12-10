import hashlib
import hmac
import json
import tempfile
import time
import unittest

from worm import c2


SECRET = b"k" * 16


class Commands(unittest.TestCase):
    def setUp(self):
        self.state = c2.State(SECRET)

    def register(self, site="10.0.0.5:23", hit=None):
        return self.state.register({
            "site": site, "info": {"user": "root", "os": "Linux"},
            "nonce": "n" + site, "found": [{"site": site, "result": "infected",
                                            "user": "root"}] if hit else []})

    def test_register_and_drain(self):
        site, queued = self.register(hit=True)
        self.assertEqual(queued, [])
        self.state.command(site, "shell", "id")
        _, queued = self.register(hit=True)
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["m"], "shell")
        row = self.state.snapshot()["hosts"][0]
        self.assertEqual(row["hit"], site + ":root")
        self.assertEqual(row["info"]["user"], "root")
        self.assertEqual(self.state.drain(site), [])

    def test_broadcast_reaches_everyone(self):
        self.state.command("", "ping", "")
        _, first = self.register("10.0.0.5:23")
        _, second = self.register("10.0.0.6:23")
        self.assertEqual(first[0]["m"], "ping")
        self.assertEqual(second[0]["m"], "ping")

    def test_expired_commands_are_dropped(self):
        self.state.command("10.0.0.5:23", "shell", "id")
        self.state.queue["10.0.0.5:23"][0]["exp"] = time.time() - 1
        _, queued = self.register()
        self.assertEqual(queued, [])

    def test_unknown_module(self):
        with self.assertRaises(ValueError):
            self.state.command("", "nope", "")

    def test_envelope_signature(self):
        raw = self.state.sealed([{"m": "ping", "a": ""}])
        packet = json.loads(raw)
        want = hmac.new(SECRET, json.dumps(packet["body"], sort_keys=True,
                                          separators=(",", ":")).encode(),
                        hashlib.sha256).hexdigest()
        self.assertEqual(packet["sig"], want)

    def test_dead_drop_is_written_signed(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.state.dead_drop = tmp + "/drop.json"
            self.state.command("", "ping", "")
            with open(self.state.dead_drop, "rb") as handle:
                packet = json.loads(handle.read())
            self.assertEqual(packet["body"]["commands"][0]["m"], "ping")
            self.assertTrue(packet["sig"])

    def test_snapshot_sorted_by_activity(self):
        self.register("10.0.0.1:23")
        self.register("10.0.0.2:23")
        self.state.hosts["10.0.0.1:23"]["last"] = time.time() + 5
        sites = [row["site"] for row in self.state.snapshot()["hosts"]]
        self.assertEqual(sites[0], "10.0.0.1:23")


if __name__ == "__main__":
    unittest.main()
