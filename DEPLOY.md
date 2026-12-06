# Rootless Podman dağıtımı

## İmajlar ve veri hacimleri

| Servis | GHCR imajı | Kalıcı hacim ve konteyner yolu |
| --- | --- | --- |
| CCR | `ghcr.io/syntaxbender/ccr-webui-stack-ccr:latest` | `ccr-data` → `/data` |
| Open WebUI | `ghcr.io/syntaxbender/ccr-webui-stack-webui:latest` | `ccr-chat_webui-data` → `/app/backend/data` |
| Medya | `ghcr.io/syntaxbender/ccr-webui-stack-media:latest` | `ccr-media-data` → `/var/lib/ccr-media` |

CCR hacminde yönlendirici ayarları, Codex oturumu, istemci anahtarları, kotalar ve istek logları bulunur. WebUI hacminde kullanıcılar, sohbetler, bellek, yüklenen dosyalar, ayarlar ve oturum için kullanılan WebUI anahtarı bulunur. Aynı hacimler her yeniden başlatmada bağlanır. Medya servisi kabul ettiği video işlerini ve hazır MP4 dosyalarını kalıcı hacme yazar. Yarım kalan işler yeniden başlatmada aynı iş kimliğiyle sıraya alınır. Kaydedilmiş storyboard varsa yeniden kullanılır. Sağlayıcıya gönderilmiş ve henüz kaydedilmemiş bir istek tekrar gönderilebilir. Canlı bir sohbet akışı servis yeniden başlarsa kesilebilir.

Piper ses modelleri ilk çalıştırmada [Piper ses deposundan](https://huggingface.co/rhasspy/piper-voices) indirilir ve medya hacminde kalır. Public imaj Piper çalışma ortamını içerir. İlk indirme sırasında kalan medya özellikleri kullanılabilir.

## Build ve GHCR

[GitHub Actions workflow’u](.github/workflows/publish.yml), public repodaki standart `ubuntu-latest` runner’da üç imajı build eder. `main` üzerinde testlerden geçen commit hem `sha-<tam-commit>` hem `latest` etiketiyle GitHub Container Registry’ye gönderilir. Registry yayını için workflow’un kendi `GITHUB_TOKEN` yetkisi kullanılır. İlk yayından sonra GitHub’da üç paketin **Package settings → Change visibility → Public** ayarını yap. Public paketler hosttan anonim çekilebilir. [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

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
```

İlk çalıştırmadan sonra CCR istemci anahtarının çalıştığını, önceki WebUI hesabına giriş yapılabildiğini ve geçmiş sohbetler ile eklerin açıldığını doğrula. Kaynak Docker hacimlerini ve bu arşivleri geçiş doğrulanana kadar sakla. İmaj sürümünü geri almak için önceki `sha-...` etiketi kullanılabilir. Veritabanı şeması da değiştiyse o sürüme ait veri yedeğini kullan.

## Sunucuyu hazırla

Gereksinimler Linux `amd64`, cgroup v2, Quadlet destekli Podman 5.x ve rootless kullanıcı için subordinate UID/GID aralıklarıdır. Host yöneticisi servis hesabına linger uygular. Aşağıdaki `ccrstack` örnek kullanıcı adıdır.

```sh
sudo loginctl enable-linger ccrstack
```

Kalan komutları servis hesabının oturumunda yürüt. Üç `.env` dosyasını sunucuda elle oluştur. Boş dosyalar varsayılanlarla çalışır. WebUI adresi veya köprü ayarlarını değiştireceksen ilgili dosyaya yalnız o servisin değişkenlerini yaz. Medya değişkenleri [özellik kılavuzunda](README.md#docker-üzerinden-yönetilen-ayarlar) listelenir.

```sh
umask 077
mkdir -p "$HOME/.config/ccr-webui-stack" "$HOME/.config/containers/systemd"
touch "$HOME/.config/ccr-webui-stack/ccr.env" \
      "$HOME/.config/ccr-webui-stack/webui.env" \
      "$HOME/.config/ccr-webui-stack/media.env"
chmod 600 "$HOME/.config/ccr-webui-stack/"*.env
```

WebUI ve medya, CCR’de oluşturduğun istemci anahtarını aynı `ccr_client_key` adlı Podman secret üzerinden alır. Anahtarın bulunduğu sunucudaki özel dosyanın yolunu aşağıdaki örneğe ver.

```sh
podman secret create ccr_client_key /path/to/private/ccr-api.key
```

Quadlet tanımlarını yükle. İlk kez çalıştırıyorsan CCR ve WebUI ayarları kendi servislerinin kullanıcı arayüzünde oluşturulur. Taşınan hacimler mevcut ayarları getirir.

```sh
install -m 0644 quadlet/*.container quadlet/*.network quadlet/*.volume \
  "$HOME/.config/containers/systemd/"
systemctl --user daemon-reload
systemctl --user start ccr-webui.service
```

WebUI `127.0.0.1:3090`, CCR `127.0.0.1:3458` üzerinden dinler. Temiz WebUI kurulumunda ilk yönetici hesabını oluşturduktan sonra önayarları bir kez yükle. Günlük imaj güncellemeleri mevcut modelleri ve kullanıcı ayarlarını diskten açar.

```sh
podman exec ccr-webui sh -ec 'python - --browser-features < /opt/ccr-webui/configure_webui.py'
```

## Otomatik güncelleme ve servis logları

Üç Quadlet `AutoUpdate=registry` ile `latest` etiketini izler. Linger sayesinde user timer, kullanıcı oturumu kapalıyken de çalışır. Güncelleme konteynerleri yeniden başlatır ve mevcut hacimleri tekrar bağlar. Quadlet veya `.env` değişikliklerini sunucuda uygula ve ilgili user service’i yeniden başlat.

```sh
systemctl --user enable --now podman-auto-update.timer
podman auto-update --dry-run
```

Quadlet’ler konteyner çıktısını `journald`’a yazar. Hostta reboot sonrası logları da saklamak için yönetici `journald` altında `Storage=persistent` ve ihtiyaca göre saklama sınırları ayarlayabilir. CCR’nin istek logu veritabanı bundan bağımsız olarak `ccr-data` hacminde durur. [journald kalıcı saklama](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html)

```sh
journalctl --user -u ccr-router.service -u ccr-webui.service -u ccr-media.service
```
