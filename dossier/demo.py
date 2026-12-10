"""Demo dossier with fixed facts, for trying the report without network."""
from . import model
from .model import Dossier, Subject


def build():
    subject = Subject(phone="79161234567", name="Сергей В.", city="Москва")
    d = Dossier(subject)
    d.add(model.REGION, "Москва", "паспорт номера", confidence=0.6,
          note="блок 916, регион выдачи")
    d.add(model.OPERATOR, "МТС", "паспорт номера", confidence=0.6)
    d.add(model.MESSENGER, "https://t.me/sergey_v", "telegram", url="https://t.me/sergey_v",
          confidence=0.9, note="Сергей Волков")
    d.add(model.PROFILE, "https://vk.com/sergey_v", "vk", url="https://vk.com/sergey_v",
          confidence=0.8, note="Сергей Волков",
          data={"uid": 1001, "name": "Сергей Волков", "city": "Москва",
                "age": 38, "phone": "+79161234567"})
    d.add(model.WORK, "Сбербанк, ведущий инженер", "vk", url="https://vk.com/sergey_v",
          confidence=0.6)
    d.add(model.SPOUSE, "Ольга Волкова", "vk", url="https://vk.com/olga_v",
          confidence=0.55, note="муж/жена", data={"uid": 1002})
    d.add(model.CITY, "Москва", "vk", confidence=0.4)
    for name, uid in (("Игорь Петров", 1003), ("Анна Смирнова", 1004)):
        d.add(model.FRIEND, name, "vk", url=f"https://vk.com/id{uid}", confidence=0.4)
    d.add(model.GROUP, "Автолюбители Москвы", "vk", url="https://vk.com/club1",
          confidence=0.3)
    d.add(model.NOTE, "демо-режим: данные вымышленные", "demo", confidence=1.0)
    return d


def sample_serp():
    """Trimmed Yandex serp snippet, used by tests."""
    return """
    <div class="serp-item" data-bem='{"serp-item":{"snippet":{"title":"Сергей В.","url":"https:\\/\\/vk.com\\/sergey_v"},"origUrl":"https:\\/\\/vk.com\\/sergey_v"}}'></div>
    <div class="serp-item" data-bem='{"serp-item":{"snippet":{"title":"Фото","url":"https:\\/\\/ok.ru\\/profile\\/123"},"origUrl":"https:\\/\\/ok.ru\\/profile\\/123"}}'></div>
    """
