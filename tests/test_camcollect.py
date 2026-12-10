import os
import tempfile
import unittest

import camcollect
import camstore

PAGE = '''
<div class="thumbnail-item">
  <img id="image1012115" src="http://94.45.208.126:8082/cgi-bin/snapshot.cgi?COUNTER"
       title="Live camera Ninivision in Dolgoprudnyy, Russian Federation" alt="">
</div>
<div class="thumbnail-item">
  <img id="image1012102" src="http://194.186.159.41:522/cgi-bin/snapshot.cgi?COUNTER"
       title="Live camera Ninivision in Moscow, Russian Federation" alt="">
</div>
<img src="http://94.45.208.126:8082/cgi-bin/snapshot.cgi?COUNTER" title="duplicate">
<img src="https://example.com/x.jpg">
'''


class Parse(unittest.TestCase):
    def test_rows(self):
        rows = camcollect.parse_list(PAGE)
        self.assertEqual([r["host"] for r in rows], ["94.45.208.126", "194.186.159.41"])
        self.assertEqual(rows[0]["port"], 8082)
        self.assertEqual(rows[0]["id"], "94-45-208-126-8082")
        self.assertEqual(rows[0]["path"], "/cgi-bin/snapshot.cgi")
        self.assertEqual(rows[0]["city"], "Dolgoprudnyy")
        self.assertIn("Ninivision", rows[0]["label"])
        self.assertEqual(rows[0]["kind"], "jpeg")
        self.assertTrue(rows[0]["source"].startswith("insecam/"))

    def test_clean_url(self):
        self.assertEqual(camcollect.clean_url("http://h/x?COUNTER"), "http://h/x")
        self.assertEqual(camcollect.clean_url("http://h/x?command=snap&amp;COUNTER"),
                         "http://h/x?command=snap")
        self.assertEqual(camcollect.clean_url("http://h/x.jpg?rnd=123"), "http://h/x.jpg")

    def test_kind(self):
        self.assertEqual(camcollect.kind_of("http://h:80/mjpg/video.mjpg"), "mjpeg")
        self.assertEqual(camcollect.kind_of("http://h:80/cgi-bin/snapshot.cgi"), "jpeg")


class Store(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.con = camstore.connect(os.path.join(self.dir, "t.db"))

    def row(self, n=1, host="1.2.3.4"):
        return {"id": f"{host}-80", "host": host, "port": 80,
                "url": f"http://{host}/x.jpg", "kind": "jpeg", "label": "t"}

    def test_upsert_once(self):
        self.assertEqual(camstore.upsert(self.con, self.row()), 1)
        self.assertEqual(camstore.upsert(self.con, self.row()), 0)
        camstore.mark(self.con, "1.2.3.4-80", "open", "", 0)
        camstore.set_geo(self.con, "1.2.3.4-80", {"country": "Russia", "city": "Perm"})
        self.assertEqual(camstore.count(self.con, country="Russia"), 1)
        self.assertEqual(camstore.count(self.con, country="Ukraine"), 0)

    def test_mark_thumb_and_page(self):
        camstore.upsert(self.con, self.row())
        camstore.mark(self.con, "1.2.3.4-80", "open", "image/jpeg", 0, b"\xff\xd8a\xff\xd9")
        cam = camstore.get(self.con, "1.2.3.4-80")
        self.assertEqual(cam["state"], "open")
        self.assertTrue(cam["shot"].endswith(".jpg"))
        self.assertTrue(os.path.exists(camstore.thumb_path("1.2.3.4-80")))
        self.assertEqual(len(camstore.page(self.con)), 1)
        self.assertEqual(len(camstore.page(self.con, "dead")), 0)

    def test_due_prefers_new(self):
        camstore.upsert(self.con, self.row())
        self.assertEqual(len(camstore.due(self.con, 10, every=3600)), 1)
        camstore.mark(self.con, "1.2.3.4-80", "open", "", 0)
        self.assertEqual(len(camstore.due(self.con, 10, every=3600)), 0)

    def test_dup_hidden_from_default_list(self):
        camstore.upsert(self.con, self.row())
        camstore.mark(self.con, "1.2.3.4-80", "dup", "same frame", 0)
        self.assertEqual(camstore.count(self.con), 0)
        self.assertEqual(camstore.count(self.con, "dup"), 1)


if __name__ == "__main__":
    unittest.main()
