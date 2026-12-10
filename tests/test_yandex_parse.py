import unittest

from dossier import demo
from dossier.sources import yandex


class SerpParse(unittest.TestCase):
    def test_extracts_links_from_data_bem(self):
        rows = yandex.parse_serp(demo.sample_serp())
        urls = [u for u, _, _ in rows]
        self.assertIn("https://vk.com/sergey_v", urls)
        self.assertIn("https://ok.ru/profile/123", urls)

    def test_host_is_stripped(self):
        rows = yandex.parse_serp(demo.sample_serp())
        hosts = {host for _, _, host in rows}
        self.assertIn("vk.com", hosts)

    def test_ignores_yandex_hosts(self):
        page = '<div data-bem=\'{"url":"https://yandex.ru/images/x"}\'>'
        self.assertEqual(yandex.parse_serp(page), [])

    def test_dedups(self):
        page = demo.sample_serp() * 3
        self.assertEqual(len(yandex.parse_serp(page)), 2)

    def test_cbir_id(self):
        self.assertEqual(yandex.parse_cbir_id("...cbir_id=1a2b3c4d5e..."),
                         "1a2b3c4d5e")
        self.assertEqual(yandex.parse_cbir_id("no id here"), "")


if __name__ == "__main__":
    unittest.main()
