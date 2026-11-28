# Работа над ShiftPulse OEE

За основу берите актуальную ветку `main`. В описании изменения укажите, какую задачу решает ветка, что меняется в поведении и как это проверить. Задачи S01 и их критерии собраны в [плане первого этапа](PLAN.md).

## Проверки перед отправкой изменений

Поднимите стенд по [README](README.md). Из корня проекта запустите тесты бэкенда и проверку доступности смены.

```powershell
docker compose exec -T api python -m pytest -q -p no:cacheprovider
python scripts/verify_demo.py
```

Сборка образа `web` проверяет типы TypeScript и собирает Vue. Если меняли интерфейс или его зависимости, пересоберите образ.

```powershell
docker compose build web
```

Если меняли приём станочных событий или эмулятор, прогоните S01 и проверьте итоги.

```powershell
docker compose --profile demo run --rm -e REPLAY_SPEED=4800 replay
python scripts/verify_demo.py --replay
```

В [GitHub Actions](.github/workflows/ci.yml) сборка Compose, тесты и сквозная проверка запускаются на `push` и `pull_request`. Локальные значения окружения и секреты хранятся в `.env` и `.secrets/`. В Git входят их образец `.env.example` и семь синтетических CSV S01.
