"""Service entrypoints. Use scripts/run_app.sh for both processes."""
import argparse
import logging
import signal
from pathlib import Path
from werkzeug.serving import make_server
from .domain import ROOT


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('service',choices=('ground','companion','doctor','acceptance'))
    parser.add_argument('--port',type=int)
    parser.add_argument('--directory',type=Path,default=ROOT/'runtime')
    parser.add_argument('--suite',default='core')
    args=parser.parse_args()
    if args.service == 'doctor':
        from .doctor import main as doctor
        return doctor()
    if args.service == 'acceptance':
        from .acceptance import main as acceptance
        return acceptance(args.suite)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s %(message)s')
    logging.getLogger('werkzeug').setLevel(logging.WARNING)
    args.directory.mkdir(parents=True,exist_ok=True)
    token_path=args.directory/'companion-token'
    if not token_path.is_file():
        raise SystemExit('Start with scripts/run_app.sh to create the private companion token')
    token=token_path.read_text().strip()
    if args.service == 'companion':
        from .companion import Companion
        from .api import create_companion_app
        owner=Companion(args.directory/'companion')
        app=create_companion_app(owner,token)
        owner.start()
        port=args.port or 8767
        cleanup=owner.close
    else:
        from .api import create_ground_app
        app=create_ground_app(args.directory/'ground','http://127.0.0.1:8767',token)
        port=args.port or 8766
        def cleanup():
            app.extensions['virtual_rc'].close()
            app.extensions['gazebo_frames'].close()
            app.extensions['camera_manager'].close()
    def shutdown(signum,frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,shutdown)
    server=make_server('127.0.0.1',port,app,threaded=True)
    server.daemon_threads=True
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        cleanup()


if __name__ == '__main__':
    main()
