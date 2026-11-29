# Vercel yayını

Repo kökündeki `vercel.json`, Vite arayüzünü ve FastAPI API’sini Vercel Services ile tek projede yayınlar. Services beta özelliğidir. API, `/api/` altında aynı origin üzerinden çağrılır.

Kalıcı veritabanı için projeye PostgreSQL bağla. Neon entegrasyonunun `DATABASE_URL` değişkeni otomatik kullanılır. Alternatif olarak `ARCHFORGE_DATABASE_URL` ile PostgreSQL adresini belirt. Backend derlemesi Alembic geçişlerini uygular. SQLite yerel geliştirmede kullanılır.

`backend/vercel_app.py` hesaplı modu, HTTPS çerezlerini ve barındırılan simülasyon akışını etkinleştirir. Barındırılan koşular HTTP isteği içinde hesaplanır, tamamlanmış sonuç döndürülür ve proje geçmişi PostgreSQL’e kaydedilir. Bu akış en fazla 20.000 beklenen istek, 150.000 servis denemesi ve 30 saniyelik hesaplama bütçesi kullanır. Yerel sunucu canlı WebSocket ilerlemesini ve duraklatma kontrollerini korur.

Üretimde `ARCHFORGE_AUTH_MODE=accounts` ve `ARCHFORGE_COOKIE_SECURE=1` kullan. Herhangi bir LLM veya GitHub App bağlantısı sunucu ortam değişkenleriyle yapılandırılır. GitHub App callback adresini yayınlanan alan adıyla güncelle. GitHub bağlantıları halen API süreç belleğinde tutulur ve başka bir örneğe yönlenen istek yeniden bağlantı gerektirebilir.

Vercel CLI ile `vercel deploy --prod` yayınlar. İlgili Git dalındaki kodu yayınlamadan önce testleri ve üretim derlemesini çalıştır.
