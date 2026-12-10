# Конспект взлома промокодов yapiko.ua

## Текущие знания о REST-эндпоинтах

### Базовые факты
- Базовый URL: `https://yapiko.ua`
- `restBaseUrl` из HTML: `rest/ua/V1/`
- Store code: `uk` (параметр query), `ua` (в URL path)
- Куки: `PHPSESSID`, `private_content_version`

### Формат ID корзины
- Строковый: 32 символа (32-char), возвращается `POST /rest/V1/guest-carts` (строка в кавычках)
- Числовой: `id` из GET-ответа (например `38263866`), тип `int`

### POST /rest/V1/guest-carts — создание корзины
- **Работает**: `POST /rest/V1/guest-carts` с телом `{"cartItem":{"sku":"10342","qty":1}}`
  - Ответ: 200, строка типа `"AbCdEfGhIjKlMnOpQrStUvWxYz012345"`
- **Не работает**: `POST /rest/V1/guest-carts` с телом `{}` (пустым) — 404 route not found
- Если добавить товар сразу через `cartItem` при создании — товар добавляется, но cartId в ответе = `32-char`

### POST /rest/V1/guest-carts/{id}/items — добавление товара
- Требуется поле **quoteId** (не cartId!)
- Формат ответа на 400: `{"fieldName":"quoteId"}` — нужно указать quoteId

### POST /rest/V1/guest-carts/{id}/coupon — применение промокода
- `GET` и `POST` методы
- Возвращает 400: `{"message":"Specified request cannot be processed."}`
- Тело должно содержать `cartId` + `couponCode`

### POST /rest/V1/guest-carts/{id}/items
- Требуется `quoteId`
- Попробовано: `cartId` (число), `cartId` (строка), `cartItem.quoteId` — не работает
- Нужно уточнить формат quoteId

## Эксперименты (curl)

### Create cart: `POST /rest/V1/guest-carts`
```bash
# ✅ Работает
curl -X POST 'https://yapiko.ua/rest/V1/guest-carts' \
  -H 'Content-Type: application/json' \
  -d '{"cartItem":{"sku":"10342","qty":1}}'

# ❌ Не работает (404 route)
curl -X POST 'https://yapiko.ua/rest/V1/guest-carts' \
  -H 'Content-Type: application/json' \
  -d '{}'
```

### Add item: `POST /rest/V1/guest-carts/{NUM}/items`
```bash
# ❌ Все варианты возвращают 400 "Нужно quoteId"
curl -X POST "https://yapiko.ua/rest/V1/guest-carts/$NUM/items" \
  -H 'Content-Type: application/json' \
  -d '{"cartItem":{"sku":"10342","qty":1}}'
```

### Coupon: `POST /rest/V1/guest-carts/{NUM}/coupon`
```bash
# 400 "Specified request cannot be processed."
curl -X POST "https://yapiko.ua/rest/V1/guest-carts/$NUM/coupon" \
  -H 'Content-Type: application/json' \
  -d '{"cartId":"CART_STRING","couponCode":"NEW20"}'
```

### GraphQL: `POST /graphql`
```bash
# ✅ Получение товаров
curl -X POST 'https://yapiko.ua/graphql' \
  -H 'Content-Type: application/json' \
  -d '{"query":"{products(search:\"\",pageSize:20){items{sku name price{regularPrice{amount{value currency}}}}}}"}'
```

## Неудачные пути (отклонены)
1. `/rest/V1/guest-carts/items?cartId=` — 404 route not found
2. `/rest/uk/V1/guest-carts/{num}/coupon` — 400 (route found, body wrong)
3. `/rest/V1/guest-carts/mine` — не работает (нет user session)
4. `/rest/V1/products?searchCriteria` — нестабильная маршрутизация (400/500)

## Следующие шаги
1. Проверить, как именно передаётся `quoteId` в `/items`
2. Проверить применение промокода через секцию (`?sections=cart&cart_coupon_code=NEW20`)
3. Сгенерировать больше промокодов (ZMxx, HMx, числовые)
4. Обновить `yapiko_hack.py`
