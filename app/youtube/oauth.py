"""OAuth credentials for YouTube writes, stored in the OS credential vault."""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import keyring
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPE = 'https://www.googleapis.com/auth/youtube.force-ssl'
SERVICE = 'JARVIS YouTube OAuth'
ROOT = Path(__file__).resolve().parents[2]


class YouTubeAuthError(Exception):
    pass


def _vault():
    backend = keyring.get_keyring()
    if sys.platform == 'win32':
        from keyring.backends.Windows import WinVaultKeyring
        if not isinstance(backend, WinVaultKeyring):
            raise YouTubeAuthError('Windows Credential Manager is unavailable; configure a secure OS keyring.')
    elif sys.platform == 'darwin':
        from keyring.backends.macOS import Keyring as MacKeyring
        if not isinstance(backend, MacKeyring):
            raise YouTubeAuthError('A secure OS keyring is unavailable.')
    else:
        from keyring.backends.SecretService import Keyring as SecretServiceKeyring
        if not isinstance(backend, SecretServiceKeyring):
            raise YouTubeAuthError('A secure OS keyring is unavailable.')
    return backend


def has_client_config():
    try:
        return bool(_vault().get_password(SERVICE, 'desktop_client'))
    except YouTubeAuthError:
        raise
    except Exception:
        raise YouTubeAuthError('The OS credential vault is unavailable.') from None


def authorize(client_secret_path: str | None = None):
    try:
        vault = _vault()
        if client_secret_path:
            path = Path(client_secret_path).expanduser().resolve(strict=True)
            if path.is_relative_to(ROOT):
                raise YouTubeAuthError('Keep the downloaded client secret outside the project directory.')
            config = json.loads(path.read_text(encoding='utf-8'))
        else:
            raw = vault.get_password(SERVICE, 'desktop_client')
            if not raw:
                raise YouTubeAuthError('Provide the Desktop client JSON with jarvis youtube auth --client-secret PATH.')
            config = json.loads(raw)
        client = config['installed']
        if not all(isinstance(client.get(key), str) and client[key] for key in ('client_id', 'client_secret', 'auth_uri', 'token_uri')):
            raise ValueError('invalid desktop client')
        if client['auth_uri'] != 'https://accounts.google.com/o/oauth2/auth' or client['token_uri'] != 'https://oauth2.googleapis.com/token':
            raise ValueError('unexpected OAuth endpoint')
        for name in ('oauthlib', 'requests_oauthlib', 'google_auth_oauthlib', 'urllib3'):
            logging.getLogger(name).setLevel(logging.WARNING)
        flow = InstalledAppFlow.from_client_config(config, scopes=[SCOPE])
        creds = flow.run_local_server(host='127.0.0.1', port=0, access_type='offline', prompt='consent')
        if not creds.refresh_token:
            raise YouTubeAuthError('Google did not return a refresh token; run jarvis youtube auth again.')
        vault.set_password(SERVICE, 'desktop_client', json.dumps(config))
        vault.set_password(SERVICE, 'credentials', creds.to_json())
    except YouTubeAuthError:
        raise
    except Exception:
        raise YouTubeAuthError('YouTube authorization failed. Check the Desktop client and try again.') from None


def credentials():
    try:
        for name in ('oauthlib', 'requests_oauthlib', 'google_auth_oauthlib', 'google.auth', 'urllib3'):
            logging.getLogger(name).setLevel(logging.WARNING)
        vault = _vault()
        raw = vault.get_password(SERVICE, 'credentials')
        if not raw:
            raise YouTubeAuthError('YouTube write access is not configured; run jarvis youtube auth.')
        creds = Credentials.from_authorized_user_info(json.loads(raw), scopes=[SCOPE])
        if not creds.valid:
            if not creds.refresh_token:
                raise YouTubeAuthError('YouTube write access expired, run jarvis youtube auth.')
            try:
                creds.refresh(Request())
            except RefreshError:
                raise YouTubeAuthError('YouTube write access expired, run jarvis youtube auth.') from None
            vault.set_password(SERVICE, 'credentials', creds.to_json())
        return creds
    except YouTubeAuthError:
        raise
    except Exception:
        raise YouTubeAuthError('YouTube authorization is unavailable; run jarvis youtube auth.') from None
