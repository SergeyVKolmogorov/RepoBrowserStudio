# Участие в разработке

Нужен Python 3.10+. Основной запуск использует стандартную библиотеку. Сначала создайте копию библиотеки, работайте с тестовыми данными и не используйте реальные токены в тестовых фикстурах.

## Модульные проверки

```bash
python3 -m unittest discover -s tests_studio -p 'test_*.py' -v
```

## Браузерные проверки разработчика

Дополнительная зависимость нужна только тестам. Версии зависимостей для разработки указаны в requirements-dev.txt; на другой ОС может потребоваться настройка браузера.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python tests_studio/browser_smoke.py
python tests_studio/browser_library.py
python tests_studio/browser_paths.py
```

На Linux для системных библиотек Chromium может потребоваться `python -m playwright install --with-deps chromium` с соответствующими правами. На Windows активируйте `.venv\Scripts\activate` и используйте синтаксис своей оболочки.

GitHub API в тестах моделируется; успешные тесты не доказывают живую совместимость каждого endpoint. В PR опишите задачу, изменённое поведение, проверки и риски миграции. Не заявляйте неподтверждённые прогоны Windows/macOS или реальные публикации. Не добавляйте рабочую библиотеку и личные настройки.
