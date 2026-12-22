from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Callable

EN_RU = dict(zip(
    "`qwertyuiop[]asdfghjkl;'zxcvbnm,./",
    "ёйцукенгшщзхъфывапролджэячсмитьбю.",
))
RU_EN = {value: key for key, value in EN_RU.items()}

DICTIONARY_VERSION = 3
RUSSIAN_ADDITIONS_V2 = frozenset(
    "слова откорректировал откорректировало автоматом чём проблема".split()
)

RUSSIAN_WORDS = frozenset("""
а без более больше будем будет буду бы был была были было быть в вам вас весь вот все всех всё вы где говорит
да даже для до его ей если есть ещё же жизнь за здесь и из или им их к как какая когда кто ли лишь мне может
мы на надо нас не него нет ни них но ну о об он она они от очень по под при про раз разве сам свой себя сейчас
сказал со так также такой там тебя то того тоже только том ты у уже хотя чего человек что чтобы эта эти это этот я
привет пока здравствуйте спасибо пожалуйста добрый доброе утро вечер день ночь время год неделя месяц сегодня
завтра вчера потом снова всегда никогда дом работа работать сделать сделал новый старый хороший плохой большой
маленький первый последний важный нужный другой мир город страна человек люди друг друзья семья имя вопрос ответ
дело место конец начало слово номер пример часть система программа приложение окно файл текст клавиатура раскладка язык
русский английский ошибка проверка настройки правило правила компьютер пользователь пароль почта сообщение проект
открыть закрыть сохранить удалить изменить добавить найти читать написать знать думать хотеть видеть смотреть идти
прийти уйти взять дать получить использовать запустить остановить включить выключить готов правильно неправильно
адрес автор аккаунт анализ архив база бизнес браузер бюджет вариант версия видео встреча группа данные дизайн
документ доступ задача задачи значение изображение инструмент интерфейс информация история канал карта каталог
кнопка код команда комментарий контент копия корзина клиент менеджер меню метод модель монитор мышь набор название
настройка обновление общение объект описание операция отчёт папка память панель параметр печать повтор поиск поле
помощь портфолио письмо план плагин продукт профиль процесс раздел результат ресурс ссылка сервер сервис сеть
служба событие список статистика статус страница сценарий таблица тест уведомление устройство форма формат функция
экран элемент экспорт импорт безопасность подключение копировать вставить вырезать выделить загрузить скачать отправить
получать создать создать создать показать скрыть выбрать переместить обновить проверить исправить заменить переключить
настроить установить запомнить восстановить подключить отключить поддерживать разработать улучшить решить понять
быстрый медленный простой сложный полный пустой общий личный рабочий основной текущий следующий предыдущий доступный
бесплатный платный локальный удалённый ежедневный еженедельный ранний поздний верхний нижний левый правый
понедельник вторник среда четверг пятница суббота воскресенье январь февраль март апрель май июнь июль август сентябрь
октябрь ноябрь декабрь красный синий зелёный жёлтый чёрный белый серый цвет размер ширина высота центр строка столбец
книга музыка фильм фотография новость новости магазин покупка цена деньги оплата заказ доставка поездка дорога машина
школа университет учитель студент урок образование здоровье врач больница спорт еда вода чай кофе завтрак обед ужин
""".split()) | RUSSIAN_ADDITIONS_V2

ENGLISH_WORDS = frozenset("""
a about after again all also am an and any are as at back be because been before but by call can come could day did do
down even first for from get give go good great had has have he hello her here hers him his how i if in into is it its just
know like little look made make man many me more most much my new no not now of old on one only or other our out over people
please right same say see she should so some such take tell than thanks that the their them then there these they thing think
this those time to too two up us use very want was way we well went were what when where which while who why will with work
world would year yes you your morning evening night today tomorrow yesterday week month always never home house computer
keyboard layout language russian english error check settings rule application window file text project open close save delete
change add find read write start stop enable disable ready correct incorrect user password email message system program
address author account analysis archive base business browser budget option version video meeting group data design document
access task tasks value image tool interface information history channel map catalogue catalog button code command comment
content copy trash client manager menu method model monitor mouse set name update communication object description operation
report folder memory panel parameter print repeat search field help portfolio letter plan plugin product profile process section
result resource link server service network event list statistics status page script table test notification device form format
function screen element export import security connection paste cut select download upload send receive create show hide choose
move refresh verify fix replace switch configure install remember restore connect disconnect support develop improve solve
understand fast slow simple difficult full empty general personal working main current next previous available free paid local
remote daily weekly early late top bottom left right monday tuesday wednesday thursday friday saturday sunday january february
march april may june july august september october november december red blue green yellow black white gray grey colour color
size width height centre center row column book music film movie photo photograph news shop store purchase price money payment
order delivery trip road car school university teacher student lesson education health doctor hospital sport food water tea coffee
breakfast lunch dinner
""".split())

SHORT_RUSSIAN_DEFAULTS = frozenset(word for word in RUSSIAN_WORDS if len(word) <= 2)
SHORT_ENGLISH_DEFAULTS = frozenset(word for word in ENGLISH_WORDS if len(word) <= 2)
RUSSIAN_WORDS = RUSSIAN_WORDS - SHORT_RUSSIAN_DEFAULTS
ENGLISH_WORDS = ENGLISH_WORDS - SHORT_ENGLISH_DEFAULTS


def translate_layout(text: str, target: str) -> str:
    mapping = EN_RU if target == "ru" else RU_EN
    result = []
    for char in text:
        lower = char.lower()
        translated = mapping.get(lower, char)
        result.append(translated.upper() if char.isupper() and translated.isalpha() else translated)
    return "".join(result)


def _parse_dictionary(data) -> tuple[set[str], set[str]]:
    if not isinstance(data, dict) or not isinstance(data.get("ru"), list) or not isinstance(data.get("en"), list):
        raise ValueError("Ожидаются списки «ru» и «en»")
    russian = {item.strip().casefold() for item in data["ru"] if isinstance(item, str) and item.strip()}
    english = {item.strip().casefold() for item in data["en"] if isinstance(item, str) and item.strip()}
    return russian, english


def read_dictionary(path: Path) -> tuple[set[str], set[str]]:
    return _parse_dictionary(json.loads(path.read_text(encoding="utf-8-sig")))


def write_dictionary(path: Path, russian: set[str], english: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": DICTIONARY_VERSION,
        "description": "Добавляйте отдельные слова без пробелов в списки ru и en. Изменения применяются автоматически.",
        "ru": sorted(russian), "en": sorted(english),
    }
    fd, temporary = tempfile.mkstemp(prefix="dictionary-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Dictionary:
    def __init__(self, path: Path | None = None, on_error: Callable[[str], None] | None = None):
        self.path = path
        self.on_error = on_error or (lambda text: None)
        self.russian = set(RUSSIAN_WORDS)
        self.english = set(ENGLISH_WORDS)
        self._mtime_ns: int | None = None
        if path:
            self.reload(force=True)

    def reload(self, force: bool = False) -> bool:
        if not self.path:
            return False
        try:
            if not self.path.exists():
                self._write(RUSSIAN_WORDS, ENGLISH_WORDS)
            mtime = self.path.stat().st_mtime_ns
            if not force and mtime == self._mtime_ns:
                return False
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
            russian, english = _parse_dictionary(data)
            version = data.get("version", 1)
            if not isinstance(version, int) or isinstance(version, bool):
                version = 1
            if version < DICTIONARY_VERSION:
                if version < 2:
                    russian |= RUSSIAN_ADDITIONS_V2
                if version < 3:
                    russian -= SHORT_RUSSIAN_DEFAULTS
                    english -= SHORT_ENGLISH_DEFAULTS
                self._write(russian, english)
                mtime = self.path.stat().st_mtime_ns
            self._mtime_ns = mtime
            self.russian, self.english = russian, english
            return True
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
            self.on_error(f"Словарь не загружен: {error}. Используется предыдущая версия.")
            return False

    def save(self, russian: set[str], english: set[str]) -> None:
        if not self.path:
            raise OSError("Путь к файлу словаря не задан")
        self._write(russian, english)
        self.reload(force=True)

    def _write(self, russian, english) -> None:
        write_dictionary(self.path, set(russian), set(english))


_default_dictionary = Dictionary()


def correction_for(word: str, dictionary: Dictionary | None = None) -> tuple[str, str] | None:
    if len(word) < 2:
        return None
    dictionary = dictionary or _default_dictionary
    for target, source_words, target_words in (
        ("ru", dictionary.english, dictionary.russian),
        ("en", dictionary.russian, dictionary.english),
    ):
        converted = translate_layout(word, target)
        if converted.casefold() in target_words and word.casefold() not in source_words:
            return converted, target
    return None
