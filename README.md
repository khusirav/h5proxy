# HoMM 5 по локальной сети для 2 игроков через Tailscale / Headscale

Небольшой UDP-прокси на Python для эмуляции локальной сети *Heroes of Might and Magic V* через [Tailscale](https://tailscale.com/) или свой [Headscale](https://github.com/juanfont/headscale).

Подробная настройка только прокси на двух ПК: [README_SETUP.md](README_SETUP.md).

---

## Зачем это нужно

В «Героях 5» поиск игры в ЛС идёт через UDP **broadcast** на порту **8889**. Tailscale работает на уровне L3 и не передаёт broadcast. Скрипт перехватывает трафик игры, отправляет его как unicast второму игроку по Tailscale (данные идут на порт **8890**, то есть `8889 + 1`).

Утилиты по типу hamachi и radmin вносят задержки и недоступны для некоторых провайдеров в РФ и пользователей мобильного интеренета.

---

## Часть 1. Развёртывание Headscale на VPS

Нужен Linux VPS с Docker.

### 1. Каталоги и конфиг

```bash
mkdir -p ~/headscale/config ~/headscale/lib
cd ~/headscale

wget -O config/config.yaml \
  https://raw.githubusercontent.com/juanfont/headscale/main/config-example.yaml
```

Если фиксируете конкретную версию образа Headscale, возьмите `config-example.yaml` с тем же тегом, что и релиз ([документация Headscale](https://github.com/juanfont/headscale/blob/main/docs/ref/configuration.md)).

### 2. Минимальные правки `config/config.yaml`

Подставьте `<YOUR_SERVER_IP>` — публичный IP VPS (в проде лучше HTTPS и домен).

```yaml
server_url: http://<YOUR_SERVER_IP>:8080
listen_addr: 0.0.0.0:8080

database:
  type: sqlite
  sqlite:
    path: /var/lib/headscale/db.sqlite

randomize_client_port: false
```

Если включён **UFW**: `sudo ufw allow 8080/tcp`

### 3. Запуск контейнера

```bash
docker run -d \
  --name headscale \
  --restart unless-stopped \
  -v ~/headscale/config:/etc/headscale \
  -v ~/headscale/lib:/var/lib/headscale \
  -p 8080:8080 \
  headscale/headscale:latest \
  serve
```

### 4. Пользователь и ключ

```bash
docker exec -it headscale headscale users create homm5
docker exec -it headscale headscale users list
```

Многоразовый ключ (пример: пользователь с id `1`, срок 180 дней):

```bash
docker exec -it headscale headscale preauthkeys create -u 1 -e 180d --reusable
```

Сохраните ключ — он понадобится на ПК игроков.

---

## Часть 2. Подключение игроков

1. Установите клиент **Tailscale** на каждый компьютер.
2. Подключитесь к своему Headscale (терминал от администратора):

**Windows:**

```powershell
tailscale up --login-server http://<YOUR_SERVER_IP>:8080 --authkey <YOUR_AUTH_KEY>
```

**Linux:**

```bash
sudo tailscale up --login-server http://<YOUR_SERVER_IP>:8080 --authkey <YOUR_AUTH_KEY>
```

3. Запишите Tailscale IPv4 на каждой машине:

```bash
tailscale ip -4
```

---

## Часть 3. Прокси-скрипт

### Требования (Windows)

1. Python 3.8+
2. [Npcap](https://nmap.org/npcap/) с галочкой **«Install Npcap in WinPcap API-compatible Mode»**
3. `pip install scapy`

### Настройка `main.py`

На **каждом** ПК в `REMOTE_TAILSCALE_IP` укажите Tailscale IPv4 **другого** игрока:

```python
REMOTE_TAILSCALE_IP = "<PEER_TAILSCALE_IP>"  # например "100.64.0.3"
```

Пошаговый пример для двух ПК — в [README_SETUP.md](README_SETUP.md).

### Запуск

На **обоих** компьютерах **от имени администратора**:

```powershell
python main.py
```

В игре: **Сетевая игра → Локальная сеть**. На одном ПК создайте игру, на втором подключитесь.

---

## Состав репозитория

| Файл | Назначение |
|------|------------|
| `main.py` | Перехват и пересылка UDP (нужны права администратора, Npcap, scapy) |
| `README_SETUP.md` | Подробная настройка прокси на двух ПК |
| `README.md` | Полная инструкция: Headscale + клиенты + прокси |

---

## Плейсхолдеры

| Плейсхолдер | Значение |
|-------------|----------|
| `<YOUR_SERVER_IP>` | Публичный IP VPS для Headscale |
| `<YOUR_AUTH_KEY>` | Строка из `preauthkeys create` |
| `<PEER_TAILSCALE_IP>` | `tailscale ip -4` на ПК соперника |
| `<LOCAL_BROADCAST>` | Опционально; broadcast подсети (например `192.168.0.255`) — в `main.py` зарезервировано, в текущей логике не используется |
