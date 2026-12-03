import socket
import threading
import logging
import struct
import sys
import time
import signal

# Configure logging first
# Временно включаем DEBUG для отладки перехвата пакетов
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# Попытка импортировать scapy для перехвата пакетов
try:
    from scapy.all import sniff, IP, UDP, Raw
    SCAPY_AVAILABLE = True
    logger.info("Scapy is available - will use it for packet interception")
except ImportError:
    SCAPY_AVAILABLE = False
    logger.warning(
        "Scapy is not installed. Install it with: pip install scapy "
        "(Npcap required on Windows)."
    )

BROADCAST_IP = "255.255.255.255"
# Optional reference for your LAN; not used by the current forwarding logic.
LOCAL_BROADCAST_IP = "<LOCAL_BROADCAST>"
GAME_PORT = 8889
# Tailscale IPv4 of the other player (`tailscale ip -4` on their machine).
REMOTE_TAILSCALE_IP = "<PEER_TAILSCALE_IP>"

def create_send_socket():
    """Создает сокет для отправки пакетов (не привязан к порту)"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    # Привязываем к случайному порту, чтобы наши отправки можно было отличить от пакетов приложения
    # Приложение отправляет с порта GAME_PORT, наши отправки будут с другого порта
    s.bind(('', 0))  # Система выберет свободный порт
    return s

def forward_to_remote(data, send_socket):
    """Отправляет данные от локальной игры удаленному ПК через Tailscale (Unicast)
    Преобразует broadcast пакет в unicast и отправляет на порт 8890 (GAME_PORT + 1)"""
    try:
        # Отправляем как Unicast на удаленный IP через Tailscale на порт 8890
        # Используем GAME_PORT + 1, чтобы не конфликтовать с локальным портом приложения
        tailscale_port = GAME_PORT + 1
        send_socket.sendto(data, (REMOTE_TAILSCALE_IP, tailscale_port))
        logger.info(f"✓✓✓ Packet transmitted: {len(data)} bytes to remote Tailscale IP {REMOTE_TAILSCALE_IP}:{tailscale_port}\n")
    except Exception as e:
        logger.error(f"Error forwarding to remote: {e}")


def forward_to_game_loopback(data, send_socket):
    """Отправляет данные в игру (на local_ip)"""
    global local_ip

    if local_ip is None:
        local_ip = get_local_ip()

    send_socket.sendto(data, (local_ip, GAME_PORT))
    logger.info(f"✓✓✓ Packet transmitted to game via local_ip: {len(data)} bytes to {local_ip}:{GAME_PORT}\n")

def parse_udp_packet(data):
    """Парсит UDP пакет из raw socket и возвращает (src_ip, src_port, dst_port, dst_ip, payload)"""
    # IP заголовок: первые 20 байт (минимальный размер)
    ip_header = data[:20]
    ip_ihl = (ip_header[0] & 0x0F) * 4  # Internet Header Length
    
    # Извлекаем IP адреса
    src_ip = socket.inet_ntoa(ip_header[12:16])
    dst_ip = socket.inet_ntoa(ip_header[16:20])
    
    # UDP заголовок начинается после IP заголовка
    udp_header = data[ip_ihl:ip_ihl+8]
    src_port, dst_port, length = struct.unpack('!HHH', udp_header[:6])
    
    # Полезная нагрузка после UDP заголовка
    payload = data[ip_ihl+8:]
    
    return src_ip, src_port, dst_port, dst_ip, payload

def get_local_ip():
    """Получает локальный IP адрес для привязки raw socket"""
    try:
        # Подключаемся к внешнему адресу, чтобы определить локальный IP
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        return local_ip
    except Exception:
        # Fallback на localhost
        return "127.0.0.1"

# Глобальная переменная для send socket в scapy режиме
send_socket_scapy = None
# Глобальная переменная для local IP
local_ip = None

def packet_handler_response(packet):
    """Обработчик пакетов для loopback интерфейса"""
    global send_socket_scapy
    
    try:
        # Проверяем наличие IP и UDP слоев
        if not packet.haslayer(IP) or not packet.haslayer(UDP):
            return
        
        udp_layer = packet[UDP]
        ip_layer = packet[IP]
        
        src_ip = ip_layer.src
        dst_ip = ip_layer.dst
        src_port = udp_layer.sport
        dst_port = udp_layer.dport
        
        # Получаем payload
        if packet.haslayer(Raw):
            payload = packet[Raw].load
        else:
            payload = b''
            
        # Обрабатываем только ответы игры - фильтруемся от локального broadcast, попадающего на loopback и отправляем в Tailscale
        if (src_port == GAME_PORT or src_port == GAME_PORT - 1) and dst_ip != BROADCAST_IP and len(payload) > 0:
            
            logger.info(f"[RESPONSE] Forwarding packet: {len(payload)} bytes from {src_ip}:{src_port} to {dst_ip}:{dst_port} to Tailscale")
            if send_socket_scapy is None:
                send_socket_scapy = create_send_socket()
            forward_to_remote(payload, send_socket_scapy)
    except Exception as e:
        # Игнорируем ошибки парсинга пакетов (не-IP трафик и т.д.)
        pass

def packet_handler_request(packet):
    """Обработчик пакетов для интерфейсов кроме loopback"""
    global send_socket_scapy
    
    try:
        # Проверяем наличие IP и UDP слоев
        if not packet.haslayer(IP) or not packet.haslayer(UDP):
            return
        
        udp_layer = packet[UDP]
        ip_layer = packet[IP]
        
        src_ip = ip_layer.src
        dst_ip = ip_layer.dst
        src_port = udp_layer.sport
        dst_port = udp_layer.dport
        
        # Получаем payload
        if packet.haslayer(Raw):
            payload = packet[Raw].load
        else:
            payload = b''
            
        # Обрабатываем только пакеты на портах игры и Tailscale
        if (src_port == GAME_PORT or dst_port == GAME_PORT or 
            src_port == GAME_PORT - 1 or dst_port == GAME_PORT - 1 or
            src_port == GAME_PORT + 1 or dst_port == GAME_PORT + 1) and len(payload) > 0:
            
            # broadcast пакеты от игры на поиск серверов отправляем в Tailscale
            if dst_ip == BROADCAST_IP and dst_port == GAME_PORT:
                logger.info(f"[REQUEST] Forwarding packet: {len(payload)} bytes from {src_ip}:{src_port} to {dst_ip}:{dst_port} to Tailscale")
                if send_socket_scapy is None:
                    send_socket_scapy = create_send_socket()
                forward_to_remote(payload, send_socket_scapy)

            # Пакеты от Tailscale на порт GAME_PORT + 1 - отправляем в игру через loopback
            if src_ip == REMOTE_TAILSCALE_IP and dst_port == GAME_PORT + 1:
                logger.info(f"[RESPONSE] Received packet from Tailscale: {len(payload)} bytes from {src_ip}:{src_port} to {dst_ip}:{dst_port}")
                if send_socket_scapy is None:
                    send_socket_scapy = create_send_socket()
                forward_to_game_loopback(payload, send_socket_scapy)
    except Exception as e:
        # Игнорируем ошибки парсинга пакетов (не-IP трафик и т.д.)
        pass


def listener_scapy():
    """Слушает UDP пакеты используя scapy (требует прав администратора и Npcap)
    
    Логика работы:
    1. Перехватывает исходящие broadcast пакеты от приложения на порту GAME_PORT
    2. Преобразует их в unicast и отправляет через Tailscale на порт GAME_PORT + 1
    3. Слушает на порту GAME_PORT + 1 для получения пакетов от удаленной машины через Tailscale
    4. Полученные пакеты отправляет в локальную сеть как broadcast на порт GAME_PORT
    """
    
    # Получаем local IP для определения loopback пакетов
    global send_socket_scapy, local_ip
    local_ip = get_local_ip()
    logger.info(f"Local IP detected: {local_ip}")
    
    # Создаем отдельный сокет для отправки
    send_socket_scapy = create_send_socket()
    
    # Получаем список всех интерфейсов для отладки
    from scapy.all import get_if_list
    interfaces = get_if_list()

    loopback_if = None
    other_ifaces = []
    for iface in interfaces:
        if 'loopback' in iface.lower() or 'lo' in iface.lower() or 'npcap' in iface.lower():
            loopback_if = iface
            break
        else:
            other_ifaces.append(iface)
     
    # Запускаем перехват response игры (все ответы на loopback)
    def sniff_loopback():
        try:
            # Фильтруем только IP и UDP пакеты, чтобы избежать ошибок с не-IP трафиком
            sniff(filter="ip and udp", prn=packet_handler_response, store=False, iface=loopback_if)
        except Exception as e:
            logger.error(f"Error in loopback sniff: {e}")
    threading.Thread(target=sniff_loopback, daemon=True).start()
    
    #TODO: определить только необходимые интерфейсы
    # Запускаем перехват requests игры (все запросы на другие интерфейсы - надо определить только необходимые интерфейсы)
    def sniff_interface(iface):
        try:
            # Фильтруем только IP и UDP пакеты, чтобы избежать ошибок с не-IP трафиком
            sniff(filter="ip and udp", prn=packet_handler_request, store=False, iface=iface)
        except Exception as e:
            logger.error(f"Error sniffing interface {iface}: {e}")
    
    for iface in other_ifaces:
        threading.Thread(target=sniff_interface, args=(iface,), daemon=True).start()


if __name__ == "__main__":
    # Flag to control the main loop
    running = threading.Event()
    running.set()
    
    # Signal handler for graceful shutdown
    def signal_handler(sig, frame):
        logger.info("Shutting down...")
        running.clear()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Start the listener
    listener_scapy()
    
    # Keep the main thread alive
    logger.info("Packet interceptor is running. Press Ctrl+C to stop.\n\n")
    try:
        while running.is_set():
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        running.clear()