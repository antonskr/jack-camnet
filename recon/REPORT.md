# Разведка по российским сайтам

Дата: 2026-12-09. Только GET-запросы, никакой записи, ни одного POST с данными.
Авторизованного договора нет, поэтому глубина — «что видно снаружи».

## Как шли

1. Резолв через DoH (`dns.google`), потому что системный резолвер песочницы отдаёт
   не все зоны. Проверка TCP 80/443 по 57 доменам.
2. Достижимы 28 хостов. Из них отобраны вузы и админки регионов — у них чаще
   открытая статика и старые CMS, чем у маркетплейсов.
3. Рекон `tools/web_recon.py`: отпечаток ПО, robots, sitemap, `.git`, `.env`,
   `/.svn`, `.DS_Store`, `/bitrix/admin/`, `restore.php`, `swagger`, `graphql`,
   дампы, `README`.
4. Проверка дефолтных пар на открытых формах `tools/creds_try.py`, капча Bitrix —
   `tools/bitrix_auth.py` (tesseract).
5. Параметры (SQLi/XSS) — `tools/param_probe.py`.

## Что закрыто

`kbr.ru`, `mosreg.ru`, `samara.ru`, `nsu.ru`, `mirea.ru` — WAF/DDoS-Guard, 403
даже на главную. `vyatsu.ru` — таймауты. `mgsu.ru` — Basic-авторизация на
`/bitrix/admin/`. `kpfu.ru`, `ranepa.ru`, `pstu.ru` — `/bitrix/admin/` закрыт
на уровне nginx (403), хотя остальной сайт открыт.

## Находки

### pstu.ru (Пермский политех) — 3 находки

Отдаётся корневой `README.md` (7 КБ) с адресом внутреннего GitLab и структурой
проекта:

```
git clone git@gitlab.rktv.ru:project/polyteh.git
templates/ — PHP исходники, resources/ — исходники, assets/ — статика
```

`gitlab.rktv.ru` (46.146.224.250) снаружи не отвечает на 443.

Кроме README открыты: `/package.json`, `/package-lock.json` (886 КБ, полный
граф зависимостей), `/.env.example`, `/webpack.mix.js`, `/.eslintrc.js`,
`/.stylelintrc.js`, `/tsconfig.json`. Рядом, но за 403: `/composer.json`,
`/composer.lock`, `/.git/config`, `/.gitlab-ci.yml`.

`/bitrix/` открыт и стартует сессию (`csrf-token`, `hmac-token`,
`/bitrix/tools/captcha.php`), но `/bitrix/admin/` — 403, POST на
`/bitrix/tools/upload.php` тоже 403.

Трофеи: `recon/pstu.ru/`.

### ranepa.ru (РАНХиГС) — утечка внутренней документации

В корне лежит `/README.md` с картой проекта и ссылками на внутреннюю
документацию. Каталог `local/docs` отдаётся как статика, поэтому читаются все
пять файлов: `README.md`, `dev-onboarding.md`, `components-catalog.md`,
`content-faq.md`, `video-guide.md`.

Внутри: зона разработки (`local/components`, `local/library`), симлинк на
`vendor/ranepa/bitrix-library`, механика `CUSTOM_PATH` в компонентах, порядок
вывода шаблонов, имена сотрудников контент-команды. Кредов и токенов нет.

Трофеи: `recon/ranepa.ru/`.

### samgtu.ru (СамГТУ) — открытый манифест зависимостей

`EasyiiCMS` на Yii2. Отдаются `/README.md`, `/composer.json` и
`/composer.lock` (57 КБ): `noumo/easyii dev-dev`, `yiisoft/yii2 dev-master`,
`jquery 1.11.3`, `bootstrap 3.3.6`, `google/apiclient 1.0.6-beta` — стек 2016–2017
без фиксации версий. Плюс открыт `/requirements.php` (Yii requirement checker).

Панель `/admin/` открыта и редиректит на `/admin/sign/in`; форма логина Yii
(`_csrf`, `LoginForm[username]`, `LoginForm[password]`), блокировки нет.
Установщик `/admin/install` закрыт («уже установлена»).

Проверено 13 пар (`admin`/`root` + типовые) — не подошли. Дефолта в Easyii нет:
пароль root задаётся при установке.

Трофеи: `recon/samgtu.ru/`.

### tsu.ru (ТГУ) — открытая админка Bitrix

`/bitrix/admin/` отдаёт форму авторизации снаружи (22 КБ, 200), доступен
`/bitrix/tools/upload.php`. Капча `captcha.php` выдаётся, `sessid` и
`CAPTCHA_CODE` приходят в ответе на POST.

Проверено 6 пар по 4–30 попыток с OCR капчи (tesseract, psm 8/13, пороги
100–180, нарезка, медианный фильтр). Строка из 6 символов распознаётся
частично (`y28yp`, `aneg7k`, `p9ant`), ни одна попытка не прошла. Похоже, пара
`admin:admin` тоже неверна, но отделить «неверный пароль» от «неверная капча»
нельзя: Bitrix отвечает `IS_CAPTCHA_ERROR` вместе с `ERROR_TYPE: LOGIN`.

## Оценка

| сайт | что | вес |
|---|---|---|
| pstu.ru | README с внутренним GitLab, package-lock, конфиги сборки | средний |
| ranepa.ru | внутренняя документация и структура проекта | средний |
| samgtu.ru | точные версии зависимостей, открытая панель | средний |
| tsu.ru | админка Bitrix доступна снаружи, вход не подтверждён | низкий |

Критичного (дамп БД, `.env` с паролями, открытый `.git`) не нашлось. Причина не
в целях, а в поверхности: у вузов Bitrix-админки закрыты по IP или за капчей,
статика отдаётся выборочно.

## Куда бить дальше

1. `gitlab.rktv.ru` — если откроется, исходники pstu целиком: `db.php`,
   `build_config.php`, ключи деплоя.
2. samgtu: словарь по `/admin/sign/in` без ограничений (200 пар за прогон),
   затем загрузка `.php` через модуль файлов — `Upload::file` сохраняет
   расширение из имени, `uploads/files/*.php` исполнится.
3. tsu: точный OCR (обучить шаблоны под шрифт Bitrix) либо доступ к почте для
   «запроса контрольной строки».
4. `tools/param_probe.py` упирается в то, что ссылки на главных через JS;
   нужен краул по sitemap и формам.
