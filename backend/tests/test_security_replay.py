import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from oee.security import require_replay_token

DEMO_TOKEN = "test-only-replay-credential-1234"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("OEE_MODE", "demo")
    monkeypatch.setenv("REPLAY_TOKEN", DEMO_TOKEN)
    monkeypatch.delenv("REPLAY_TOKEN_FILE", raising=False)
    app = FastAPI()

    @app.post("/events", dependencies=[Depends(require_replay_token)])
    def accept_event():
        return {"accepted": True}

    return TestClient(app)


def test_accepts_authorized_demo_replay(client):
    response = client.post("/events", headers={"Authorization": f"bearer {DEMO_TOKEN}"})

    assert response.status_code == 200
    assert response.json() == {"accepted": True}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": f"Basic {DEMO_TOKEN}"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer wrong-credential"},
        {"Authorization": f"Bearer\t{DEMO_TOKEN}"},
        {"Authorization": f"Bearer {DEMO_TOKEN} suffix"},
        {"Authorization": f"Bearer {DEMO_TOKEN}, Bearer {DEMO_TOKEN}"},
        [("Authorization", f"Bearer {DEMO_TOKEN}"), ("Authorization", f"Bearer {DEMO_TOKEN}")],
    ],
)
def test_rejects_invalid_authorization(client, headers):
    response = client.post("/events", headers=headers)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert DEMO_TOKEN not in response.text


def test_accepts_secret_file_with_terminal_newline(client, monkeypatch, tmp_path):
    token_path = tmp_path / "replay-token"
    token_path.write_bytes((DEMO_TOKEN + "\r\n").encode("ascii"))
    monkeypatch.delenv("REPLAY_TOKEN")
    monkeypatch.setenv("REPLAY_TOKEN_FILE", str(token_path))

    response = client.post("/events", headers={"Authorization": f"Bearer {DEMO_TOKEN}"})

    assert response.status_code == 200


@pytest.mark.parametrize("mode", [None, "pilot"])
def test_disables_demo_mutations_in_other_modes(client, monkeypatch, mode):
    if mode is None:
        monkeypatch.delenv("OEE_MODE")
    else:
        monkeypatch.setenv("OEE_MODE", mode)

    response = client.post("/events", headers={"Authorization": f"Bearer {DEMO_TOKEN}"})

    assert response.status_code == 404


@pytest.mark.parametrize("keep_env_token", [False, True])
def test_fails_closed_on_unreadable_or_conflicting_config(client, monkeypatch, tmp_path, keep_env_token):
    missing_file = tmp_path / "private-replay-path"
    monkeypatch.setenv("REPLAY_TOKEN_FILE", str(missing_file))
    if not keep_env_token:
        monkeypatch.delenv("REPLAY_TOKEN")

    response = client.post("/events", headers={"Authorization": f"Bearer {DEMO_TOKEN}"})

    assert response.status_code == 503
    assert DEMO_TOKEN not in response.text
    assert missing_file.name not in response.text
