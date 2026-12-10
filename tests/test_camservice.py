import json
import os
import unittest

import camcollect  # noqa: F401  (keeps import graph warm)
import camservice
from worm import lab


class Pairs(unittest.TestCase):
    def test_vendor_first(self):
        cam = {"label": "XiongMai DVR", "kind": "jpeg", "svc_banner": ""}
        pairs = camservice.pairs_for(cam)
        self.assertEqual(pairs[0], ("root", "xmhdipc"))
        self.assertIn(("admin", "admin"), pairs)

    def test_generic_without_vendor(self):
        cam = {"label": "живая камера", "kind": "jpeg", "svc_banner": ""}
        self.assertEqual(camservice.pairs_for(cam)[:2], [("root", "root"), ("admin", "admin")])

    def test_caps_helpers(self):
        caps = json.dumps({"tools": "busybox wget", "tmp": "/dev/shm", "uid": "0"})
        self.assertTrue(camservice.has_stage(caps))
        self.assertTrue(camservice.has_stage(json.dumps({"tools": "busybox", "tmp": "/tmp", "uid": "0"})))
        self.assertFalse(camservice.has_stage(json.dumps({"tools": "wget", "tmp": "", "uid": "0"})))
        self.assertEqual(camservice.text(caps, "uid"), "0")
        self.assertEqual(camservice.text("broken", "uid"), "")


class Live(unittest.TestCase):
    """Login and capability recon against a lab victim on a random port."""

    @classmethod
    def setUpClass(cls):
        cls.box = lab.Lab(3, 2300, "/tmp/camsvc-victims").start()

    @classmethod
    def tearDownClass(cls):
        cls.box.close()

    def test_probe_finds_shell(self):
        port, user, _ = self.box.passwords()[0]
        cam = {"host": "127.0.0.1", "label": "", "kind": "jpeg", "svc_banner": ""}
        res = camservice.probe(cam, [port], tries=3)
        self.assertEqual(res["result"], f"{user}@{port}", res)
        self.assertEqual(res["shell"], 1)
        caps = json.loads(res["caps"])
        self.assertEqual(caps["uid"].strip(), str(os.geteuid()))
        self.assertTrue(caps["arch"].strip())
        self.assertTrue(camservice.has_stage(res["caps"]))

    def test_probe_no_port(self):
        cam = {"host": "127.0.0.1", "label": "", "kind": "jpeg", "svc_banner": ""}
        res = camservice.probe(cam, [1], tries=1)
        self.assertEqual(res["result"], "no ports")
        self.assertEqual(res["shell"], 0)


if __name__ == "__main__":
    unittest.main()
