"""Small multinomial Naive Bayes model trained on synthetic shop-floor text."""

import math
import re
from collections import Counter

from oee.domain.shift import Category

TRAINING_TEXTS: dict[Category, tuple[str, ...]] = {
    "breakdown": (
        "Гидросистема теряет давление, насос издаёт шум",
        "Давление в гидравлическом контуре упало ниже уставки",
        "Датчик обнаружил падение давления в магистрали",
        "Заменили уплотнение и устранили течь рабочего масла",
        "Устранение течи в шланге, после ремонта проверили запуск",
        "Вышел из строя датчик зоны нагрева, потребовался ремонт",
        "Аварийное отключение насоса, повреждён привод",
        "Обрыв цепи термопары вызвал остановку привода",
    ),
    "changeover": (
        "По плану проводится смена формы для новой партии",
        "Демонтировали старую форму и установили другую оснастку",
        "Переналадка оборудования под выпуск нового изделия",
        "Оператор загрузил настройки другой пресс-формы",
        "Программа переведена на изготовление другой модели",
        "Начали плановую замену формы и настройку параметров",
        "Смена оснастки завершилась, сняли пробную деталь",
        "Станок готовится к смене изделия, регулировка формы",
    ),
    "material": (
        "Датчик показывает низкий уровень сырья в загрузочном бункере",
        "Достигнут нижний порог уровня гранулята в бункере",
        "Бункер опустел, подача полимера прекратилась",
        "Ждали поставку сырья со склада, гранул не хватало",
        "Подвезли мешок гранулята и загрузили материал",
        "Новую партию гранул доставили в цех и возобновили выпуск",
        "Остановка насоса подачи из-за отсутствия материала в бункере",
        "Подача не запущена, гранулы на участок ещё не подвезли",
    ),
    "other": (
        "Перерыв по команде старшего смены, ожидание разрешения",
        "Станок недоступен из-за сбоя внешней сети питания цеха",
        "Приостановили выпуск для инструктажа по охране труда",
        "Проверка образцов ОТК, ждём разрешения продолжить",
        "Уборка участка после проверки инспектором",
        "Отсутствует оператор, пост временно закрыт",
        "Цех остановлен из-за отключения внешнего электроснабжения",
        "Ожидаем согласования выпуска от отдела контроля качества",
        "Пересчёт тары по запросу отдела качества",
        "По просьбе проверяющего пересчитывали тару",
    ),
}

IGNORED = {
    "после", "перед", "только", "станок", "остановку", "остановка", "станка",
    "нужно", "очень", "было", "стало", "когда", "оператор", "время", "работа",
}


def features(text: str) -> set[str]:
    words = re.findall(r"[а-яё]{4,}", text.lower().replace("ё", "е"))
    return {word[:5] for word in words if word not in IGNORED}


class NaiveBayes:
    def __init__(self, samples: dict[Category, tuple[str, ...]]) -> None:
        self.counts: dict[Category, Counter[str]] = {
            category: Counter(feature for phrase in phrases for feature in features(phrase))
            for category, phrases in samples.items()
        }
        self.vocabulary = set().union(*self.counts.values())
        self.totals = {category: sum(counts.values()) for category, counts in self.counts.items()}
        sample_count = sum(len(phrases) for phrases in samples.values())
        self.priors = {category: math.log(len(phrases) / sample_count) for category, phrases in samples.items()}

    def predict(self, text: str) -> Category | None:
        # Для подсказки нужны хотя бы два знакомых признака и уверенность от 55 %.
        # Слабый сигнал оставляем без версии: «Иное» тоже требует признаков конкретной причины.
        observed = sorted(features(text) & self.vocabulary)
        if len(observed) < 2:
            return None

        scores = {
            category: self.priors[category] + sum(
                math.log((counts[feature] + 1) / (self.totals[category] + len(self.vocabulary)))
                for feature in observed
            )
            for category, counts in self.counts.items()
        }
        winner = max(scores, key=lambda category: scores[category])
        confidence = 1 / sum(math.exp(score - scores[winner]) for score in scores.values())
        return winner if confidence >= 0.55 else None


MODEL = NaiveBayes(TRAINING_TEXTS)
