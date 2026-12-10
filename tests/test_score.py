import unittest

from dossier import demo, model, score
from dossier.model import Dossier, Subject


def profile(d, name="", city="", phone=None, uid=1):
    return d.add(model.PROFILE, f"https://vk.com/id{uid}", "vk",
                 confidence=0.6, note=name,
                 data={"uid": uid, "name": name, "city": city, "phone": phone})


class Ranking(unittest.TestCase):
    def setUp(self):
        self.d = Dossier(Subject(phone="79161234567", name="Сергей Волков",
                                 city="Москва"))

    def test_full_match_beats_namesake(self):
        good = profile(self.d, "Сергей Волков", "Москва", "+79161234567", 1)
        namesake = profile(self.d, "Сергей Волков", "Омск", None, 2)
        blank = profile(self.d, "", "Москва", None, 3)
        ranked = [f.value for _, f in score.rank([namesake, blank, good], self.d)]
        self.assertEqual(ranked[0], good.value)
        self.assertEqual(ranked[-1], blank.value)

    def test_face_match_alone_is_not_top(self):
        photo = self.d.add(model.PHOTO_MATCH, "https://ok.ru/1", "yandex",
                           confidence=0.7, data={"host": "ok.ru"})
        good = profile(self.d, "Сергей Волков", "Москва", "+79161234567", 1)
        ranked = [f.value for _, f in score.rank([photo, good], self.d)]
        self.assertEqual(ranked[0], good.value)

    def test_verdicts_ascend(self):
        self.assertIn("наверняка", score.verdict(80))
        self.assertIn("вероятно", score.verdict(50))
        self.assertIn("однофамилец", score.verdict(10))

    def test_demo_report_has_pressure(self):
        d = demo.build()
        labels = [label for label, _ in d.pressure()]
        self.assertIn("жена/партнёр", labels)


if __name__ == "__main__":
    unittest.main()
