# Работа над ShiftPulse OEE

За основу берите актуальную ветку `main`. В описании изменения укажите, какую задачу решает ветка, что меняется в поведении и как это проверить. Задачи S01 и их критерии собраны в [плане первого этапа](PLAN.md).

## Проверки перед отправкой изменений

Поднимите стенд по [README](README.md). Из корня проекта запустите тесты бэкенда и проверку доступности смены.

```powershell
docker compose exec -T api python -m pytest -q -p no:cacheprovider
python scripts/verify_demo.py
python scripts/qa_api.py --url http://127.0.0.1:8080
```

Последняя команда проверяет публичный HTTP-контракт через Nginx. Интерактивно выполнить операцию для S01 можно в [Swagger UI](http://127.0.0.1:8080/docs/).

Сборка образа `web` проверяет типы TypeScript и собирает Vue. Если меняли интерфейс или его зависимости, пересоберите образ.

```powershell
docker compose build web
```

Если меняли приём станочных событий или эмулятор, на тестовом стенде проверьте повторную доставку и параллельные запросы, затем прогоните S01. Обе проверки создают собственные прогоны. Пример для PowerShell использует порт стенда по умолчанию.

```powershell
Get-Content -Raw -Encoding utf8 scripts/qa_replay.py | docker compose exec -T api python -
docker compose --profile demo run --rm -e REPLAY_SPEED=4800 replay
python scripts/verify_demo.py --replay
```

В [GitHub Actions](.github/workflows/ci.yml) сборка Compose, тесты и сквозная проверка запускаются на `push` и `pull_request`. Локальные значения окружения и секреты хранятся в `.env` и `.secrets/`. В Git входят образец `.env.example` и синтетические CSV из `data/basic/S01` и `data/advanced`.

## Проверка интерфейса в Chromium

Браузерный тест использует настоящие API и PostgreSQL, меняет решения мастера и запускает новый прогон эмулятора. Для проверки рядом с демонстрацией на Windows запустите отдельный Compose-проект из корня репозитория.

```powershell
./scripts/prepare-demo.ps1
$env:OEE_WEB_PORT = '18081'
$env:OEE_CLASSIFIER = 'local'
docker compose -p shiftpulse-ui-test up --build -d --wait
npm ci --prefix scripts/browser
npm --prefix scripts/browser run browser:install
npm --prefix scripts/browser test -- --project shiftpulse-ui-test
docker compose -p shiftpulse-ui-test stop
Remove-Item Env:OEE_WEB_PORT
Remove-Item Env:OEE_CLASSIFIER
```
