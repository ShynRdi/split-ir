# Split-IR

**نسخه آزمایشی macOS (L2TP):** [راهنمای نصب، اجرای تست و بازگشت تنظیمات](backends/macos/README.md). نسخه لینوکس بدون تغییر است. در مک فعلاً از Routeهای IPv4 بومی، GeoIP و دامنه‌های مشخص استفاده می‌شود؛ تشخیص پویای همه دامنه‌های ir و تست واقعی هنوز تکمیل نشده‌اند.

تفکیک سبک ترافیک IPv4 میزبان لینوکس با NetworkManager، dnsmasq و nftables. مقصدهای انتخابی مستقیم و باقی ترافیک هنگام اتصال VPN از مسیر پیش‌فرض VPN عبور می‌کند.

وضعیت: نسخه آزمایشی `v0.2.0-beta`. نسخه قبلی روی Debian 13 با PPTP تست عملی شده است؛ این نسخه عمومی هنوز به تست نصب واقعی و راه‌اندازی مجدد نیاز دارد. تشخیص PPTP، L2TP، OpenVPN (TUN) و WireGuard تحت NetworkManager پیاده‌سازی شده؛ تست نصب و ارتباط واقعی نسخه جدید هنوز لازم است. PPTP قدیمی و از نظر امنیتی ضعیف است؛ پروژه VPN نیست و Kill Switch ندارد.

## نصب

از کنسول محلی و روی محیط آزمایشی استفاده کنید. VPN باید فعال باشد. نصب قبلی را بدون بکاپ و برنامه بازگشت حذف نکنید.

```bash
python3 install.py deps
# دستور پیشنهادی نصب وابستگی‌ها را پس از بررسی اجرا کنید.
sudo python3 install.py preflight --profile iran
sudo python3 install.py install --profile iran
sudo split-ir-v2 status
```

حالت `iran` شامل .ir، IPهای ثبت‌شده ایران، IPهای منتشرشده آروان و استثناهای دستی است. حالت `manual` مستقل از کشور است؛ برای آن در هر دو دستور بالا از `--profile manual` استفاده کنید. یک DNS محلی در شبکه مستقیم لازم است؛ در صورت نیاز `--dns` را با IP واقعی DNS محلی بدهید.

## سازگاری

Debian و Ubuntu، Fedora و Arch هدف ماتریس CI هستند. Mint، Kali، RHEL-family و Manjaro فقط نگاشت خانواده بسته دارند و تأیید عملی نشده‌اند. systemd و NetworkManager لازم‌اند؛ سرویس DNS دیگر، systemd-resolved و تنظیمات متداخل باید جداگانه مدیریت شوند. WireGuard بومی NetworkManager با مسیر پیش‌فرض اصلی یا جدول اختصاصی IPv4 پذیرفته می‌شود؛ wg-quick مستقل، TAP/DCO و چند VPN همزمان پشتیبانی نمی‌شوند.

## IP دستی

```bash
sudoedit /etc/split-ir-direct-ips.txt
```

مثال (با مقصد واقعی خود جایگزین کنید):

```text
10.42.0.10
10.42.10.0/24
```

```bash
sudo split-ir-v2 apply
sudo split-ir-v2 check 10.42.0.10
```

دامنه‌های مستقیم در `/etc/split-ir-direct.txt` و استثناهای VPN در `/etc/split-ir-force-vpn.txt` قرار می‌گیرند. تغییرات برای اتصال جدید هستند و IPهای مشترک CDN ممکن است تفکیک دامنه را دچار خطا کنند.

IP سرور VPN در پروژه ثابت نیست؛ NetworkManager آن را مدیریت می‌کند. نام اینترفیس‌ها، DNS و subnet در زمان نصب تشخیص داده می‌شوند. تغییر اینترفیس یا subnet بعد از نصب نیاز به تنظیم مجدد دارد.

## حذف

```bash
sudo split-ir-v2 rollback
sudo split-ir rollback
```

فهرست‌های دستی در زمان rollback نسخه دوم بکاپ می‌شوند. این ابزار فقط IPv4 میزبان را هدف می‌گیرد و برای Docker forwarding تأیید نشده است. هنگام قطع VPN ترافیک خارجی ممکن است مستقیم برود. برای تست عملی خروج بسته‌ها در VM از `sudo bash tests/live-acceptance.sh LAN VPN DIRECT_DOMAIN VPN_DOMAIN` استفاده کنید (نیازمند tcpdump). CI جای تست واقعی VPN را نمی‌گیرد. برای جزئیات نصب، منابع و محدودیت‌ها [README انگلیسی](README.md) را بخوانید.
