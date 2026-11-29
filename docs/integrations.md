# Entegrasyon kurulumu

## OpenAI uyumlu model

Sunucuda `ARCHFORGE_LLM_BASE_URL` ve `ARCHFORGE_LLM_MODEL` ayarla. Temel URL, sağlayıcının Chat Completions uç noktasından önceki yolu içermeli. Örneğin `https://api.openai.com/v1` veya yerel bir model sunucusu için `http://127.0.0.1:11434/v1`. Compose içinde host makinedeki bir servise bağlanırken Docker Desktop’ta `host.docker.internal` kullan.

Sağlayıcı anahtar gerektiriyorsa `ARCHFORGE_LLM_API_KEY` değerini sunucu ortamında tut. Uzak sunucu için HTTPS kullan. Modelin JSON çıktı modunu ve Chat Completions isteğindeki `max_completion_tokens` alanını desteklemesi gerekir. Yapay Zekâ Mimarı ekranında sağlayıcı etkinleştirildiğinde, kullanıcı onayladığı öneri için proje tanımı ve seçilen desen örnekleri gönderilir. Gönderilen metinde gizli bilgi kullanmaktan kaçın. Sağlayıcı bağlantısı yaklaşık 25 saniyede zaman aşımına uğrar. Dil seçimi hem yerel öneri metnine hem model yönergesine uygulanır. [OpenAI API biçimi](https://platform.openai.com/docs/api-reference/chat/create)

## GitHub App

1. GitHub’da bir **GitHub App** oluştur ve **User authorization callback URL** olarak arayüzü kullandığın origin’in sonuna `/api/github/callback` ekle. Örneğin normal yerel port için `http://127.0.0.1:5173/api/github/callback`, alternatif port için `http://127.0.0.1:5186/api/github/callback`.
2. Repo izinlerinde **Metadata** okuma, **Contents** okuma/yazma ve **Pull requests** okuma/yazma yetkilerini ver. Uygulamayı yalnızca ArchForge’dan kullanacağın repolara yükle. Kullanıcının mevcut repo yetkileri de uygulanır.
3. Sunucuda `ARCHFORGE_AUTH_MODE=accounts` ve `ARCHFORGE_GITHUB_CLIENT_ID`, `ARCHFORGE_GITHUB_CLIENT_SECRET`, `ARCHFORGE_GITHUB_CALLBACK_URL` değerlerini ayarla. İsteğe bağlı `ARCHFORGE_GITHUB_APP_SLUG`, arayüzde kurulum bağlantısını gösterir. Webhook veya GitHub App özel anahtarı gerekmez.
4. ArchForge hesabına giriş yap ve **GitHub entegrasyonu** ekranından bağlantıyı yetkilendir. Kurulumu, repoyu ve varsa ilgili dalı seç. Mimari dosyası için **İçe aktarmayı önizle** akışını kullan. Dışa aktarma önizlemesini onayladıktan sonra uygulama ayrı bir dalda commit oluşturur ve PR açar.

OAuth bağlantısı oturum ve çalışma alanına bağlıdır. Sunucu belirteci bellekte en fazla sekiz saat tutar. API yeniden başladığında veya oturum kapandığında yeniden bağlantı gerekir. Tarayıcıya GitHub erişim belirteci verilmez. Callback URL’sini kaydeden özel ters vekil erişim günlüklerini kapat veya sorgu dizesini kaydetme. [GitHub App kullanıcı yetkilendirmesi](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app)

## Hesaplı kurulum

Uygulama şifreleri scrypt ile, oturum belirteçlerini özet olarak saklar. HTTPS kullanırken `ARCHFORGE_COOKIE_SECURE=1` ve dış origin’i ayarla. İstekler ve WebSocket akışları etkin çalışma alanı üyeliğiyle sınırlandırılır. Açık kayıt, varsayılan bir kişisel alan oluşturur. Canlı işler, giriş hız sınırları ve GitHub bağlantıları API sürecine bağlıdır. Bu sürümü tek API çalışanıyla başlat. [Mimari notları](../ARCHITECTURE.md)
