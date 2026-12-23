# Бесплатные онлайн-инструменты PINGRADAR (9 утилит)

Все 9 инструментов работают бесплатно и без регистрации на https://pingradar.ru/tools.

## 1. Проверка доступности сайта (HTTP Uptime)
- URL: https://pingradar.ru/tools/http-uptime (ID: `http_uptime`)
- Проверяет код ответа сервера (200, 301, 500, 502, 504), время отклика TTFB в миллисекундах, DNS и TLS из Москвы (`ru-msk-1`).

## 2. Проверка DNS-записей и пропагации (DNS Lookup)
- URL: https://pingradar.ru/tools/dns-lookup (ID: `dns_lookup`)
- Сравнивает записи A, AAAA, CNAME, NS, MX и TXT одновременно через три резолвера: Яндекс DNS (`77.88.8.8`), Cloudflare (`1.1.1.1`) и Google DNS (`8.8.8.8`).

## 3. Сканер открытых TCP-портов (Port Check)
- URL: https://pingradar.ru/tools/port-check (ID: `port_check`)
- Проверяет 1 порт или до 10 портов сразу (80, 443, 22, 3306, 5432, 6379, 27017), замеряет задержку и предупреждает об открытых портах баз данных (MySQL, PostgreSQL, Redis).

## 4. Заголовки безопасности HTTP (Security Headers)
- URL: https://pingradar.ru/tools/security-headers (ID: `security_headers`)
- Проверяет HSTS, CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy и Permissions-Policy, выставляет оценку от A+ до F и выдаёт готовые сниппеты для Nginx и Caddy.

## 5. Валидатор YML и XML фидов (YML Validator)
- URL: https://pingradar.ru/tools/yml-validator (ID: `yml_validator`)
- Потоковая проверка товарных фидов для Яндекс.Маркета, Яндекс.Директа, Ozon и Авито: находит битые теги, отсутствие обязательных полей (`price`, `currencyId`, `categoryId`), пустые офферы и проблемы с кодировкой.

## 6. SEO-страж (SEO Guard)
- URL: https://pingradar.ru/tools/seo-guard (ID: `seo_guard`)
- Проверяет сайт на случайное закрытие от индексации Яндекса и Google: анализирует `robots.txt` (`Disallow: /`), `<meta name="robots" content="noindex">`, заголовок `X-Robots-Tag`, `rel="canonical"` и цепочки 301/302 редиректов.

## 7. Диагностика Webhook Telegram-бота (Telegram Webhook)
- URL: https://pingradar.ru/tools/telegram-webhook (ID: `telegram_webhook`)
- Проверяет HTTPS-эндпоинт бота, разрешённые Telegram порты (443, 80, 88, 8443), полную цепочку SSL-сертификата и время ответа на POST-запрос.

## 8. Проверка почтовых записей (Mail DNS: SPF, DKIM, DMARC, MX)
- URL: https://pingradar.ru/tools/mail-dns (ID: `mail_dns`)
- Диагностирует доставляемость почты домена: записи SPF, DKIM, DMARC и MX с понятными примерами исправлений на русском и английском.

## 9. Проверка SSL-сертификата и срока домена (SSL & Domain)
- URL: https://pingradar.ru/tools/ssl-domain (ID: `ssl_domain`)
- Проверяет срок действия SSL-сертификата, версию TLS, издателя, промежуточные сертификаты (Intermediate CA) и дату окончания регистрации домена.

## Дополнительные разделы диагностики
- **Экспресс-аудит сайта в 1 клик (`/audit`):** параллельно запускает 5 проверок (`http_uptime`, `ssl_domain`, `seo_guard`, `mail_dns`, `security_headers`) и считает Health Score 0–100 за 3–5 секунд.
- **Мониторинг сбоев 30 сервисов (`/is-down`):** живой статус из Москвы (Telegram, VK, Ozon, Wildberries, YouTube, ChatGPT, GitHub, Cloudflare и др.).
- **Справочники:** справочник ошибок HTTP/Cloudflare (`/errors`) и справочник TCP-портов (`/ports`).
