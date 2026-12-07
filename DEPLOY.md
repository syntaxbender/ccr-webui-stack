# Rootless Podman dağıtımı

## İmajlar ve veri hacimleri

| Servis | GHCR imajı | Kalıcı hacim ve konteyner yolu |
| --- | --- | --- |
| CCR | `ghcr.io/syntaxbender/ccr-webui-stack-ccr:latest` | `ccr-data` → `/data` |
| Open WebUI | `ghcr.io/syntaxbender/ccr-webui-stack-webui:latest` | `ccr-chat_webui-data` → `/app/backend/data` |
| Speaches CPU | `ghcr.io/syntaxbender/ccr-webui-stack-speech:latest` | `ccr-speech-data` → `/home/ubuntu/.cache/huggingface/hub` |

CCR hacminde yönlendirici ayarları, Codex oturumu, istemci anahtarları, kotalar ve istek logları bulunur. WebUI hacminde kullanıcılar, sohbetler, bellek, yüklenen dosyalar, ayarlar ve oturum için kullanılan WebUI anahtarı bulunur. Aynı hacimler her yeniden başlatmada bağlanır. Canlı bir sohbet akışı servis yeniden başlarsa kesilebilir.

Üç `.container` dosyası kalıcı hacimleri doğrudan adlarıyla bağlar. Her servis başlamadan önce `podman volume exists` ile kendi hacmini kontrol eder. Hacim eksikse başlangıç hata verir. Ortak ağ dördüncü Quadlet dosyasında tanımlanır. [Podman hacim kontrolü](https://docs.podman.io/en/stable/markdown/podman-volume-exists.1.html)

Speaches CPU imajı, Piper modellerini ilk çalıştırmada indirir ve konuşma hacminde önbelleğe alır. WebUI ilk ses indirmesiyle paralel başlar. Speaches yalnızca container ağında dinler. [Speaches CPU kurulumu](https://speaches.ai/installation/)

## Build ve GHCR

[GitHub Actions workflow’u](.github/workflows/publish.yml), public repodaki standart `ubuntu-latest` runner’da üç imajı build eder. `main` üzerinde testlerden geçen commit hem `sha-<tam-commit>` hem `latest` etiketiyle GitHub Container Registry’ye gönderilir. Registry yayını için workflow’un kendi `GITHUB_TOKEN` yetkisi kullanılır. İlk yayından sonra GitHub’da yeni paketin **Package settings → Change visibility → Public** ayarını yap. Public paketler hosttan anonim çekilebilir. [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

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

Gereksinimler Linux `amd64`, cgroup v2, Quadlet destekli Podman 5.x ve rootless kullanıcı için subordinate UID/GID aralıklarıdır. Host yöneticisi servis hesabına linger uygular. Aşağıdaki `ccrstack` örnek kullanıcı adıdır.

```sh
sudo loginctl enable-linger ccrstack
```

Kalan komutları servis hesabının oturumunda yürüt. `ccr.env`, `webui.env` ve `speech.env` dosyaları servise özgü ayarları taşır. Bu üç dosya boşken varsayılanlar kullanılır. CCR istemci anahtarı `ccr-client.env` üzerinden WebUI’ye verilir. Bu dosyaları sunucuda oluştur. Arama, görsel ve ses ayarları [özellik kılavuzunda](README.md#docker-üzerinden-yönetilen-ayarlar) listelenir.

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

Quadlet tanımlarını yükle ve önce CCR’yi başlat. Taşınan hacimler mevcut ayarları getirir.

```sh
install -m 0644 quadlet/*.container quadlet/*.network \
  "$HOME/.config/containers/systemd/"
systemctl --user daemon-reload
systemctl --user start ccr-router.service
```

CCR arayüzünde bir istemci anahtarı oluştur veya önceki anahtarın değerini kullan. Sunucudaki `~/.config/ccr-webui-stack/ccr-client.env` dosyasına aşağıdaki biçimde tek satır ekle.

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

<a id="ccr-gorsel-apisini-bagla"></a>

## CCR görsel API'sini bağla

1. CCR’de **Providers → Codex API → Edit → Custom model** yoluyla `gpt-image-2` modelini ekle ve kaydet. Aynı sağlayıcıda mevcut OAuth oturumunu ve sohbet modellerini kullan.
2. Sağlayıcıda Responses ile birlikte Images yeteneğini kontrol et. Gerekirse **Advanced settings** altında protokol otomatik algılamasını açıp **Check Connection** ile yenile. WebUI için gereken protokol `openai_image_generations`.
3. WebUI’de **Admin Settings → Images & Videos → CCR / Codex Images** altında OpenAI uyumlu adres `http://ccr-gateway:8080/v1`, model `gpt-image-2` ve **Size** `auto` ile bağlantıyı doğrula. Sohbette bir görsel oluştur. Görsel modelini sohbet seçicisinden gizlemek için katalog eşitlemesini çalıştır.

```sh
podman exec ccr-webui sh -ec 'python - --sync-catalog < /opt/ccr-webui/configure_webui.py'
```

WebUI’nin düzenleme istekleri için multipart destekleyen bir sağlayıcı bağla. OpenAI Images API için `https://api.openai.com/v1` adresi ve ayrı API anahtarıyla ikinci bir OpenAI uyumlu bağlantı oluştur, **Edit** yeteneğini aç ve varsayılan düzenleme modelini seç. API anahtarını sunucudaki yönetici paneline gir. [CCR sağlayıcı ayarları](https://ccrdesk.top/en/configuration/providers/) · [Open WebUI görsel bağlantıları](https://docs.openwebui.com/features/chat-conversations/image-generation-and-editing/)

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

Üç Quadlet `AutoUpdate=registry` ile `latest` etiketini izler. Linger sayesinde user timer, kullanıcı oturumu kapalıyken de çalışır. Güncelleme konteynerleri yeniden başlatır ve mevcut hacimleri tekrar bağlar. Quadlet veya `.env` değişikliklerini sunucuda uygula ve ilgili user service’i yeniden başlat.

```sh
systemctl --user enable --now podman-auto-update.timer
podman auto-update --dry-run
```

Quadlet’ler konteyner çıktısını `journald`’a yazar. Hostta reboot sonrası logları da saklamak için yönetici `journald` altında `Storage=persistent` ve ihtiyaca göre saklama sınırları ayarlayabilir. CCR’nin istek logu veritabanı bundan bağımsız olarak `ccr-data` hacminde durur. [journald kalıcı saklama](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html)

```sh
journalctl --user -u ccr-router.service -u ccr-webui.service -u ccr-speech.service
```
