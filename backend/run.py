"""TTIF サーバーの起動スクリプト。

  python run.py          … このPCからだけ使う（127.0.0.1）
  python run.py --lan    … 同じWi-Fiのスマホからも使う（0.0.0.0）
  python run.py --dev    … コードを変更すると自動で再起動する（開発用）
"""

import argparse
import socket

import uvicorn


def _lan_ip() -> str:
    # 実際には通信しない UDP 接続で、このPCのLAN側IPアドレスを調べる
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "（IPアドレスを取得できませんでした）"


def main() -> None:
    parser = argparse.ArgumentParser(description="TTIF server")
    parser.add_argument("--lan", action="store_true", help="同じネットワークの端末にも公開する")
    parser.add_argument("--dev", action="store_true", help="自動再起動を有効にする")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    print(f"TTIF: http://127.0.0.1:{args.port}")
    if args.lan:
        print(f"スマホから: http://{_lan_ip()}:{args.port}  （同じWi-Fiに接続してください）")
        print("注意: 同じネットワークの他の人もアクセスできます。学校など共用のWi-Fiでは使わないでください。")

    uvicorn.run("app.main:app", host=host, port=args.port, reload=args.dev)


if __name__ == "__main__":
    main()
