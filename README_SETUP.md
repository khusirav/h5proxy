# Настройка UDP-прокси (два ПК Windows)

Краткая инструкция только по `main.py`. Headscale на VPS и подключение клиентов Tailscale — в [README.md](README.md).

---

## Архитектура

| Роль | Что нужно |
|------|-----------|
| VPS | Linux + Headscale; скрипт **не** нужен |
| ПК A | HoMM5 + `main.py` от администратора |
| ПК B | HoMM5 + `main.py` от администратора |

Поток трафика:

1. Broadcast от игры на ПК A → скрипт → unicast по Tailscale → скрипт на ПК B → локальная игра.
2. То же в обратную сторону (ПК B → ПК A).

---

## Шаг 1. IP в Tailscale

На каждом ПК:

```powershell
tailscale ip -4
```

Пример (подставьте свои адреса):

| ПК | Пример Tailscale IPv4 |
|----|------------------------|
| ПК A | `100.64.0.2` |
| ПК B | `100.64.0.3` |

---

## Шаг 2. Правки в `main.py`

**На ПК A** (соперник — ПК B):

```python
REMOTE_TAILSCALE_IP = "100.64.0.3"  # Tailscale IPv4 ПК B
```

**На ПК B** (соперник — ПК A):

```python
REMOTE_TAILSCALE_IP = "100.64.0.2"  # Tailscale IPv4 ПК A
```

`LOCAL_BROADCAST_IP` в текущей логике пересылки не используется — можно оставить плейсхолдер или указать broadcast своей подсети (например `192.168.0.255` из `ipconfig`) для заметок.

---

## Шаг 3. Зависимости

На **обоих** ПК:

1. Установите [Npcap](https://nmap.org/npcap/) (режим совместимости с WinPcap).
2. `pip install scapy`

---

## Шаг 4. Запуск

PowerShell **от администратора** на обоих ПК:

```powershell
python main.py
```

В консоли должно появиться: `Packet interceptor is running. Press Ctrl+C to stop.`

---

## Как это работает

1. Исходящий **broadcast** игры на порту **8889** перехватывается и уходит как **unicast** на `REMOTE_TAILSCALE_IP:8890`.
2. Пакеты от соперника на **8890** доставляются локальной игре на LAN IP машины, порт **8889**.
3. **Ответы** игры с порта **8889** (не broadcast) пересылаются сопернику по Tailscale.

---

## Что смотреть в логах

| Фрагмент лога | Смысл |
|---------------|--------|
| `[REQUEST] Forwarding packet` | Исходящий broadcast ушёл в Tailscale |
| `Packet transmitted: ... to remote Tailscale IP` | Отправка на соперника |
| `[RESPONSE] Received packet from Tailscale` | Пакет пришёл от соперника |
| `Packet transmitted to game via local_ip` | Доставка в локальный HoMM5 |

---

## Устранение неполадок

### Пакеты не перехватываются

- Запускайте `python main.py` **от администратора**.
- Проверьте Npcap и `pip install scapy`.
- Игра должна использовать UDP порт **8889** (по умолчанию для LAN в HoMM5).

### Не доходят до второго ПК

- На каждом ПК в `REMOTE_TAILSCALE_IP` должен быть IP **другого** игрока.
- Проверка: `tailscale ping <PEER_TAILSCALE_IP>`.

### Петли / спам в логах

Скрипт по возможности отфильтровывает собственные сокеты. При бесконечном повторе остановите оба скрипта, проверьте IP и запустите снова.