# Rootless Podman dağıtımı

## İmajlar ve veri hacimleri

| Servis | İmaj | Kalıcı hacim ve konteyner yolu |
| --- | --- | --- |
| CCR | `ghcr.io/syntaxbender/ccr-webui-stack-ccr:latest` | `ccr-data` → `/data` |
| Open WebUI | `ghcr.io/syntaxbender/ccr-webui-stack-webui:latest` | `ccr-chat_webui-data` → `/app/backend/data` |
| Speaches CPU | `ghcr.io/syntaxbender/ccr-webui-stack-speech:latest` | `ccr-speech-data` → `/home/ubuntu/.cache/huggingface/hub` |
| Terminals yöneticisi (private) | `ghcr.io/syntaxbender/ccr-webui-stack-orchestrator:latest` | `~/containers/ccrstack/machines` → `/app/data` |
| Podman API aracısı | `ghcr.io/syntaxbender/ccr-webui-stack-machines-api:latest` | Kullanıcı runtime soketi ve çalışma dizinleri |
| İsteğe bağlı Open Terminal | `ghcr.io/syntaxbender/ccr-webui-stack-terminal:latest` | Kullanıcının ayrı proje dizini → `/home/user` |

CCR hacminde yönlendirici ayarları, Codex oturumu, istemci anahtarları, kotalar ve istek logları bulunur. WebUI hacminde kullanıcılar, sohbetler, bellek, yüklenen dosyalar, ayarlar ve oturum için kullanılan WebUI anahtarı bulunur. Aynı hacimler her yeniden başlatmada bağlanır. Canlı bir sohbet akışı servis yeniden başlarsa kesilebilir.

CCR, WebUI ve Speaches, adlandırılmış hacimlerini bağlamadan önce `podman volume exists` ile kontrol eder. Terminals ayarları, şablonları ve çalışma dizinleri `~/containers/ccrstack/machines` altında bulunur. Bu dizini taşırken veritabanı ile proje dizinlerini birlikte yedekle. [Podman hacim kontrolü](https://docs.podman.io/en/stable/markdown/podman-volume-exists.1.html)

Speaches CPU imajı, Piper modellerini ilk çalıştırmada indirir ve konuşma hacminde önbelleğe alır. WebUI ilk ses indirmesiyle paralel başlar. Speaches yalnızca container ağında dinler. [Speaches CPU kurulumu](https://speaches.ai/installation/)

## Build ve GHCR

[GitHub Actions](.github/workflows/publish.yml) altı imajı derler ve sınar. Herkese açık beş imajı bu repo, kişisel Terminals imajını ayrı bir private repo yayımlar. Terminal yaşam döngüsü testi `ubuntu-24.04` üzerinde rootless Podman ve systemd kullanıcı soketiyle çalışır. Beş public imaj da testleri geçip `sha-<tam-commit>` etiketiyle yayımlandıktan sonra iş akışı `main` dalının güncelliğini kontrol eder, `latest` etiketlerini ilerletir ve iki etiketin aynı manifesti gösterdiğini doğrular. Yayın için GitHub Actions’ın sağladığı `GITHUB_TOKEN` kullanılır.

CCR imajı, [build betiğinde](docker/build-ccr.sh) sabitlenen [CCR fork’u](https://github.com/syntaxbender/claude-code-router) commit’inden, fork’un kendi Dockerfile’ı ile derlenir. CCR’nin sürüm hazırlığında kullandığı iki [ai-gateway kaynak yaması](https://github.com/syntaxbender/claude-code-router/blob/6efb2304110943782ddd501ba985c2b2f29efb9a/build/patches/README.md) aynı sırayla uygulanır. Yerelde aynı imajı derleyip görsel düzenleme testini çalıştırabilirsin.

```sh
bash docker/build-ccr.sh local/ccr-router:fork
docker run --rm --network none --entrypoint node \
  -v "$PWD/tests:/tests:ro" local/ccr-router:fork /tests/ccr_image_edits.cjs
```

CCR, WebUI, Speaches, Open Terminal ve Podman API aracısı herkese açıktır. **`ccr-webui-stack-orchestrator` paketini private tut.** Bu imaj kişisel ve ticari olmayan kullanım içindir. İş akışı ilk yayında paketi uygulama içermeyen bir `visibility-check` etiketiyle oluşturur. Özel yayın, GHCR üzerinden giriş yaparak paketi okuyabilmeli ve GHCR anonim erişimi reddetmelidir. Aksi halde yayın durur. [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) · [Terminals lisansı](https://github.com/open-webui/terminals/blob/d8532cf/LICENSE)

Terminal araçlarını değiştirmek için `Dockerfile.terminal` dosyasını düzenle. `OPEN_TERMINAL_BASE_IMAGE` ve `DOTNET_SDK_PACKAGE` build argümanları, aynı isimli GitHub Actions repository variables ile de ayarlanabilir. Quadlet imaj referanslarında yayın etiketi kullanılır ve digest değiştiğinde Podman yeni imajı çeker. `sha-…` etiketi belirli bir yayına dönmek için kullanılabilir.

## İlk geçişte Docker verisini taşı

Yeni kurulum için sunucu hazırlığına geç. Mevcut kurulumu taşırken önce video işlerinin bitmesini bekle. Kaynak Docker hostunda WebUI ve CCR’yi durdurup hacimlerin tamamını özel bir dizine arşivle. Bu işlem `.sqlite-wal`, dosya yüklemeleri ve oturum anahtarlarını da kapsar. Docker `json-file` loglarını arşivlemek istersen aynı özel dizine `docker logs --timestamps` çıktısını alabilirsin.

```sh
umask 077
backup_dir="$HOME/ccr-webui-backup-$(date +%F-%H%M%S)"
mkdir -m 700 "$backup_dir"
docker stop ccr-chat-webui-1 claude-code-router

for volume in ccr-data ccr-chat_webui-data; do
  docker run --rm --network none \
    --mount "type=volume,src=$volume,dst=/source,readonly" \
    alpine:3.22 tar -C /source -cpf - . > "$backup_dir/$volume.tar" || exit 1
done
```

Arşivleri hedef sunucuya özel olarak aktar. Hedefte Podman servis hesabı altında, yeni ve boş hacimlere içe aktar. Çalışan bir servisten alınmış yeni kayıtları korumak için bu ilk içe aktarma adımını yalnızca boş hedefte uygula.

```sh
for volume in ccr-data ccr-chat_webui-data; do
  podman volume create "$volume" || exit 1
  podman volume import "$volume" "$backup_dir/$volume.tar" || exit 1
done
podman volume create --ignore ccr-speech-data
```

İlk çalıştırmadan sonra CCR istemci anahtarının çalıştığını, önceki WebUI hesabına giriş yapılabildiğini ve geçmiş sohbetler ile eklerin açıldığını doğrula. Kaynak Docker hacimlerini ve bu arşivleri geçiş doğrulanana kadar sakla. İmaj sürümünü geri almak için önceki `sha-...` etiketi kullanılabilir. Veritabanı şeması da değiştiyse o sürüme ait veri yedeğini kullan.

## Sunucuyu hazırla

Gereksinimler Linux `amd64`, cgroup v2, Netavark ve Aardvark DNS kullanan, Quadlet destekli Podman 4.9.3 veya üzeri ve rootless kullanıcı için subordinate UID/GID aralıklarıdır. Host yöneticisi servis hesabına linger uygular. Aşağıdaki `ccrstack` örnek kullanıcı adıdır.

```sh
sudo loginctl enable-linger ccrstack
```

Kalan komutları servis hesabının oturumunda yürüt. `ccr.env`, `webui.env` ve `speech.env` dosyaları servise özgü ayarları taşır. CCR için yönetim anahtarı zorunludur. WebUI ve Speaches ayarları boşken varsayılanlar kullanılır. CCR istemci anahtarı `ccr-client.env` üzerinden WebUI’ye verilir. Bu dosyaları sunucuda oluştur. Arama, görsel ve ses ayarları [özellik kılavuzunda](README.md#docker-üzerinden-yönetilen-ayarlar) listelenir.

Temiz bir kurulumda üç boş hacmi bir kez oluştur. Docker’dan taşıdıysan içe aktardığın hacimleri kullan. Mevcut bir Podman kurulumunda aynı hacim adlarının bulunduğunu `podman volume ls` ile kontrol et.

```sh
podman volume create --ignore ccr-data
podman volume create --ignore ccr-chat_webui-data
podman volume create --ignore ccr-speech-data
```

```sh
umask 077
mkdir -p "$HOME/.config/ccr-webui-stack" "$HOME/.config/containers/systemd"
touch "$HOME/.config/ccr-webui-stack/ccr.env" \
      "$HOME/.config/ccr-webui-stack/webui.env" \
      "$HOME/.config/ccr-webui-stack/speech.env" \
      "$HOME/.config/ccr-webui-stack/ccr-client.env"
chmod 600 "$HOME/.config/ccr-webui-stack/"*.env
```

`quadlet-services` ile dağıtım yapıyorsan `archive/quadlet-containers/ccrstack` ağacını ancak dağıtım zamanı etkin dizine taşı. Arşivdeyken bu servisler başlamaz. Bu ağaç `ccr-router.env`, `ccr-webui.env` ve `ccr-speech.env` dosyalarını `~/.config/containers/systemd` altında bekler. Bu kurulumda `CCR_CLIENT_KEY`, `ccr-webui.env` içine yazılır. Aşağıdaki yükleme komutları bu reponun tek başına kullanıldığı kurulum içindir.

CCR’nin yönetim anahtarını ilk çalıştırmadan önce parola yöneticinde oluştur. En az 32 rastgele bayt kullan. `ccr.env` dosyasına `CCR_WEB_AUTH_TOKEN` adıyla kaydet. Rollout arşivindeki eşdeğer dosya `ccr-router.env`. Yerel Docker’da aynı dosyayı CCR’yi oluştururken `--env-file` ile ver. Anahtar yoksa veya 32 karakterden kısaysa CCR başlamaz. Daha önce loglara çıkmış bir değeri tekrar kullanma. Eski loglar ve dış reverse proxy kayıtları ayrıca korunmalı. Yönetim URL’si tarayıcı geçmişinde kalabilir.

Quadlet tanımlarını yükle ve önce CCR’yi başlat. Taşınan hacimler mevcut ayarları getirir.

```sh
install -m 0644 quadlet/*.container quadlet/*.network \
  "$HOME/.config/containers/systemd/"
install -D -m 0644 quadlet/ccr-machines-setup.service \
  "$HOME/.config/systemd/user/ccr-machines-setup.service"
systemctl --user daemon-reload
systemctl --user start ccr-router.service
```

CCR arayüzünde sağlayıcıyı `CodexAPI` adıyla kaydet. Bir istemci anahtarı oluştur veya önceki anahtarın değerini kullan. Sunucudaki `~/.config/ccr-webui-stack/ccr-client.env` dosyasına aşağıdaki biçimde tek satır ekle.

```dotenv
CCR_CLIENT_KEY=CCR_ARAYUZUNDEN_KOPYALANAN_ANAHTAR
```

WebUI’yi başlat. WebUI, Speaches CPU servisini de başlatır.

```sh
systemctl --user start ccr-webui.service
```

WebUI `127.0.0.1:3090`, CCR `127.0.0.1:3458` üzerinden dinler. Temiz WebUI kurulumunda ilk yönetici hesabını oluşturduktan sonra önayarları bir kez yükle. Günlük imaj güncellemeleri mevcut modelleri ve kullanıcı ayarlarını diskten açar.

```sh
podman exec ccr-webui sh -ec 'python - --browser-features < /opt/ccr-webui/configure_webui.py'
```

Anahtarı yenilediğinde `ccr-client.env` içindeki değeri değiştir ve `systemctl --user restart ccr-webui.service` çalıştır. Açılışta WebUI, CCR adresine bağlı sohbet ve görsel bağlantılarındaki anahtarı günceller.

## Güvenlik ayarları ve mevcut kurulum

1. WebUI’yi durdurup verilerini yedekle. 0.14.3 veritabanı şemasını güncelleyebilir. Yeni WebUI, UID ve GID 1000 ile çalışır. Quadlet sadece WebUI'nin adlandırılmış hacminde `:U` kullanarak sahipliği eşler. İlk çalıştırma dosya sayısına göre uzayabilir. Docker’da önceki root kullanıcısına ait hacmi aşağıdaki komutla bir defa hazırla. Hacim adını önceden doğrula.
2. CCR yönetim anahtarını ve Terminals imajını hazırla. Önceki ortak ağa bağlı çalışan terminalleri eski yönetici üzerinden durdur. Kullanıcıların proje dizinlerini koru. Terminals ile Machines API’yi aynı sürüm grubuyla güncelle.
3. Yeni modeller ve görsel bağlantısı varsayılan olarak özeldir. Bir gruba sohbet açmak için hem gizli temel modeli hem önayarı paylaş. Görsel bağlantısı ve terminal şablonu için ayrı izin ver. Kurulum otomasyon, video ve çalışma alanı yetkilerini tüm kullanıcılara açmaz.
4. Mevcut roller otomatik değiştirilmez. Önceki sürümün verdiği genel okuma iznini kaldırmak için aşağıdaki isteğe bağlı komutu kullan. Katalogdaki yöneticiye ait modelleri, önayarları ve CCR görsel bağlantısını kapsar. Tekil kullanıcı ve grup paylaşımları korunur. Tüm kullanıcıların varsayılan video, otomasyon, model, bilgi tabanı ve prompt yönetimi izinleri kapanır.

Docker’ın **durdurulmuş** WebUI hacmi için tek seferlik sahiplik güncellemesi

```sh
docker volume inspect ccr-chat_webui-data >/dev/null &&
docker run --rm --network none --user 0:0 --entrypoint sh \
  -v ccr-chat_webui-data:/data local/ccr-webui:0.14.3 \
  -ec 'chown -hR 1000:1000 /data && chmod 0700 /data'
```

İsteğe bağlı yetki daraltma komutu

```sh
podman exec ccr-webui sh -ec 'python - --restrict-existing-access < /opt/ccr-webui/configure_webui.py'
```

**Gizli değerler.** WebUI, `CCR_CLIENT_KEY` değerini sohbet ve görsel bağlantılarında kalıcı olarak saklar. SQLite ve yedeklerini şifreli diskte, yalnızca servis hesabının okuyabileceği şekilde tut. İstemci anahtarını WebUI’ye özel oluştur ve CCR’de kullanım sınırı tanımla. Yönetim anahtarını bu amaçla kullanma.

| Servis | Bellek üst sınırı | CPU üst sınırı | Süreç sınırı |
| --- | --- | --- | --- |
| WebUI | 3 GiB | 2 | 512 |
| CCR (Quadlet) | 1536 MiB | 1,5 | 256 |
| Speaches | 2 GiB | 2 | 256 |
| Terminals | 512 MiB | 1 | 128 |
| Machines API | 256 MiB | 0,5 | 64 |
| Her çalışan terminal | 2560 MiB | 2 | 256 |

Sınırlar RAM ayırmaz. Eş zamanlı terminallerin toplamı sunucudaki belleği aşabilir. Quadlet için systemd drop-in dosyasında `MemoryMax`, `CPUQuota` ve `TasksMax` değerlerini değiştir. Docker’da Compose içindeki `*_MEMORY` ve `*_CPUS` değişkenlerini kullan. Ayrı yönetilen Docker CCR için eşdeğer sınırlar `--memory=1536m --cpus=1.5 --pids-limit=256`.

## Kişisel Open Terminal’i etkinleştir

Özel yayın iş akışı, Terminals yöneticisini [sabitlenmiş fork commit’inden](https://github.com/syntaxbender/terminals/tree/18fa41b) derler. Özel paketteki `sha-…` etiketi Terminals fork’unun tam commit kimliğini taşır. İlk kurulumda `ccrstack` hesabıyla GHCR’ye giriş yap. Parola isteminde yalnızca `read:packages` izni olan GitHub personal access token (classic) kullan. Quadlet ve [Podman otomatik güncellemesi](https://docs.podman.io/en/v4.9.3/markdown/podman-auto-update.1.html) aynı kalıcı giriş dosyasını kullanır. Bu dosyayı Git’e ekleme veya konteynere bağlama. Token yenilendiğinde giriş komutunu tekrarla.

```sh
umask 077
mkdir -p "$HOME/.config/containers"
podman login --authfile "$HOME/.config/containers/ccr-ghcr.json" --username syntaxbender ghcr.io
podman pull --authfile "$HOME/.config/containers/ccr-ghcr.json" ghcr.io/syntaxbender/ccr-webui-stack-orchestrator:latest
```

Her çalışma alanı için ayrı bir köprü kurulur. Dış ağ varsayılan olarak kapalıdır. Paket indirmek gerekiyorsa `ccr-machines-api.container` için `OPEN_TERMINAL_OFFLINE=false` ayarla. Açık terminalleri durdurup birimleri yeniden yükle ve API servisini yeniden başlat. Bu seçenek tüm yeni terminaller için internet çıkışı sağlar. İç ağ ayarı ana makinedeki bütün servislere karşı bir güvenlik duvarı sağlamaz.

Aynı `ccrstack` oturumunda Terminals anahtarını sunucuda bir kez üret ve sonraki dağıtımlarda aynı dosyayı koru. Quadlet birimleri bu dosya oluşturulduğunda etkinleşir.

```sh
umask 077
mkdir -p "$HOME/.config/containers/systemd"
machines_env="$HOME/.config/containers/systemd/ccr-machines.env"
if [ ! -e "$machines_env" ]; then
  key=$(openssl rand -hex 32) || exit 1
  printf 'MACHINES_API_KEY=%s\n' "$key" > "$machines_env"
  unset key
fi
chmod 0600 "$machines_env"
systemctl --user enable --now podman.socket
systemctl --user daemon-reload
systemctl --user start ccr-machines.service
```

WebUI’de **Admin Settings → Integrations → Machines** altında bir **Terminals** bağlantısı ekle. URL `http://ccr-machines:3000`, kimlik doğrulama **Bearer**, anahtar `ccr-machines.env` içindeki değerdir. Bağlantıyı kullanacak hesaplara veya gruplara erişim ver. Yeni makine şablonunda **User** kapsamını ve `ghcr.io/syntaxbender/ccr-webui-stack-terminal:latest` imajını seç. Servis varsayılanları **2 CPU**, **2,5 GiB RAM**, **10 dakika idle** ve **30 gün dosya saklama** uygular. Saklama süresi son makine kullanımına göre hesaplanır. [Terminals şablonları](https://github.com/open-webui/terminals#templates)

Motor soketini salt okunur bağlamak, API işlemlerini salt okunur yapmaz. Aracı sürecin ele geçirilmesi aynı Podman hesabının bütün kaynaklarını etkileyebilir. Podman soketi yalnızca ağsız `ccr-machines-api` birimine bağlanır. WebUI, CCR, Speech, Terminals ve çalışma konteynerleri ham Podman soketini almaz. Aracı izin verilen GHCR worker imajını çekebilir ve yalnızca terminal konteynerlerini yönetebilir. Podman’ın soket için önerdiği `SecurityLabelDisable` yalnızca aracıya uygulanır. Worker’ların `/home/user` dizini, rootless `keep-id` ile servis kullanıcısının dosya sahipliğine eşlenir. [Podman soket güvenliği](https://docs.podman.io/en/latest/markdown/podman-system-service.1.html#security) · [Podman kullanıcı eşlemesi](https://docs.podman.io/en/latest/markdown/podman-run.1.html#userns-mode)

`ccr-machines.env`, CCR istemci anahtarı, uygulama `.env` dosyaları, Codex oturumu ve veri yedekleri sunucuda kalır. Bunları Quadlet reposuna, container build bağlamına veya GHCR’ye koyma.

<a id="codexapi"></a>

## Mevcut Codex sağlayıcısının adını değiştirme

1. WebUI veritabanının ve CCR ayarlarının yedeğini al. Yeni WebUI imajını kur.
2. CCR'de **Providers → Codex API → Edit** ekranında mevcut sağlayıcının adını `CodexAPI` yap ve kaydet. Sağlayıcıyı silme. Model kimliklerinde boşluk varsa katalog eşitlemesi hiçbir model yazmadan durur.
3. Aşağıdaki komutlardan kendi kurulumuna uygun olanı çalıştır. Eşitleme, `ccr-gpt-6.2-sol` gibi mevcut önayarların kimliklerini, özel ayarlarını ve izinlerini koruyarak yeni sağlayıcıya bağlar. Araştırma ve Çalışma Modu da yeni bağlantıyı kullanır.

```sh
# Podman
podman exec ccr-webui sh -ec 'python - --sync-catalog < /opt/ccr-webui/configure_webui.py'

# Docker
docker exec ccr-chat-webui-1 sh -ec 'python - --sync-catalog < /opt/ccr-webui/configure_webui.py'
```

4. WebUI'yi yeniden başlat ve model listesini yenile. Doğrudan `Codex API/...` seçilmiş eski bir sohbette gerekirse açılır listeden ilgili önayarı tekrar seç. Eşitleme geçmiş mesajlara dokunmaz.

<a id="ccr-gorsel-apisini-bagla"></a>

## CCR görsel API'sini bağla

1. CCR’de **Providers → CodexAPI → Edit → Custom model** yoluyla `gpt-image-2` modelini ekle ve kaydet. Aynı sağlayıcıda mevcut OAuth oturumunu ve sohbet modellerini kullan.
2. Sağlayıcıda Responses ile birlikte Images yeteneğini kontrol et. Gerekirse **Advanced settings** altında protokol otomatik algılamasını açıp **Check Connection** ile yenile. WebUI için gereken protokol `openai_image_generations`.
3. WebUI’de **Admin Settings → Images & Videos → CCR / Codex Images** altında OpenAI uyumlu adres `http://ccr-gateway:8080/v1`, model `gpt-image-2` ve **Size** `auto` ile bağlantıyı doğrula. Sohbette bir görsel oluştur. Görsel modelini sohbet seçicisinden gizlemek için katalog eşitlemesini çalıştır.

```sh
podman exec ccr-webui sh -ec 'python - --sync-catalog < /opt/ccr-webui/configure_webui.py'
```

Görsel düzenleme için bu reponun CCR imajını kullan. WebUI başlangıçta **CCR / Codex Images** bağlantısında **Edit** yeteneğini açar ve varsayılan düzenleme modeli boşsa bağlantının ilk modelini seçer. Bir görsel yükleyip sohbette istediğin değişikliği tarif ederek bağlantıyı doğrula. [CCR sağlayıcı ayarları](https://ccrdesk.top/en/configuration/providers/) · [Open WebUI görsel bağlantıları](https://docs.openwebui.com/features/chat-conversations/image-generation-and-editing/)

<a id="eski-medya-servisinden-gecis"></a>

## Eski medya servisinden geçiş

Çalışan storyboard işlerinin bitmesini bekle. WebUI’ye eklenmiş MP4’ler WebUI veri hacminde, eski iş kayıtları ve servis çıktıları Podman’da `ccr-media-data`, Docker Compose’ta `ccr-chat_media-data` hacminde durur. Bu hacmi ayrı bir arşiv olarak sakla veya yerinde bırak. Yeni sürüm, eski iş kaydını tutan bağlantıyı ve varsayılan video modelini devre dışı bırakır. Diğer sağlayıcıların ayarları kendi kayıtlarından kullanılır.

Podman’da önce yeni `ccr-speech-data` hacmini ve `speech.env` dosyasını oluştur. Eski Quadlet’i bir yedek dizinine taşı, ardından dört yeni Quadlet’i kur. Birim tanımlarının taşınması Podman veri hacimlerini silmez.

Yeni Quadlet’teki `CCR_MIGRATE_MEDIA=true` ayarı, servis geçişini ve WebUI bağlantı taşımasını aynı dağıtıma bağlar. Podman otomatik imaj güncellemesi yeni Quadlet dosyalarını ayrıca yüklemeni gerektirir.

```sh
systemctl --user stop ccr-media.service
mkdir -p "$HOME/.config/ccr-webui-stack/previous-quadlets"
mv "$HOME/.config/containers/systemd/ccr-media.container" \
  "$HOME/.config/ccr-webui-stack/previous-quadlets/"
install -m 0644 quadlet/*.container quadlet/*.network \
  "$HOME/.config/containers/systemd/"
systemctl --user daemon-reload
systemctl --user start ccr-speech.service
systemctl --user restart ccr-webui.service
```

Docker Compose’ta yeni imajları `docker compose up -d --build --remove-orphans` ile başlat. Bu komut eski servis container’ını kaldırır. Medya hacmi eklenmeden kurulmuş bir sürümden geçiyorsan kaldırmadan önce eski container’daki medya dizinini `docker cp` ile arşivle. Tamamlanmış sohbet eklerini WebUI veri hacminde bulabilirsin.

Eski WebUI ayarlarında arama DDGS’ye, seslendirme Speaches’e ve görsel bağlantısı CCR’ye taşınır. Özel video sağlayıcısı eklemek için [WebUI video ayarlarını](README.md#video) kullan.

## Otomatik güncelleme ve servis logları

Sabit servislerin `AutoUpdate=registry` ayarı Quadlet’te belirtilen etiketi izler. Linger sayesinde user timer oturum kapalıyken de çalışır. Güncelleme mevcut veri dizinlerini tekrar bağlar. Open Terminal worker’larını doğrudan Terminals oluşturur. Yeni bir worker gerektiğinde orchestrator, GHCR’deki `latest` etiketini en fazla beş dakikada bir yeniden kontrol eder. Aktif ortamlar bir sonraki oluşturulmalarında yeni imajı alır. Quadlet veya `.env` değişikliklerini sunucuda uygula ve ilgili user service’i yeniden başlat.

```sh
systemctl --user enable --now podman-auto-update.timer
podman auto-update --dry-run
```

Quadlet’ler konteyner çıktısını `journald`’a yazar. Hostta reboot sonrası logları da saklamak için yönetici `journald` altında `Storage=persistent` ve ihtiyaca göre saklama sınırları ayarlayabilir. CCR’nin istek logu veritabanı bundan bağımsız olarak `ccr-data` hacminde durur. [journald kalıcı saklama](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html)

```sh
journalctl --user -u ccr-router.service -u ccr-webui.service -u ccr-speech.service
```
