"""Run the standalone game without the training workspace."""
import argparse
from pathlib import Path
import webbrowser
from .server import make_server

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['serve'], nargs='?', default='serve')
    parser.add_argument('--package', type=Path, default=Path(__file__).resolve().parents[1]/'bundled_replay')
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--no-browser', action='store_true')
    args=parser.parse_args()
    try:
        if not 0<=args.port<=65535:
            raise ValueError('Invalid port (0-65535).')
        server=make_server(args.package,args.port)
        url=f'http://127.0.0.1:{server.server_port}'
        print(f'REHAB QUEST: {url} (Ctrl+C to close)',flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    except (OSError,ValueError,KeyError,TypeError) as error:
        parser.exit(2,f'Game startup failed: {error}\n')

if __name__=='__main__':
    main()
