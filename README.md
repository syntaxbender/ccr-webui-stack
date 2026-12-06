# CCR ve Open WebUI özellik kılavuzu

Bu depo CCR, Open WebUI ve medya servisinin üç OCI imajını GitHub Actions ile üretir. Linux `amd64` üzerinde rootless Podman ve Quadlet ile çalıştırılır. **Dağıtım, kalıcı veri, ilk Docker geçişi ve sunucu ayarları** [kurulum kılavuzunda](DEPLOY.md) yer alır.

Open WebUI v0.13.5 yerel olarak [127.0.0.1:3090](http://127.0.0.1:3090/) adresinde çalışır. **GPT‑6.2 Sol** varsayılan sohbet modelidir. Model seçicide CCR kataloğundaki sekiz modelin düzenlenebilir önayarı yer alır. **Araştırma** ve **Çalışma Modu** GPT‑6.2 Sol’u farklı talimatlarla açar. Aşağıdaki menü adları İngilizce arayüzdeki adlardır.

| Özellik | Bu kurulum | Nerden ayarlanır |
| --- | --- | --- |
| Model seçimi, akışlı yanıt, Effort | CCR’nin sekiz modeline özel önayar ve iki çalışma modu | Model seçici, **Model controls**, **Settings → Models** |
| Web araması ve kaynaklar | CCR canlı arama, bağlantı okuma ve kaynak paneli | Sohbet **+ → Web Search**, **Admin Settings → Web Search** |
| Çok adımlı araştırma | Düzenlenebilir Araştırma önayarı, arama ve dosya araçları | **Workspace → Models**, sohbet **+** menüsü |
| Görsel anlama ve dosyalar | Görsel ve ekran görüntüsü, PDF/belge/CSV yükleme, tam metin veya ilgili pasajlar | **+ → Upload Files**, **Admin Settings → Documents** |
| Python, veri analizi ve grafik | Python 3.14, tarayıcıda otomatik araç veya elle **Run**, CSV/Excel ve dosya çıktıları | **+ → Code Interpreter**, **Admin Settings → Code Execution**, [Python ayrıntıları](#python-kod-çalıştırma) |
| Görsel üretimi ve düzenleme | GPT Image 2, özel çözünürlük, çıktı formatı, birden çok düzenleme referansı | **+ → Image**, **Admin Settings → Images & Videos** |
| Kısa video | Metin veya görsel referanstan storyboard MP4 | **+ → Video**, **Admin Settings → Images & Videos** |
| Sesli sohbet, dikte ve seslendirme | Yerel Whisper, yerel Türkçe ve İngilizce Piper, standart sesli sohbet | **Settings → Audio**, **Admin Settings → Audio** |
| Kişiselleştirme ve bellek | Kullanıcı ve konu bazlı anılar, özel talimatlar | **Settings → Personalization**, model **Builtin Tools → Memory** |
| Projeler ve çalışma alanı | Klasörler, klasör talimatları, bilgi tabanları ve notlar | Kenar çubuğu **Folders**, **Workspace → Knowledge** |
| Canvas benzeri düzenleme | **Notes** içinde belge düzenleme, **Artifacts** içinde HTML/SVG önizleme ve sürümler | **Notes**, sohbet sekme çubuğundaki **+ → Artifacts** |
| Çalışma modu | Sorular, ipuçları, alıştırmalar ve geri bildirim için düzenlenebilir önayar | **Çalışma Modu**, **Workspace → Models** |
| Otomasyonlar ve takvim | Tek seferlik veya tekrarlı görevler, elle çalıştırma, yerel takvim ve model görev listeleri | Kullanıcı menüsü **Automations** ve **Calendar**, yönetici **Settings → General** |
| Özel asistan ve şablon | Kişisel model önayarları, bilgi tabanları ve `/` komutuyla promptlar | **Workspace → Models / Knowledge / Prompts** |
| Sohbet akışı | Geçici sohbet, düzenleme, yeniden üretme, dal, geçmiş, sabitleme, etiket, mesaj kuyruğu, dışa aktarma | Sohbet üst menüsü, mesaj menüsü, **Settings → Interface / Data Controls** |
| Kullanıcı ve izin yönetimi | Yöneticinin kullanıcı oluşturması, özel önayarlar, grup izinleri ve sohbet içi araç izni | **Admin Panel → Users / Groups**, **+ → Tool Permissions** |
| Harici uygulamalar | MCP ve OpenAPI bağlantı yapılandırması | **Admin Settings → Integrations**, servis adresi ve erişim bilgileri gerekir |
| Sağlayıcıya özel özellikler | ChatGPT hesap geçmişi, GPT Store, OpenAI’nin barındırdığı Deep Research ve Realtime ses oturumu bağlı hesap bağlantıları gerektirir. Kurulu araştırma, otomasyon ve ses akışları WebUI içinde çalışır. | Open WebUI sağlayıcı ve entegrasyon ayarları |

## Sohbet modelleri, Effort ve araçlar

- **Model controls → Reasoning effort** altında sekiz model ve iki çalışma modu için **Low, Medium, High, Extra High, Max** seçenekleri bulunur. **Default** model ayarını izler. Bu seçenekler Responses `reasoning.effort` alanına yazılır. Kullanıcı tercihi model başına saklanır. Eski Ultra tercihi Max’e taşınır. Araştırma ve çalışma talimatları **Workspace → Models → Edit** içinden değiştirilebilir. [OpenAI reasoning seçenekleri](https://developers.openai.com/api/docs/guides/deployment-checklist)
- **Features** bir modelin hangi araçlara erişebildiğini, **Default Features** yeni sohbetlerdeki başlangıç durumunu, **Builtin Tools** hangi araç kategorilerinin modele sunulduğunu belirler. Tüm önayarlarda Web Search, Image, Video ve Code Interpreter sohbetin **+** menüsünde ayrı ayrı açılıp kapanır. Her önayarı yönetici panelinde ayrı ayrı düzenleyebilirsin.
- CCR temel model listesi sağlayıcının `/v1/models` kataloğundan gelir. Her temel modelin sohbet seçicisinde ayrı bir önayarı bulunur. `Codex API/...` kimlikleriyle açılmış eski sohbetler çalışmaya devam eder. Yönetici yeni bir model eklenince aşağıdaki komutla kataloğu eşitleyebilir. Komut eksik önayarları ve araç varsayılanlarını ekler. Varsa özel model ayarlarını ve erişim izinlerini korur.

```sh
docker compose exec -T webui python - --sync-catalog < configure_webui.py
```

Başlık, etiket ve takip soruları için **Admin Settings → Tasks** bölümünden ayrı görev modeli ve parametreleri seçilebilir. Model önayarları için **Access** paylaşımı, **System Prompt** davranışı, **Knowledge** kaynakları ve **Advanced Params** sağlayıcı parametrelerini yönetir. [Model ve kontrol ayarları](https://docs.openwebui.com/features/workspace/models/)

## Arama ve araştırma

**+ → Web Search**, WebUI’nin arama ve bağlantı okuma araçlarını açar. Arama sağlayıcısı aynı CCR abonelik bağlantısındaki `web_search` aracıdır. WebUI sonuçları ve erişebildiği sayfaları sohbet modeline taşır. **Araştırma** birden çok arama yapmak, birincil kaynaklara öncelik vermek ve yalnızca arama özetinde görülen bilgileri belirtmek üzere talimat alır. **Admin Settings → Web Search** altında sonuç sayısı, alan adı filtreleri ve sayfa okuyucusu ayarlanabilir. Mevcut CCR arama servisi sorgu başına 1–20 sonuç kabul eder. İstenirse WebUI arama motoru panelden değiştirilebilir. [Kaynaklı ve çok adımlı arama](https://docs.openwebui.com/features/chat-conversations/web-search/agentic-search/)

## Görsel üretimi ve düzenleme

| Ayar | Değer ve konumu |
| --- | --- |
| Görsel modeli | `gpt-image-2`. Araç çağrısını `gpt-6.2-sol` taşır. Sohbet modeli değiştirilse bile varsayılan görsel bağlantısı ayrı seçilir. |
| Üretim çözünürlüğü | Varsayılan `auto`. İstekte `1120x640`, `1536x1024`, `1024x1536`, `2048x1152` veya `3840x2160` gibi bir ölçü girilebilir. |
| Özel ölçünün sınırları | En uzun kenar en fazla 3840, oran en fazla 3:1 ve toplam en fazla 8.294.400 piksel. `1080x1350` gibi ölçüler doğrudan istenebilir. Sağlayıcıya uygun üretim boyutu seçilir, dosya istenen piksel ölçüsünde teslim edilir. |
| Varsayılan boyut | **Images & Videos → Manage Image Connections → CCR / Codex Images → Size / Edit Size**. Sohbette istenen ölçü önceliklidir. |
| Kalite | `auto`, `low`, `medium`, `high`. **Additional Parameters** alanındaki `quality` üretim için uygulanır. `X-CCR-Image-Quality` başlığı aynı varsayılanı üretim ve düzenlemede uygular. |
| Format | Varsayılan PNG. `output_format` ile PNG, JPEG ve WebP. `output_compression` JPEG ve WebP için `0`–`100` değerlerini alır. |
| Yeniden boyutlandırma | `fit: contain` varsayılan olarak görselin tamamını korur ve gerektiğinde kenar boşluğu ekler. `fit: cover` tuvali dolduracak şekilde kırpar. |
| Arka plan | `background` alanı `auto`, `opaque`, `transparent` kabul eder. Saydamlık için PNG veya WebP gerekir ve servis sağlayıcının alfa kanallı çıktı döndürmesini kontrol eder. |
| Düzenleme girdileri | İstek başına en fazla dört PNG/JPEG/WebP referans. Toplam multipart istek 20 MB, tek referans 32 MP ile sınırlı. Önceki görseli sohbetten seçebilir veya dosya yükleyebilirsin. |

Sohbette **+ → Image** açıkken “1120×640 boyutunda bir kapak görseli oluştur” veya “Ekli görselin rengini sarıya çevir, 800×832 çıktı ver” yazabilirsin. Kalite ve format için yönetici bağlantıyı düzenleyebilir ya da aynı URL ile ikinci bir bağlantı ekleyip sohbet içinde seçilebilen ayrı bir profil oluşturabilir. **Additional Parameters** içine örneğin aşağıdaki JSON girilebilir. [Open WebUI görsel bağlantıları](https://docs.openwebui.com/features/chat-conversations/image-generation-and-editing/), [GPT Image 2 boyut ve format seçenekleri](https://developers.openai.com/api/docs/guides/image-generation)

```json
{
  "quality": "high",
  "output_format": "webp",
  "output_compression": 80,
  "fit": "contain"
}
```

WebUI v0.13.5 düzenleme yolunda **Additional Parameters** alanını iletmez. İki işlem için ortak ayar gerekiyorsa bağlantının **Headers** alanında `X-CCR-Image-Quality`, `X-CCR-Image-Output-Format`, `X-CCR-Image-Output-Compression`, `X-CCR-Image-Background` ve `X-CCR-Image-Fit` kullanılabilir. Açıkça verilen istek alanları aynı başlığa göre önceliklidir. Görsel başına tek çıktı üretilir.

CCR akışı tamamlanmış görsel içermeden kapanırsa servis, süre elverdiğinde otomatik ölçüyle bir kez daha dener. Açık sağlayıcı reddi ve kota hatasında yeniden deneme yapmadan hata döner.

## Video

`ccr-storyboard-video`, GPT Image 2 ile dört karelik bir storyboard üretir ve FFmpeg ile aralarına geçiş ekleyerek sessiz H.264 MP4 verir. Yüklenen tek referans görsel açılış karesi için görsel kılavuz olarak kullanılır. Video kuyruğu tek seferde bir işi işler. WebUI tamamlanan klibi sohbet dosyası olarak kaydeder.

| Ayar | Varsayılan ve sınır |
| --- | --- |
| Boyut | `960x540`. İki kenar 256–1920 aralığında çift sayı, oran en çok 4:1, toplam en çok 2.073.600 piksel. `540x960`, `800x450`, `1280x720`, `1920x1080` örnekleri geçerli. |
| Uzunluk | `4` saniye. Sohbet veya yöneticiden 3–12 tam saniye. |
| FPS | `25`. Bağlantının **Additional Parameters** alanında `fps` ile 12–30. |
| Karelerin üretim kalitesi | `medium`. **Additional Parameters → storyboard_quality** alanında `auto`, `low`, `medium`, `high`. |

Sohbette **+ → Video** ile örneğin “Ekli görseli referans alarak 800×450 boyutunda 3 saniyelik klip üret” yaz. **Admin Settings → Images & Videos → Manage Video Connections → CCR Storyboard Video** bağlantısında kalıcı boyut ve süreyi ayarlayabilirsin. Başka bir bağlı video sağlayıcısı daha sonra eklenirse sohbetin video modeli seçicisinden seçilebilir. [Open WebUI video üretimi](https://docs.openwebui.com/features/chat-conversations/image-generation-and-editing/video-generation/)

```json
{
  "fps": 18,
  "storyboard_quality": "high"
}
```

## Dosyalar, veri analizi, grafik ve belge düzenleme

- **+ → Upload Files** ile bir görsel yükleyip içeriğini sorabilir, PDF ve belge yükleyip özet, alıntı veya karşılaştırma isteyebilirsin. **Workspace → Knowledge** aynı dosyaları birden çok sohbette kullanmanı sağlar. Uzun belgelerde ilgili pasajlar yerel `sentence-transformers/all-MiniLM-L6-v2` ile bulunur. Tam metin, dosya ve klasör sınırları, bölüm boyutları ve embedding modeli **Admin Settings → Documents** bölümünde değiştirilebilir. [Bilgi tabanı ve geri getirme](https://docs.openwebui.com/troubleshooting/rag/)
- **Builtin Tools → Visualizations** tüm önayarlarda açık. Tabloyu etkileşimli grafik veya şema olarak gösterebilir. Modelden HTML/SVG isteyen sohbetlerde **Artifacts** bölümünde önizleme, sürüm ve indirme bulunur. Metin belgeleri için **Notes** içinde bir metni seçip sohbetle yeniden yazabilir, nota tam metin olarak başka sohbetten başvurabilir ve dışa aktarabilirsin. [Görselleştirmeler](https://docs.openwebui.com/features/chat-conversations/chat-features/visualizations/), [Artifacts](https://docs.openwebui.com/features/chat-conversations/chat-features/code-execution/artifacts/), [Notes](https://docs.openwebui.com/features/notes/)

## Python kod çalıştırma

| Ayar | Bu kurulumda nasıl çalışıyor |
| --- | --- |
| **Çalışma ortamı** | **Python 3.14.0**, **Pyodide 314.0.3** üzerinden tarayıcıda WebAssembly ile çalışır. İşlem tarayıcının CPU ve belleğini kullanır. CCR modeli kodu yazar ve araç sonucunu sohbetinde kullanır. |
| **Modelin otomatik çalıştırması** | **+ → Code Interpreter** açıkken model `execute_code` aracını çağırır. Tüm CCR önayarlarında yeni sohbetler açık başlar. Mesajdaki **Ran code** kartından kodu ve çıktıyı inceleyebilirsin. |
| **Elle çalıştırma** | Bir Python kod bloğundaki **Run** düğmesine bas. Çıktı bloğun altında görünür. Yönetici bu düğmeyi **Code Execution** ayarından yönetir. |
| **Veri analizi paketleri** | Dağıtımda `pandas` 3.0.2, `numpy` 2.4.3, `matplotlib` 3.10.8 ve `openpyxl` 3.1.5 var. Ayrıca `scipy`, `seaborn`, `scikit-learn`, `sympy`, `python-docx`, `python-pptx` ve standart kütüphane kullanılabilir. Desteklenen paketler gerektiğinde yüklenir. |
| **Dosya girişi** | **+ → Upload Files** ile eklenen ve WebUI dosya kimliği olan dosyalar `/mnt/uploads/` altında Python’a bağlanır. `os.listdir('/mnt/uploads')` ile dosya adlarını görebilirsin. |
| **Dosya çıktısı** | CSV, Excel, PNG gibi çıktıları `/mnt/uploads/` altına yazdır ve sohbetin **Files** sekmesinden indir. Python’un oluşturduğu PNG’yi sohbette göstermek için kod araç çıktısına `data:image/png;base64,...` yazar ve WebUI bunu görüntü bağlantısına dönüştürür. `display_file` sunucuya yüklenen dosya kimliklerini ve bağlı terminal dosyalarını kullanır. |
| **Kalıcılık** | Sanal dosyalar aynı tarayıcı oturumunda sonraki çalıştırmalarda kullanılabilir. Sayfa yenilemesi sonrasındaki kalıcılık bu kurulumda kapalı. Yönetici isterse WebUI konteyneri ortamında `ENABLE_PYODIDE_FILE_PERSISTENCE=true` ile tarayıcı depolamasını etkinleştirebilir. |
| **Ayar ve sınırlar** | **Admin Settings → Code Execution → Legacy** altında elle ve otomatik çalıştırma için ayrı motor seçimi var. İkisi de `pyodide`. Sunucu Python’u için Jupyter bağlantısı, daha geniş paket ve terminal erişimi için ayrı bir Open Terminal bağlantısı gerekir. Tarayıcı motorunda işletim sistemi paketleri ve rastgele Python paket kurulumu sınırlıdır. |
| **Zamanlanmış görevler** | Pyodide, çalıştırma isteğini alacak açık bir sohbet sekmesi gerektirir. Zamanlanmış sunucu otomasyonunda bu tarayıcı aracı kullanılamaz. |

Tarayıcı testinde model `sum(i*i for i in range(8))` kodunu çalıştırdı ve `PYODIDE_OK 140` döndürdü. Ayrı bir testte yüklenen CSV’yi okudu, `31 + 47 + 63 = 141` sonucunu hesapladı ve sohbet içinde çubuk grafik gösterdi. [Open WebUI Python çalıştırma kılavuzu](https://docs.openwebui.com/features/chat-conversations/chat-features/code-execution/python/)

Bir CSV yükledikten sonra kullanabileceğin örnek istek

> Bu CSV’yi Python ile analiz et. Eksik satırları temizle, özet istatistikleri göster ve sonucu `/mnt/uploads/ozet.xlsx` olarak kaydet. Ardından en önemli bulguyu grafikle göster.

## Dikte, seslendirme ve standart sesli sohbet

- Mikrofon ve yüklenen ses için yerel Faster Whisper **`base`** kullanılır. **Admin Settings → Audio → Speech-to-Text** bölümünden Whisper modeli değiştirilebilir. Kullanıcı dil seçimini **Settings → Audio** altında yapabilir.
- **Read Aloud** ve standart **Voice mode** için yerel Piper seslendirmesi kullanılır. Ses seçicisinde Türkçe `tr_TR-dfki-medium` ve İngilizce `en_US-lessac-medium` görünür. Varsayılan Türkçe. Kullanıcı veya model başına ses ve oynatma hızı seçilebilir. Yönetici TTS bağlantısında `speed` ile `0.5`–`2.0`, `response_format` ile `wav` veya `mp3` ayarlanabilir.
- Standart sesli görüşme mikrofon girdisini yazıya çevirir, seçilen CCR sohbet modeline yollar ve gelen metni yerelde okur. **Capture** tarayıcı izniyle bir görüntüyü sohbete ekler. Sürekli Realtime ses/yayın oturumu için **Audio → Voice calls → Realtime** altında ayrıca uygun bir sağlayıcı gerekir. [Open WebUI sesli sohbet](https://docs.openwebui.com/features/chat-conversations/chat-features/voice-mode/), [Piper](https://github.com/OHF-Voice/piper1-gpl)

## Kişiselleştirme, projeler ve otomasyon

- **Personalization → Memory** ile hatırlama tercihini açıp kapatabilir, anıları inceleyebilir, elle girebilir veya silebilirsin. **Temporary Chat** ayrı bir geçici sohbet açar. Kullanıcı genel talimatları ve modelin sistem talimatı ayrı saklanır. [Bellek](https://docs.openwebui.com/features/chat-conversations/memory/)
- Bir klasörde sohbet, not, bilgi ve otomasyon bir arada durabilir. Klasör ayarlarından varsayılan talimatı ve kaynakları seç. **Workspace → Models** ile kendi asistanını, **Workspace → Prompts** ile yeniden kullanılabilir `/` şablonlarını oluştur. [Proje klasörleri](https://docs.openwebui.com/features/chat-conversations/chat-features/conversation-organization/)
- **Automations → New Automation** içinde talimat, model, zamanlama ve sonuç klasörü seçilir. **Run now** elle çalıştırır. Otomasyon modelin kaydedilmiş varsayılanlarını kullanır. **Calendar** yerel etkinlikleri, görev araçları sohbetin iş adımlarını yönetir. Alt görevler kaydedilen sohbetlerde mevcut. [Otomasyonlar](https://docs.openwebui.com/features/chat-conversations/chat-features/automations/)
- **Admin Panel → Users** kullanıcı ekleme, rol ve hesap yönetimi içindir. Model ve medya erişimleri **Access** ayarından kullanıcı veya gruba verilebilir. **Integrations** altında MCP veya OpenAPI servisi eklenebilir. OpenAI hesabındaki bağlı uygulamalar için ilgili serviste ayrı bir bağlantı oluşturulur. [MCP bağlantıları](https://docs.openwebui.com/features/extensibility/mcp/)

## Docker üzerinden yönetilen ayarlar

Günlük değişikliklerde WebUI’deki ayarları kullan. Aşağıdaki değişkenler Compose `.env` üzerinden altyapı varsayılanlarını değiştirir. Panelde kaydedilen istek/bağlantı ayarları servis varsayılanlarından önce gelir.

Compose ile çalıştırırken, CCR arayüzünde oluşturduğun istemci anahtarını yerel `.env` içindeki `CCR_CLIENT_KEY` değişkenine ver. WebUI ve medya bu değeri paylaşır. Rootless Podman aynı değişkeni sunucudaki [ortak ENV dosyasından](DEPLOY.md#sunucuyu-hazırla) yükler.

| Değişken | Varsayılan |
| --- | --- |
| `CCR_MEDIA_CHAT_MODEL`, `CCR_SEARCH_MODEL` | `gpt-6.2-sol`, medya modelini izle |
| `CCR_IMAGE_MODEL`, `CCR_IMAGE_SIZE`, `CCR_IMAGE_QUALITY`, `CCR_IMAGE_FORMAT` | `gpt-image-2`, `auto`, `auto`, `png` |
| `CCR_VIDEO_MODEL`, `CCR_VIDEO_SIZE`, `CCR_VIDEO_SECONDS` | `ccr-storyboard-video`, `960x540`, `4` |
| `CCR_VIDEO_FPS`, `CCR_VIDEO_STORYBOARD_QUALITY` | `25`, `medium` |
| `CCR_VIDEO_MAX_PENDING`, `CCR_VIDEO_MAX_SAVED` | `3`, `0` (tamamlanan işleri sınır olmadan sakla) |
| `CCR_TTS_VOICE`, `CCR_TTS_VOICES` | `tr_TR-dfki-medium`, `tr_TR-dfki-medium en_US-lessac-medium` |

Piper sesleri ilk çalıştırmada kaynağından indirilir ve kalıcı medya hacminde saklanır. Yeni sesler için `CCR_TTS_VOICES` listesini sunucuda güncelleyip medya servisini yeniden başlat. Yeni varsayılan sesi yönetici **Audio** ayarından seç. Bir servis model kimliğini değiştirdiğinde, ilgili WebUI medya bağlantısının **Model IDs** ve varsayılan model alanını da güncelle.

Yeni bir kurulumda ilk yönetici hesabını oluşturduktan sonra aşağıdaki komut katalog önayarlarını, iki çalışma modunu, temel model erişimlerini ve medya, arama ve ses bağlantılarını kurar. Ayarlar ve sohbetler `webui-data` hacminde saklanır.

```sh
docker compose up -d --build
docker compose exec -T webui python - --browser-features < configure_webui.py
```
