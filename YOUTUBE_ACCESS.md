# Как дать агентам доступ к YouTube-каналу (≈15 минут, только браузер)

Нужно один раз получить три значения: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`,
`YT_REFRESH_TOKEN`. После этого агент оформления канала и загрузчик роликов
работают сами. Делайте всё под тем Google-аккаунтом, которому принадлежит канал.

## 1. Проект в Google Cloud
1. Откройте https://console.cloud.google.com → вверху **Select a project** → **New project** →
   имя `shorts-factory` → **Create**.
2. Слева **APIs & Services → Library**, найдите **YouTube Data API v3** → **Enable**.

## 2. Экран согласия
1. **APIs & Services → OAuth consent screen** (может называться **Google Auth Platform → Branding**) → **Get started**.
2. App name: `shorts-factory`, User support email: ваша почта → **Next**.
3. Audience: **External** → **Next** → контактная почта → **Create**.
4. Раздел **Audience** → **Publish app** → **Confirm**.
   Если этого не сделать, доступ отключится через 7 дней.

## 3. Ключ OAuth
1. **APIs & Services → Credentials → Create credentials → OAuth client ID**.
2. Application type: **Web application**.
3. В **Authorized redirect URIs** нажмите **Add URI** и вставьте:
   `https://developers.google.com/oauthplayground`
4. **Create**. Скопируйте **Client ID** и **Client secret**.

## 4. Refresh token через OAuth Playground
1. Откройте https://developers.google.com/oauthplayground
2. Справа вверху нажмите шестерёнку ⚙ → включите **Use your own OAuth credentials** →
   вставьте Client ID и Client secret.
3. Слева в поле **Input your own scopes** вставьте (через пробел):
   `https://www.googleapis.com/auth/youtube https://www.googleapis.com/auth/youtube.upload`
4. **Authorize APIs** → выберите аккаунт с каналом. Google предупредит
   «приложение не проверено»: нажмите **Advanced → Go to shorts-factory (unsafe)** →
   отметьте все галочки → **Continue**.
   Предупреждение появляется, потому что это ваше собственное приложение и Google его не проверял.
5. **Exchange authorization code for tokens**. Скопируйте **Refresh token**.

## 5. Секреты в GitHub
https://github.com/nikitabaljab-tech/shorts-factory/settings/secrets/actions → **New repository secret**:

| Name | Значение |
|------|----------|
| `YT_CLIENT_ID` | Client ID из шага 3 |
| `YT_CLIENT_SECRET` | Client secret из шага 3 |
| `YT_REFRESH_TOKEN` | Refresh token из шага 4 |

## 6. Что произойдёт дальше
- **Агент оформления канала** (Actions → «Channel designer») поменяет описание,
  ключевые слова, страну, баннер, попробует сменить название и создаст плейлист.
- **Вручную в YouTube Studio** (YouTube это через API не разрешает):
  фото профиля `brand/avatar.png` и handle `@ToldYouSoTales`.
- **Ролики** начнут загружаться на канал. Пока Google не одобрит аудит API
  (форма «YouTube API Services – Audit and Quota Extension»), загруженные через
  API видео будут приватными. Поставьте переменную `YT_PRIVACY=private`
  и подайте форму.
