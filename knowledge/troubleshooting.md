# Частые технические проблемы и как их исправить

## Почта DNS: отсутствует или сломан SPF / DMARC / DKIM
- **SPF (TXT-запись на корневом домене `@`):** указывает, какие серверы имеют право отправлять почту от имени домена. Пример для Яндекс 360: `v=spf1 redirect=_spf.yandex.net` или `v=spf1 include:_spf.google.com ~all`. Важно: на домене должна быть только **одна** SPF-запись.
- **DMARC (TXT-запись на `_dmarc.example.com`):** задаёт политику для писем, не прошедших SPF/DKIM. Для старта безопасная запись: `v=DMARC1; p=none; rua=mailto:dmarc@example.com`, затем можно усилить до `p=quarantine` или `p=reject`.
- **DKIM:** цифровая подпись писем, ключ генерируется у вашего почтового провайдера (Яндекс 360, Mail.ru, Google Workspace, Timeweb) и добавляется как TXT-запись вида `selector._domainkey.example.com`.
- Проверить изменения можно через утилиту https://pingradar.ru/tools/mail-dns.

## Ошибки SSL-сертификата
- **Истекает срок действия:** настройте автопродление Let's Encrypt (`certbot renew` или встроенный авто-HTTPS в Caddy).
- **Неполная цепочка (Intermediate CA):** в Nginx нужно указывать `fullchain.pem`, а не `cert.pem`, иначе часть браузеров и Telegram-боты не смогут проверить сертификат.
- Проверить сертификат можно через https://pingradar.ru/tools/ssl-domain.

## Ошибки HTTP 502 Bad Gateway и 504 Gateway Timeout
- **502 Bad Gateway:** веб-сервер (Nginx/Caddy) не может достучаться до бэкенд-приложения (упал процесс, неверный порт upstream, нехватка памяти OOM).
- **504 Gateway Timeout:** бэкенд слишком долго отвечает и не укладывается в таймаут прокси (`proxy_read_timeout`).
- Подробный разбор и сниппеты конфигов: https://pingradar.ru/errors.

## SEO-страж предупреждает о noindex или robots.txt
- Проверьте `https://ваш-домен/robots.txt` — после выкатки со staging-сервера там часто остаётся `Disallow: /`.
- Проверьте HTML-код страницы на тег `<meta name="robots" content="noindex">` и HTTP-заголовок `X-Robots-Tag: noindex`.
- Инструмент для проверки: https://pingradar.ru/tools/seo-guard.

## Не работает Telegram Bot Webhook
- Telegram принимает webhook только по **HTTPS** на портах **443, 80, 88 или 8443** с валидной цепочкой SSL.
- Эндпоинт должен быстро отвечать HTTP 200 на POST-запрос.
- Инструмент для диагностики: https://pingradar.ru/tools/telegram-webhook.
