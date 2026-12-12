# AI дайджест и SOC-дайджест

Два ежедневных русскоязычных дайджеста с картинками и видео из первоисточников:

- **AI дайджест** — https://gram-dev.github.io/ai-digest/ — «Мнения → Новости → Интересные гайды».
- **SOC-дайджест** — https://gram-dev.github.io/ai-digest/soc/ — для будущего аналитика SOC первой линии: угрозы и инциденты с блоком «Глазами SOC» (техники MITRE ATT&CK, какие логи смотреть), уязвимости дня, инструменты, разбор дня с примером запроса для SIEM, термины, вопрос для самопроверки. Все разборы и термины копятся в **базе знаний**: https://gram-dev.github.io/ai-digest/soc/knowledge.html

## Как это работает

Ключ API не нужен, всё бесплатно:

1. **Каждое утро запускаются две задачи в Claude** (по расписанию, в рамках подписки): AI-дайджест в 06:04 и SOC-дайджест в 06:08 по Бангкоку (Asia/Bangkok), к 7:00 оба уже на сайте. Claude ищет новости за последние сутки, находит первоисточник каждой, пишет заметки своими словами и подбирает ссылки на картинки и видео. Готовый выпуск он коммитит в `data/issues/` (AI) или `data/soc/` (SOC). Инструкции для Claude — `prompts/daily-task.md` и `prompts/soc-task.md`.
2. **GitHub Actions** (`.github/workflows/site.yml`) на каждый коммит:
   - открывает страницы первоисточников и берёт оттуда картинку (`og:image`) и видео (YouTube, Vimeo, `<video>`, пост в X), если Claude их не указал;
   - собирает статический сайт: главная со свежим выпуском и архивом, страница каждого выпуска, RSS (`feed.xml`);
   - публикует его на GitHub Pages.

Картинки и видео не копируются в репозиторий: они вставлены ссылками и показываются с сайтов-источников. Ролики YouTube загружаются по клику, посты из X встраиваются официальным виджетом. Если источник удалит картинку, в архиве она просто исчезнет, пустой рамки не будет.

Для новостей о конкретном человеке и для первоисточников, где обложка — фото человека, картинка не берётся. Видео из первоисточника при этом остаётся.

## Отдельные страницы

Всё, что лежит в папке `pages/`, публикуется на сайте как есть: `pages/<имя>/index.html` открывается по адресу `https://gram-dev.github.io/ai-digest/<имя>/`.

- **Гаргантюа** — трассировка лучей вокруг вращающейся чёрной дыры на WebGL 2: https://gram-dev.github.io/ai-digest/gargantua/ — выбор версии и сравнение рядом (`#compare`).
  - Версия 1 — Fable 5.2 extra, 08.12.26: https://gram-dev.github.io/ai-digest/gargantua/v1/
  - Версия 2 — GPT 6.3 Astra Max, 13.12.26: https://gram-dev.github.io/ai-digest/gargantua/v2/
    - Ответвление: двойная чёрная дыра, 13.12.26: https://gram-dev.github.io/ai-digest/gargantua/v2/binary/

## Что можно менять

- **Темы, объём и стиль выпуска** — `prompts/daily-task.md` (AI) и `prompts/soc-task.md` (SOC). Это обычный текст: например, «больше про open-source модели» или «в разборе дня чаще давать запросы на SPL».
- **Оформление** — `templates/` (HTML-шаблоны Jinja2) и `static/style.css`. Сайт пересоберётся после коммита.
- **Название сайта** — переменная репозитория `DIGEST_TITLE` (*Settings → Secrets and variables → Actions → Variables*).
- **Время выпуска** — в настройках задачи по расписанию в Claude.

## Команды

```bash
pip install -r requirements.txt

python -m digest recent             # что было в последних выпусках, номер следующего
python -m digest add draft.json     # проверить черновик выпуска и сохранить в data/issues
python -m digest --channel soc recent           # то же для SOC (+ разборы и термины, которые уже были)
python -m digest --channel soc add draft.json   # сохранить SOC-выпуск в data/soc
python -m digest enrich             # найти картинки и видео (нужен интернет без ограничений)
python -m digest build              # собрать сайт в папку site/ (оба раздела)
python -m digest media https://...  # показать, какие картинку и видео приложение найдёт на странице
```

Тесты: `pip install pytest && python -m pytest`.

## Если что-то не работает

- **Сайт не открывается.** *Settings → Pages → Build and deployment → Source* должно быть **GitHub Actions**. Проверьте вкладку *Actions*: последний запуск «Сборка сайта» должен быть зелёным.
- **Нет нового выпуска.** Посмотрите итог последнего запуска задачи в Claude: там написано, на каком шаге возникла проблема.
- **Пересобрать медиа для всех выпусков:** *Actions → Сборка сайта → Run workflow*, галочка «Заново поискать картинки и видео во всех выпусках».

## Режим с Claude API (необязательно)

Тот же выпуск можно собирать без задачи в Claude — напрямую через Claude API с веб-поиском (`digest/collect.py`, команда `python -m digest run`). Нужен ключ `ANTHROPIC_API_KEY` и `pip install -r requirements-api.txt`. Ориентировочная цена на Sonnet 5.5 — $1–5 за выпуск.

## Структура

```
prompts/daily-task.md   инструкция для ежедневной задачи Claude (AI)
prompts/soc-task.md     инструкция для ежедневной задачи Claude (SOC)
data/issues/            выпуски AI, по файлу на день
data/soc/               выпуски SOC
examples/               образец выпуска
digest/
  schema.py             формат AI-выпуска и проверка черновика
  soc_schema.py         формат SOC-выпуска (ATT&CK, CVE/БДУ, разбор, термины, вопрос)
  media.py              картинки и видео со страниц первоисточников
  render.py             сайт и RSS
  storage.py            архив, нумерация, защита от повторов
  main.py               командная строка
  collect.py            режим с Claude API
  telegram.py           анонс в Telegram (необязательно)
templates/, templates/soc/, static/   оформление
.github/workflows/site.yml  сборка и публикация на GitHub Pages
```
