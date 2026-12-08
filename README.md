# CCR ve Open WebUI özellik kılavuzu

Bu depo CCR, Open WebUI ve Speaches CPU ses servisinin üç OCI imajını GitHub Actions ile üretir. Linux `amd64` üzerinde rootless Podman ve Quadlet ile çalıştırılır. **Dağıtım, kalıcı veri, ilk Docker geçişi ve sunucu ayarları** [kurulum kılavuzunda](DEPLOY.md) yer alır.

Open WebUI v0.13.5 yerel olarak [127.0.0.1:3090](http://127.0.0.1:3090/) adresinde çalışır. **GPT‑6.2 Sol** varsayılan sohbet modelidir. Model seçicide CCR kataloğundaki sekiz modelin düzenlenebilir önayarı yer alır. **Araştırma** ve **Çalışma Modu** GPT‑6.2 Sol’u farklı talimatlarla açar. Aşağıdaki menü adları İngilizce arayüzdeki adlardır.

| Özellik | Bu kurulum | Nerden ayarlanır |
| --- | --- | --- |
| Model seçimi, akışlı yanıt, Effort | CCR’nin sekiz modeline özel önayar ve iki çalışma modu | Model seçici, **Model controls**, **Settings → Models** |
| Web araması ve kaynaklar | Yerleşik DDGS, bağlantı okuma ve kaynak paneli | Sohbet **+ → Web Search**, **Admin Settings → Web Search** |
| Çok adımlı araştırma | Düzenlenebilir Araştırma önayarı, arama ve dosya araçları | **Workspace → Models**, sohbet **+** menüsü |
| Görsel anlama ve dosyalar | Görsel ve ekran görüntüsü, PDF/belge/CSV yükleme, tam metin veya ilgili pasajlar | **+ → Upload Files**, **Admin Settings → Documents** |
| Python, veri analizi ve grafik | Python 3.14, tarayıcıda otomatik araç veya elle **Run**, CSV/Excel ve dosya çıktıları | **+ → Code Interpreter**, **Admin Settings → Code Execution**, [Python ayrıntıları](#python-kod-çalıştırma) |
| Görsel üretimi ve düzenleme | CCR üzerinden GPT Image 2 üretimi. Düzenleme için multipart destekleyen Images bağlantısı | **+ → Image**, **Admin Settings → Images & Videos** |
| Kısa video | İsteğe bağlı OpenRouter bağlantısı, ayrı API anahtarı | **+ → Video**, **Admin Settings → Images & Videos** |
| Sesli sohbet, dikte ve seslendirme | Yerel Whisper ve Speaches CPU üzerinde Piper | **Settings → Audio**, **Admin Settings → Audio** |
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
- CCR temel model listesi sağlayıcının `/v1/models` kataloğundan gelir. Her sohbet modelinin seçicide ayrı bir önayarı bulunur. `Codex API/...` kimlikleriyle açılmış eski sohbetler çalışmaya devam eder. Yönetici yeni bir model eklenince aşağıdaki komutla kataloğu eşitleyebilir. Komut eksik önayarları ve araç varsayılanlarını ekler. Varsa özel model ayarlarını ve erişim izinlerini korur.

```sh
docker compose exec -T webui python - --sync-catalog < configure_webui.py
```

Başlık, etiket ve takip soruları için **Admin Settings → Tasks** bölümünden ayrı görev modeli ve parametreleri seçilebilir. Model önayarları için **Access** paylaşımı, **System Prompt** davranışı, **Knowledge** kaynakları ve **Advanced Params** sağlayıcı parametrelerini yönetir. [Model ve kontrol ayarları](https://docs.openwebui.com/features/workspace/models/)

## Arama ve araştırma

**+ → Web Search**, Open WebUI’nin yerleşik DDGS aramasını ve bağlantı okuyucusunu açar. DDGS için API anahtarı veya ayrı container gerekmez. **Admin Settings → Web Search** altında motoru, sonuç sayısını, alan adı filtrelerini ve sayfa okuyucusunu değiştirebilirsin. **Araştırma** önayarı birden çok arama yapar ve kaynakları karşılaştırır. [Open WebUI DDGS](https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/)

## Görsel üretimi ve düzenleme

Open WebUI’nin **CCR / Codex Images** bağlantısı, görsel üretimi ve düzenleme için CCR’nin OpenAI uyumlu Images API’sine gider. Varsayılan model `gpt-image-2`. CCR’de mevcut **Codex API** sağlayıcısının Images API yeteneğini ve modelini önce [etkinleştir](DEPLOY.md#ccr-gorsel-apisini-bagla). Sohbet modeli seçiminden bağımsız olarak görsel bağlantısı ve modeli seçilebilir. [Open WebUI görsel bağlantıları](https://docs.openwebui.com/features/chat-conversations/image-generation-and-editing/)

| Ayar | Konum ve davranış |
| --- | --- |
| Model | **Admin Settings → Images & Videos → Manage Image Connections → Model IDs**. Model kimliği CCR’dekiyle eşleşir. |
| Boyut | Üretim bağlantısının **Size** alanı. Varsayılan `auto`. Aralık ve ölçüler sağlayıcının modeline bağlı. |
| Kalite ve çıktı | Bağlantının **Additional Parameters** alanı, sağlayıcının kabul ettiği `quality`, `output_format`, `background` gibi alanları üretim isteğine ekler. Düzenleme desteğini seçtiğin sağlayıcı belirler. |
| Düzenleme | **Manage Image Connections** altında **Edit** yeteneğini ve varsayılan düzenleme modelini seç. Referans sayısı ve formatları sağlayıcıya bağlı. |

CCR imajı, Codex’e giden multipart düzenleme isteklerindeki dosyaları JSON görsel referanslarına dönüştürür. **CCR / Codex Images** bağlantısında düzenleme bir kez etkinleştirilir. Sonraki değişiklikleri WebUI yönetim panelinden yapabilirsin. [WebUI düzenleme biçimi](https://docs.openwebui.com/troubleshooting/image-generation/#openai-compatible-image-edits)

Önceki uygulama, upstream görseli istenen piksel ölçüsüne kendi içinde dönüştürüyordu. Bu sürümde nihai ölçüyü sağlayıcı belirler. Tam `1080×1350` gibi bir çıktı gerektiğinde WebUI’nin tarayıcıdaki Python aracıyla görseli yeniden boyutlandırıp **Files** sekmesinden alabilirsin.

## Video

GPU’suz sunucu için Open WebUI’nin yerleşik OpenRouter video bağlantısı kullanılabilir. **Admin Settings → Images & Videos → Manage Video Connections** altında OpenAI uyumlu bağlantı ekle, taban adresi olarak `https://openrouter.ai/api/v1` gir ve kendi OpenRouter anahtarını kullan. **Advanced → Provider** alanında **OpenRouter** seç. **Model IDs** boş bırakırsan katalog sağlayıcıdan gelir. Boyut, süre, ek parametreler ve grup erişimleri aynı bağlantıdan yönetilir. **Video Generation** anahtarını aç ve sohbetten **+ → Video** seç. [Open WebUI video bağlantıları](https://docs.openwebui.com/features/chat-conversations/image-generation-and-editing/video-generation/) · [OpenRouter video kataloğu ve ücretleri](https://openrouter.ai/collections/video-models/)

Yalnızca mevcut ChatGPT aboneliği ve CCR oturumuyla kurulduğunda yeni video üretimi için bağlı bir sağlayıcı bulunmaz. Eski `ccr-storyboard-video` bağlantısı geçişte devre dışı bırakılır. WebUI’ye kaydedilmiş sohbet ekleri yerinde durur. Eski video işlerinin ve çıktılarının ayrıca saklandığı hacim [geçiş kılavuzunda](DEPLOY.md#eski-medya-servisinden-gecis) belirtilmiştir.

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

## Open Terminal geliştirme makinesi

`compose.terminal.yaml`, mevcut Compose kurulumuna isteğe bağlı bir Open Terminal servisi ekler. Linux ortamında Bash, Git, Python, Node.js, C++, Go, Rust/Cargo, Java/Maven, .NET, PowerShell 7, PHP ve Composer bulunur. Next.js ve Laravel bağımlılıkları proje içinde kurulur. Windows `cmd.exe` ve `.bat` için WebUI’ye bir Windows makinesi bağlanabilir.

Terminal bağlantısı için yerel ve Git tarafından yok sayılan `secrets/open-terminal.key` dosyasına rastgele bir anahtar yaz. Bu dosya, konteynerin UID 1000 kullanıcısı tarafından okunabilmeli. Mevcut CCR istemci anahtarını WebUI’ye vermeye devam et ve terminali şu şekilde başlat.

```sh
docker compose -f compose.yaml -f compose.terminal.yaml up -d --build webui open-terminal
```

**Admin Settings → Integrations → Machines** altında `http://open-terminal:8000` adresini Bearer anahtarıyla ekle ve erişimi yönetici hesaplarına sınırla. Sohbetin makine menüsünden terminali seç. [Open Terminal bağlantısı](https://docs.openwebui.com/features/open-terminal/setup/connecting/)

Open Terminal, sohbetler arasında aynı konteyneri ve çalışma alanını kullanır. Projeler `terminal-data` hacmindeki `/home/user` altında kalır ve konteyner yeniden oluşturulduğunda korunur. Hacmi ayrıca silersen bu dosyalar da silinir. Çalışan komutlar, açık shell oturumları ve `/tmp` içeriği konteyner durduğunda kaybolur.

Terminal, UID/GID `1000:1000` ile ayrıcalıksız çalışır. Linux capability’leri kaldırılır, `no-new-privileges` uygulanır ve kök dosya sistemi salt okunurdur. Projeler için `/home/user`, geçici dosyalar için `/tmp` ve `/run` yazılabilir. Terminal anahtarı salt okunur bağlanır. Docker araçları baz imajda bulunur. İçeride Docker daemon çalıştırılmaz ve host Docker soketi bağlanmaz. Tarayıcı, masaüstü ve ayrı ajan servisleri varsayılan olarak kapalıdır.

Varsayılan sınırlar 2 CPU, 2,5 GiB RAM (`2560m`) ve 256 süreçtir. RAM sınırı önceden bellek ayırmaz. Bu sınırlar `OPEN_TERMINAL_CPUS`, `OPEN_TERMINAL_MEMORY` ve `OPEN_TERMINAL_PIDS_LIMIT` ile değiştirilebilir.

Terminal ile WebUI ayrı bir Docker ağı üzerinden haberleşir. Terminal host portu yayınlamaz. Paket indirmek için dış ağ açık gelir. Çevrimdışı çalıştırmak için Compose ortamında `OPEN_TERMINAL_OFFLINE=true` ayarlanabilir. Ağ ayarını değiştirmek, terminal ağını yeniden oluşturmayı gerektirir. [Open Terminal güvenliği](https://docs.openwebui.com/features/open-terminal/advanced/security/)

### Kullanıcı başına çalışma alanı

`compose.machines.yaml` ayrı bir Terminals orchestrator ekler. **Open Terminal (Kişisel)** şablonu her kullanıcı için ayrı `/home/user` oluşturur. Konteyner ilk istekte açılır ve 10 dakika boşta kalınca kaldırılır. Proje dosyaları `secrets/machines/data/terminals/` altında son kullanımdan itibaren 30 gün saklanır. Eski ortak terminalin dosyaları kendi `terminal-data` hacmindedir.

Yerel `secrets/machines.env` dosyasına rastgele bir `MACHINES_API_KEY` yaz. Proje dizininden şu komutu çalıştır. `MACHINES_DOCKER_GID` bu hostun Docker soket grubuna göre ayarlanır.

```sh
mkdir -p secrets/machines/data/terminals secrets/machines/socket
MACHINES_DOCKER_GID="$(stat -c %g /var/run/docker.sock)" \
  docker compose -f compose.yaml -f compose.terminal.yaml -f compose.machines.yaml up -d machines
```

WebUI’de **Admin Settings → Integrations → Machines** altında `http://machines:3000` adresini Terminals bağlantısı olarak Bearer anahtarıyla ekle. `user` kapsamlı şablon için `local/ccr-open-terminal:dev`, `idle_timeout_minutes: 10`, `retention_period_minutes: 43200` ve `memory_limit: 2560Mi` kullan. Bağlantı erişimi varsayılan olarak yönetici hesaplarıyla sınırlıdır.

Host Docker soketi yalnızca ağ arayüzü olmayan API aracısına bağlıdır. Orchestrator ona ayrı bir Unix soketiyle ulaşır. Aracı, işlemleri bu kurulumun konteynerleri ve seçili imajla sınırlar. Çalışma konteynerleri UID/GID `1000:1000`, salt okunur kök dosya sistemi, düşürülmüş capability’ler ve Docker soketi olmadan başlar. [Resmî Terminals kurulumu](https://github.com/open-webui/terminals#quick-start)

## Dikte, seslendirme ve standart sesli sohbet

- Mikrofon ve yüklenen ses için yerel Faster Whisper **`base`** kullanılır. **Admin Settings → Audio → Speech-to-Text** bölümünden Whisper modeli değiştirilebilir. Kullanıcı dil seçimini **Settings → Audio** altında yapabilir.
- **Read Aloud** ve standart **Voice Mode**, Speaches CPU imajındaki Piper’ı kullanır. Varsayılan Türkçe model `speaches-ai/piper-tr_TR-dfki-medium`, İngilizce seçenek `speaches-ai/piper-en_US-lessac-medium`. **Admin Settings → Audio → Text-to-Speech → Model** alanından varsayılan modeli seç. Bu Piper modellerinde **Voice** değeri `0`. İlk model indirmeleri kalıcı konuşma hacmine yazılır. [Speaches ses API’si](https://speaches.ai/usage/text-to-speech/)
- Standart sesli görüşme mikrofon girdisini Whisper ile yazıya çevirir, seçilen CCR sohbet modeline yollar ve metni Speaches üzerinden okur. **Capture** tarayıcı izniyle görüntüyü sohbete ekler. Realtime ses için **Audio → Voice calls → Realtime** altında uyumlu bir bağlantı gerekir. [Open WebUI Voice Mode](https://docs.openwebui.com/features/chat-conversations/chat-features/voice-mode/)

## Kişiselleştirme, projeler ve otomasyon

- **Personalization → Memory** ile hatırlama tercihini açıp kapatabilir, anıları inceleyebilir, elle girebilir veya silebilirsin. **Temporary Chat** ayrı bir geçici sohbet açar. Kullanıcı genel talimatları ve modelin sistem talimatı ayrı saklanır. [Bellek](https://docs.openwebui.com/features/chat-conversations/memory/)
- Bir klasörde sohbet, not, bilgi ve otomasyon bir arada durabilir. Klasör ayarlarından varsayılan talimatı ve kaynakları seç. **Workspace → Models** ile kendi asistanını, **Workspace → Prompts** ile yeniden kullanılabilir `/` şablonlarını oluştur. [Proje klasörleri](https://docs.openwebui.com/features/chat-conversations/chat-features/conversation-organization/)
- **Automations → New Automation** içinde talimat, model, zamanlama ve sonuç klasörü seçilir. **Run now** elle çalıştırır. Otomasyon modelin kaydedilmiş varsayılanlarını kullanır. **Calendar** yerel etkinlikleri, görev araçları sohbetin iş adımlarını yönetir. Alt görevler kaydedilen sohbetlerde mevcut. [Otomasyonlar](https://docs.openwebui.com/features/chat-conversations/chat-features/automations/)
- **Admin Panel → Users** kullanıcı ekleme, rol ve hesap yönetimi içindir. Model ve medya erişimleri **Access** ayarından kullanıcı veya gruba verilebilir. **Integrations** altında MCP veya OpenAPI servisi eklenebilir. OpenAI hesabındaki bağlı uygulamalar için ilgili serviste ayrı bir bağlantı oluşturulur. [MCP bağlantıları](https://docs.openwebui.com/features/extensibility/mcp/)

## Docker üzerinden yönetilen ayarlar

Günlük değişikliklerde WebUI yönetici ayarlarını kullan. Aşağıdaki değişkenler ilk kurulum ve eski bağlantıların geçişi için kullanılır. Panelde kaydedilen ayarlar sonraki açılışlarda önceliklidir.

| Değişken | İşlev ve varsayılan |
| --- | --- |
| `CCR_CLIENT_KEY` | CCR arayüzünde oluşturduğun istemci anahtarı. Compose için yerel `.env`, Podman için [sunucudaki ortak ENV dosyası](DEPLOY.md#sunucuyu-hazırla). |
| `CCR_IMAGE_MODEL` | İlk WebUI görsel bağlantısının modeli, `gpt-image-2`. |
| `WEB_SEARCH_ENGINE` | WebUI arama motoru. DDGS için değer `duckduckgo`. |
| `AUDIO_TTS_MODEL`, `AUDIO_TTS_VOICE` | WebUI’nin seslendirme modeli ve sesi, `speaches-ai/piper-tr_TR-dfki-medium` ve `0`. |
| `PRELOAD_MODELS` | Speaches container’ında açılışta indirilen modeller. Varsayılan JSON liste Türkçe DFKI ve İngilizce Lessac Piper modellerini içerir. Podman’da `speech.env` üzerinden değişir. |

Yeni kurulumda WebUI’de ilk yönetici hesabını oluşturduktan sonra katalog önayarlarını ve bağlantıları yükle.

```sh
docker compose up -d --build
docker compose exec -T webui python - --browser-features < configure_webui.py
```

Mevcut Docker kurulumundan geçerken [servis ve veri geçişi](DEPLOY.md#eski-medya-servisinden-gecis) adımlarını izle.
