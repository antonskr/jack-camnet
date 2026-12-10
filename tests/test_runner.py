import base64
import os
import tempfile
import time
import unittest

from dossier import runner


def payload(**kw):
    base = {"phone": "8 916 123-45-67", "sources": ["phone"], "net": "auto"}
    base.update(kw)
    return base


class Config(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_normalizes_phone(self):
        cfg = runner.Config.from_payload(payload(), self.tmp)
        self.assertEqual(cfg.phone, "79161234567")

    def test_needs_something(self):
        with self.assertRaises(runner.ConfigError):
            runner.Config.from_payload({"sources": ["phone"]}, self.tmp)

    def test_bad_phone(self):
        with self.assertRaises(runner.ConfigError):
            runner.Config.from_payload(payload(phone="12345"), self.tmp)

    def test_vk_without_token(self):
        env = os.environ.pop("VK_TOKEN", None)
        try:
            with self.assertRaises(runner.ConfigError):
                runner.Config.from_payload(payload(sources=["vk"]), self.tmp)
        finally:
            if env:
                os.environ["VK_TOKEN"] = env

    def test_yandex_without_photo(self):
        with self.assertRaises(runner.ConfigError):
            runner.Config.from_payload(payload(sources=["yandex"]), self.tmp)

    def test_proxy_mode_needs_proxy(self):
        with self.assertRaises(runner.ConfigError):
            runner.Config.from_payload(payload(net="proxy"), self.tmp)

    def test_unknown_source(self):
        with self.assertRaises(runner.ConfigError):
            runner.Config.from_payload(payload(sources=["nope"]), self.tmp)

    def test_timeout_is_clamped(self):
        cfg = runner.Config.from_payload(payload(timeout=999), self.tmp)
        self.assertEqual(cfg.timeout, 120.0)

    def test_photo_is_saved(self):
        blob = base64.b64encode(b"\xff\xd8\xff fake jpeg").decode()
        cfg = runner.Config.from_payload(
            payload(phone="", name="Иван", sources=["phone"],
                    photo_data="data:image/jpeg;base64," + blob), self.tmp)
        self.assertTrue(os.path.exists(cfg.photo))

    def test_broken_photo(self):
        with self.assertRaises(runner.ConfigError):
            runner.Config.from_payload(payload(photo_data="data:image/jpeg;base64,@@@"),
                                       self.tmp)

    def test_phone_source_dropped_without_phone(self):
        cfg = runner.Config.from_payload(payload(phone="", name="Иван"), self.tmp)
        self.assertNotIn("phone", cfg.sources)


class Execution(unittest.TestCase):
    def test_phone_run_finishes_with_facts(self):
        cfg = runner.Config.from_payload(payload(), tempfile.mkdtemp())
        run = runner.Run(cfg, tempfile.mkdtemp()).start()
        deadline = time.time() + 5
        while run.status not in ("done", "failed") and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(run.status, "done")
        snap = run.snapshot()
        self.assertTrue(any(f["kind"] == "region" for f in snap["facts"]))
        self.assertEqual(snap["subject"]["phone"], "79161234567")

    def test_events_stream_ends(self):
        cfg = runner.Config.from_payload(payload(), tempfile.mkdtemp())
        run = runner.Run(cfg, tempfile.mkdtemp()).start()
        kinds = [e["kind"] for e in run.follow()]
        self.assertIn("source_start", kinds)
        self.assertEqual(kinds[-1], "end")

    def test_run_is_stored(self):
        store = tempfile.mkdtemp()
        cfg = runner.Config.from_payload(payload(), tempfile.mkdtemp())
        run = runner.Run(cfg, store).start()
        for _ in run.follow():
            pass
        self.assertTrue(os.path.exists(os.path.join(store, run.id + ".json")))


if __name__ == "__main__":
    unittest.main()
