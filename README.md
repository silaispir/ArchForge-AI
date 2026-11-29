# ArchForge AI

[English quick start](docs/README.en.md)

ArchForge AI, yazılım mimarilerini çizmek, tekrarlanabilir iş yükleriyle simüle etmek ve tasarım kararlarını ölçerek karşılaştırmak için bir mühendislik çalışma alanıdır. Arayüz dilini üst çubuktan veya **Ayarlar → Dil** bölümünden Türkçe ve İngilizce arasında değiştirebilirsin.

## Hızlı başlangıç

Python 3.12+ ve Node.js 22.13+ gerekir. İlk terminalde, repo kökünden API’yi çalıştır:

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
.venv/Scripts/python.exe -m uvicorn archforge.app:app --app-dir backend --host 127.0.0.1 --port 8010 --no-access-log
```

İkinci terminalde arayüzü çalıştır:

```powershell
cd frontend
npm ci
npm run dev
```

[Stüdyo](http://127.0.0.1:5173/studio) · [Ana sayfa](http://127.0.0.1:5173/) · [API belgeleri](http://127.0.0.1:5173/api/docs)

5173 doluysa `npm run dev -- --port 5186 --strictPort` çalıştır. macOS ve Linux’ta Python yolu `.venv/bin/python` olur. Geliştirme verileri varsayılan olarak `.archforge/workspace.db` içindeki SQLite veritabanına yazılır.

### Docker Compose

`.env.example` dosyasını `.env` olarak kopyala, `ARCHFORGE_POSTGRES_PASSWORD` değerini belirle ve `docker compose up --build` çalıştır. Compose PostgreSQL’i açar, Alembic geçişlerini uygular ve arayüz ile API’yi yalnızca loopback üzerinde sunar. Portları `ARCHFORGE_WEB_PORT` ve `ARCHFORGE_API_PORT` ile değiştirebilirsin.

## Hesaplar ve ekip alanları

Varsayılan `local` modu hesap istemeden demo alanını açar. Ekip alanları için `.env` dosyasında `ARCHFORGE_AUTH_MODE=accounts` ayarla. Loopback üzerinde HTTP kullanıyorsan `ARCHFORGE_COOKIE_SECURE=0` ekle. HTTPS kurulumunda güvenli çerezi etkin bırak ve `ARCHFORGE_PUBLIC_ORIGIN` değerini tarayıcıdan kullanılan protokol, alan adı ve varsa portla eşleştir.

Yerel Uvicorn komutuna `--env-file .env` ekle. Compose değişkenleri `.env` dosyasından alır. Hesap oluşturduktan sonra **Ayarlar** ekranında bir çalışma alanı oluşturabilir, alanlar arasında geçiş yapabilir ve kayıtlı bir kullanıcıyı kullanıcı adıyla ekleyebilirsin.

| Rol | Yetki |
| --- | --- |
| Sahip | Projeleri ve üyelikleri yönetir |
| Üye | Projeleri düzenler ve yeni koşular başlatır |
| Görüntüleyici | Projeleri ve kayıtlı koşuları okur ve salt okunur çıktıları alır |

Yerel demo kayıtları ve hesaplı çalışma alanları ayrı tutulur. Taşımak istediğin projeyi yerel modda JSON olarak dışa aktar, hesaplı moda geç ve hedef alanda içe aktar.

## LLM ve GitHub

- **Yapay Zekâ Mimarı** varsayılan olarak yerel desen kitaplığını kullanır. Sunucuda OpenAI uyumlu `ARCHFORGE_LLM_BASE_URL` ve `ARCHFORGE_LLM_MODEL` ayarlanınca sağlayıcı seçeneği açılır. Gerekiyorsa `ARCHFORGE_LLM_API_KEY` ekle. Model çağrısı formda her öneri için seçilir. Çıktı şema ve graf kurallarından geçer. Sağlayıcı başarısız olursa ekranda gerekçesi belirtilen yerel öneri üretilir.
- **GitHub entegrasyonu** hesaplı modda bir GitHub App bağlantısı kullanır. Seçilen repoları ve commit geçmişini gösterir, `archforge/architecture.json` dosyasını içe aktarabilir ve etkin projeyle eşitleyebilir. Dal ve pull request oluşturulmadan önce kullanıcı dışa aktarma önizlemesini onaylar.

[Sağlayıcı ve GitHub App kurulum adımları](docs/integrations.md)

## Bulut maliyetleri

**Bulut Maliyet Analizi** ekranı AWS `us-east-1`, Microsoft Azure `eastus` ve Google Cloud `us-east4` için 30 Kasım 2026 tarihli USD katalog verilerini karşılaştırır. İşlem profillerini bileşen bazında seçebilir, replika sayısını, çalışma saatlerini, nesne depolamayı ve internet çıkışını hesaba katabilirsin. Her fiyat kaydı SKU, birim ve kaynak içerir. Fiyatlar sürümlü bir anlık görüntüdür. İndirim, vergi ve yönetilen servis ek ücretleri model dışında kalır. [Katalog ve birincil kaynak bağlantıları](backend/archforge/data/cloud-us-2026-11-30.json)

## Simülasyon ve çıktı

- **Mimari Stüdyo** 21 bileşen türü, bağlantı ayarları, otomatik yerleşim, kayıtlı sürümler ve yedi tekrarlanabilir şablon sunar.
- **Trafik Simülasyonu** Poisson, ani artış ve özel iş yüklerini SimPy ile çalıştırır. WebSocket üzerinden ilerlemeyi gösterir ve tamamlanan proje koşularını saklar.
- **Kaos Laboratuvarı** yerel modelde kesinti, gecikme artışı, paket kaybı ve kapasite kaybı uygular.
- **Performans Analizi** ve **Mimari Karşılaştırma** aynı iş yükünde kapasite seçeneklerini ölçer. Dokümantasyon Merkezi grafı, bulguları ve eşleşen koşuları Markdown veya yazdırılabilir HTML olarak çıkarır.
- **Kod ve Altyapı Stüdyoları** FastAPI, Node TypeScript, Go ve Java başlangıç projelerini sağlık uçları, testler, Compose ve Kubernetes manifestleriyle paketler.

### Tekrarlanabilir Commerce deneyi

**Commerce Platform → Performans Analizi** ekranında 20 saniye, 175 istek/sn ve tohum 42 kullan.

| Yapılandırma | Başarılı istek/sn | P95 | Modellenen USD/sa |
| --- | ---: | ---: | ---: |
| Başlangıç | 115,45 | 525,71 ms | 0,85 |
| Bir ek PostgreSQL replikası | 171,20 | 87,11 ms | 1,09 |

Simülasyon, ek replikayı bir kapasite havuzu olarak modeller. Yazma yönlendirmesi, replikasyon gecikmesi ve failover tutarlılığı soyutlanır. [Ölçüm koşulları ve benchmark](docs/benchmark.md)

## Testler

```powershell
$env:PYTHONPATH = 'backend'
.venv/Scripts/python.exe -m pytest backend/tests
.venv/Scripts/python.exe -m scripts.benchmark --optimize
cd frontend
npm run build
npx playwright install chromium
npm run test:e2e
$env:ARCHFORGE_AUTH_MODE = 'accounts'
$env:ARCHFORGE_COOKIE_SECURE = '0'
npm run test:e2e -- tests/accounts.spec.ts
```

Playwright ayrı bir veritabanıyla kendi sunucularını açar. Go ve Java starter testleri ilgili araç zinciri `PATH` üzerinde bulunuyorsa çalışır. Sağlayıcı ve GitHub senaryoları test sunucuları ve kontrollü üst servis yanıtlarıyla doğrulanır.

[Mimari](ARCHITECTURE.md) · [Teknik kararlar](DECISIONS.md) · [Yol haritası](ROADMAP.md)
