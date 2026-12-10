# Онбординг разработчика

## 1. Базовая карта проекта

- Корень проекта: страницы и include-файлы сайта.
- `local`: основная зона разработки.
- `local/components`: локальные компоненты.
- `local/library`: PHP-библиотеки проекта.
- `vendor/ranepa/bitrix-library`: внешняя библиотека компонентов.
- `local/components/composer`: симлинк на composer-компоненты библиотеки.

## 2. Что проверить в первую очередь

1. Установлены зависимости Composer.
2. Симлинк `local/components/composer` корректно указывает на `vendor/ranepa/bitrix-library/local/components/composer`.
3. Окружение отдает страницы через стандартный Bitrix-роутинг.

## 3. Где искать шаблон компонента

1. Сначала проверить `local/components/<vendor>/<component>/templates`.
2. Для composer-компонентов проверить `vendor/ranepa/bitrix-library/src/Components/*/templates/*`.
3. Если в вызове есть `CUSTOM_PATH`, ориентироваться на него как на приоритетный путь шаблона.

## 4. Ключевой механизм CUSTOM_PATH

- `CUSTOM_PATH` задает путь к шаблону в библиотеке.
- Обычно используется вместе с `TEMPLATE`.
- Для локальной разработки библиотеки может использоваться `ONLY_SRC_PATH`.

Пример:

```php
$APPLICATION->IncludeComponent(
    "composer:simple",
    "video",
    [
        "TEMPLATE" => "template",
        "CUSTOM_PATH" => "/src/Components/RanepaSimple/templates/video"
    ]
);
```
