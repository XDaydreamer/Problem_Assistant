"""刷题助手 - 入口"""
import socket
from app import app
from models import init_db


def get_lan_ip() -> str:
    """获取本机局域网 IP"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('114.114.114.114', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '无法获取'


if __name__ == '__main__':
    init_db()
    lan_ip = get_lan_ip()
    print(f"Quiz app started!")
    print(f"  Local:   http://127.0.0.1:5000")
    print(f"  Network: http://{lan_ip}:5000")
    print(f"  (手机连接同一 WiFi，打开上面 Network 地址即可)")
    app.run(debug=True, host='0.0.0.0', port=5000)
