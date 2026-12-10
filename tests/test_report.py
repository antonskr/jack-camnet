import json
import unittest

from dossier import demo, model, report
from dossier.net import translate_url


class Report(unittest.TestCase):
    def test_html_escapes_values(self):
        d = demo.build()
        d.add(model.WORK, '<script>alert(1)</script>', "vk")
        page = report.render_html(d)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>alert(1)</script>", page)

    def test_pressure_section_present(self):
        page = report.render_html(demo.build())
        self.assertIn("Точки давления", page)
        self.assertIn("Ольга Волкова", page)

    def test_json_roundtrip(self):
        data = json.loads(report.render_json(demo.build()))
        self.assertEqual(data["subject"]["phone"], "79161234567")
        self.assertTrue(any(f["kind"] == model.SPOUSE for f in data["facts"]))


class TranslateUrl(unittest.TestCase):
    def test_maps_host_and_keeps_query(self):
        url = translate_url("https://api.vk.com/method/users.get?v=5.199")
        self.assertTrue(url.startswith("https://api-vk-com.translate.goog/method/users.get"))
        self.assertIn("v=5.199", url)
        self.assertIn("_x_tr_sl=auto", url)


if __name__ == "__main__":
    unittest.main()
