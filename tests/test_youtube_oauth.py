import json
from unittest.mock import Mock

import pytest
from google.auth.exceptions import RefreshError

from app.youtube import oauth


def test_authorize_stores_config_and_credentials_separately(tmp_path, monkeypatch):
    path = tmp_path / 'client.json'
    path.write_text(json.dumps({'installed': {'client_id':'id', 'client_secret':'secret',
        'auth_uri':'https://accounts.google.com/o/oauth2/auth', 'token_uri':'https://oauth2.googleapis.com/token'}}))
    vault, flow = Mock(), Mock()
    flow.run_local_server.return_value = Mock(refresh_token='refresh', to_json=lambda: '{"stored":true}')
    monkeypatch.setattr(oauth, '_vault', lambda: vault)
    monkeypatch.setattr(oauth.InstalledAppFlow, 'from_client_config', lambda *a, **k: flow)
    oauth.authorize(str(path))
    assert [call.args[1] for call in vault.set_password.call_args_list] == ['desktop_client', 'credentials']
    assert flow.run_local_server.call_args.kwargs['host'] == '127.0.0.1'


def test_reauthorize_reuses_vault_client_without_json_file(monkeypatch):
    vault, flow = Mock(), Mock()
    config = {'installed': {'client_id':'id', 'client_secret':'secret',
        'auth_uri':'https://accounts.google.com/o/oauth2/auth', 'token_uri':'https://oauth2.googleapis.com/token'}}
    vault.get_password.return_value = json.dumps(config)
    flow.run_local_server.return_value = Mock(refresh_token='refresh', to_json=lambda: '{}')
    monkeypatch.setattr(oauth, '_vault', lambda: vault)
    monkeypatch.setattr(oauth.InstalledAppFlow, 'from_client_config', lambda *a, **k: flow)
    oauth.authorize()
    flow.run_local_server.assert_called_once()


def test_missing_auth_is_actionable(monkeypatch):
    vault = Mock(); vault.get_password.return_value = None
    monkeypatch.setattr(oauth, '_vault', lambda: vault)
    with pytest.raises(oauth.YouTubeAuthError, match='jarvis youtube auth'):
        oauth.credentials()


def test_refresh_updates_vault(monkeypatch):
    vault, creds = Mock(), Mock(valid=False, refresh_token='refresh')
    vault.get_password.return_value = '{}'; creds.to_json.return_value = '{"renewed":true}'
    monkeypatch.setattr(oauth, '_vault', lambda: vault)
    monkeypatch.setattr(oauth.Credentials, 'from_authorized_user_info', lambda *a, **k: creds)
    assert oauth.credentials() is creds
    creds.refresh.assert_called_once()
    vault.set_password.assert_called_once_with(oauth.SERVICE, 'credentials', '{"renewed":true}')


def test_revoked_refresh_is_actionable(monkeypatch):
    vault, creds = Mock(), Mock(valid=False, refresh_token='refresh')
    vault.get_password.return_value = '{}'; creds.refresh.side_effect = RefreshError('sensitive details')
    monkeypatch.setattr(oauth, '_vault', lambda: vault)
    monkeypatch.setattr(oauth.Credentials, 'from_authorized_user_info', lambda *a, **k: creds)
    with pytest.raises(oauth.YouTubeAuthError, match='YouTube write access expired, run jarvis youtube auth'):
        oauth.credentials()
