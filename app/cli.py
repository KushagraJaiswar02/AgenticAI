"""Command-line entry point, including explicit YouTube authorization."""
import argparse


def main():
    parser = argparse.ArgumentParser(prog='jarvis')
    sub = parser.add_subparsers(dest='command')
    youtube = sub.add_parser('youtube')
    actions = youtube.add_subparsers(dest='youtube_command', required=True)
    auth = actions.add_parser('auth')
    auth.add_argument('--client-secret', help='Path to the Desktop client JSON outside the project')
    args = parser.parse_args()
    if args.command == 'youtube' and args.youtube_command == 'auth':
        from app.config import ConfigurationError, load_settings
        from app.youtube.oauth import authorize, has_client_config, YouTubeAuthError
        try:
            if load_settings().network_disabled:
                print('YouTube authorization is unavailable while network access is disabled.')
                return 1
            path = args.client_secret
            if not path and not has_client_config():
                path = input('Desktop OAuth client JSON path (outside the project): ').strip()
            authorize(path)
        except ConfigurationError:
            print('JARVIS configuration is invalid.')
            return 1
        except (YouTubeAuthError, OSError) as exc:
            print(str(exc) if isinstance(exc, YouTubeAuthError) else 'Client secret file could not be read.')
            return 1
        print('YouTube write access authorized and stored in the OS credential vault.')
        return 0
    from app.main import main as run
    return run()


if __name__ == '__main__':
    raise SystemExit(main())
