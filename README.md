# Shorts Factory: 3 ролика в день силами агентов

Автоматический конвейер для YouTube Shorts и TikTok. Формат повторяет
@RicksClips3000 (60-секундные истории «над ним смеялись → оказался прав → вот
настоящая наука»), но истории и картинки каждый раз новые: чужие ролики не
перезаливаются.

## Агенты

| # | Агент | Файл | Когда работает | Что делает |
|---|-------|------|----------------|-----------|
| 1 | Бренд-дизайнер | `agents/brand_agent.py` | по кнопке | название, описание, bio, аватар, баннер → `brand/` |
| 2 | Аналитик | `agents/analyst_agent.py` | каждый понедельник | изучает референс-канал и наш канал, обновляет `data/style_guide.json` и банк тем `data/topic_bank.json` |
| 3 | Репликатор | `agents/writers.py → replicator()` | ~2 из 3 роликов | пишет сценарий строго по выигрышной формуле на тему от аналитика |
| 4 | Креатор | `agents/writers.py → creator()` | ~1 из 3 роликов | придумывает свои темы и серии (`data/creator_notebook.json`) |
| 5 | Оформитель канала | `agents/channel_agent.py` | по кнопке | переоформляет существующий YouTube-канал: описание, ключевые слова, баннер, название, плейлист (доступ: `YOUTUBE_ACCESS.md`) |
| – | Аниматор | `agents/animator.py` | каждый ролик | рисует и анимирует белоголовых мультяшных персонажей поверх ИИ-фонов |
| – | Продюсер | `agents/producer.py` | каждый ролик | голос ElevenLabs → картинки → монтаж 1080x1920 с субтитрами |
| – | Публикатор | `agents/publisher.py` | каждый ролик | YouTube, TikTok (черновик), Telegram |
| – | Оркестратор | `agents/run_daily.py` | 3 раза в день | выбирает агента, запускает цепочку, ведёт `data/history.json`, чтобы темы не повторялись |

Расписание лежит в `.github/workflows/produce.yml`: 14:07, 18:07 и 22:07 UTC
(17:07, 21:07 и 01:07 по Москве), под американскую аудиторию.

## Бесплатный режим (работает без ключей)

Без секретов конвейер всё равно выпускает ролики:
- сценарии пишет бесплатный текстовый API Pollinations, а с бесплатным ключом
  `GEMINI_API_KEY` (aistudio.google.com → Get API key, без карты) пишет Google Gemini,
  это заметно лучше;
- озвучка — бесплатный нейроголос Microsoft Edge;
- картинки — Pollinations.

Готовые ролики лежат во вкладке Actions → запуск → Artifacts, а с Telegram-ботом
приходят вам в Telegram. Когда появятся деньги, добавьте `ANTHROPIC_API_KEY`
и `ELEVENLABS_API_KEY`: конвейер сам переключится на Claude и ElevenLabs.

## Настройка (один раз, около 40 минут)

### 1. Аккаунты (только вы: нужна верификация по телефону)
1. Создайте канал YouTube: [youtube.com](https://youtube.com) → «Создать канал».
   Название, handle, описание и картинки возьмите из `brand/BRAND_KIT.md`.
2. Зарегистрируйте TikTok-аккаунт с данными из того же файла.
   Переключите его в Business- или Creator-аккаунт.

### 2. Репозиторий на GitHub
Загрузите эту папку в **публичный** репозиторий: на нём Actions бесплатны без
лимита. В приватном доступно 2000 минут в месяц, а нужно примерно 900, так что
тоже хватит.

### 3. Секреты: Settings → Secrets and variables → Actions → New repository secret

| Секрет | Где взять | Обязательно |
|--------|-----------|-------------|
| `GEMINI_API_KEY` | aistudio.google.com → Get API key (бесплатно) | рекомендую |
| `ANTHROPIC_API_KEY` | console.anthropic.com → API Keys (платно) | лучшие сценарии |
| `ELEVENLABS_API_KEY` | elevenlabs.io → Profile → API Keys (платно) | лучший голос |
| `YOUTUBE_API_KEY` | Google Cloud → Credentials → API key (YouTube Data API v3) | для аналитика |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` | `python tools/get_youtube_token.py` (инструкция внутри файла) | для автозагрузки на YouTube |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | @BotFather → новый бот; chat id через @userinfobot | рекомендую |
| `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REFRESH_TOKEN` | developers.tiktok.com (см. ниже) | по желанию |

Переменные (вкладка Variables), все необязательные:
- `ELEVENLABS_VOICE_ID`: голос из Voice Library. По умолчанию стоит «Adam»; лучше выбрать спокойного мужского рассказчика.
- `CREATOR_SHARE`: доля роликов от креатора, по умолчанию `0.34`.
- `YT_PRIVACY`: `public`, `unlisted` или `private`.
- `OWN_CHANNEL_HANDLE`: ваш handle, чтобы аналитик учился на ваших же цифрах.

### 4. Запуск
Actions → «Produce & publish a short» → Run workflow. Через ~10 минут ролик
появится на канале, в Telegram и во вкладке Artifacts. Дальше всё идёт само.

## Важные ограничения (прочитайте)

- **YouTube API и приватность.** Пока Google не проверил ваш проект в Cloud
  (бесплатный аудит, форма «YouTube API Services – Audit and Quota Extension
  Form»), загруженные через API видео **блокируются как приватные**. Подайте
  форму сразу. До одобрения ставьте `YT_PRIVACY=private` и берите готовые ролики
  из Telegram: опубликовать вручную с телефона занимает 30 секунд.
- **Токен YouTube.** Если в OAuth consent screen не нажать «Publish app»,
  refresh-токен перестанет работать через 7 дней.
- **TikTok.** Публичный автопостинг требует аудита приложения в TikTok for
  Developers. Без аудита код отправляет ролик черновиком во «Входящие»
  приложения TikTok, и вы нажимаете «Опубликовать». Для этого создайте app на
  developers.tiktok.com, добавьте Login Kit и Content Posting API со scope
  `video.upload`, авторизуйтесь своим аккаунтом и получите refresh token
  (действует 365 дней). Самый простой вариант на старте: Telegram + ручной пост.
- **Картинки бесплатные (Pollinations.ai)** и иногда тормозят. Код повторяет
  запрос, а при отказе ставит градиентный фон, чтобы ролик всё равно вышел.
  Бесплатный токен на auth.pollinations.ai (`POLLINATIONS_TOKEN`) снимает лимиты.
- **Монетизация.** YouTube не монетизирует «массовый однотипный» контент.
  Просматривайте ролики, следите, чтобы истории были фактически верными
  (поле `fact_check` в `out/*/script.json`), и меняйте голос и стиль, если они
  примелькались.

## Сколько стоит в месяц (90 роликов)
- Claude (Opus 5.5): ≈ $0.10–0.20 за сценарий → **$10–18**
- ElevenLabs: ~900 символов на ролик → ~80k символов → тариф **Creator ($22)**
- Картинки, GitHub Actions, Telegram: **$0**

## Локальный запуск
```bash
pip install -r requirements.txt
```
```bash
python agents/run_daily.py --dry-run          # только сценарий
```
```bash
python agents/run_daily.py --no-publish       # сделать видео без загрузки
```
```bash
python agents/brand_agent.py --rebrand        # новый бренд от Claude
```
Нужен установленный ffmpeg. Фоновую музыку (mp3 без авторских прав, например
из YouTube Audio Library) положите в `assets/music/`, и она подмешается тихо.
