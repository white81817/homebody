import pytest
from apiutil import client_for, make_settings, new_project, upload
from pydantic import ValidationError

from app.plan.schema import Room

STYLE = {"ceiling": "curved", "floor": "wood_light", "wall": "paint_cream"}


def test_room(sample_expected):
    data = sample_expected["rooms"][0]
    assert Room.model_validate(data).finishes is None
    room = Room.model_validate(dict(data, finishes=STYLE))
    assert room.model_dump(by_alias=True, exclude_none=True)["finishes"] == STYLE
    for key in STYLE:
        with pytest.raises(ValidationError):
            Room.model_validate(dict(data, finishes={key: "invalid"}))


def test_roundtrip(tmp_path):
    with client_for(make_settings(tmp_path)) as client:
        pid, h = new_project(client)
        upload(client, pid, h)
        url = f"/api/projects/{pid}"
        plan = client.post(url + "/extract", headers=h).json()["plan"]
        plan["rooms"][0]["finishes"] = STYLE
        assert client.put(url, headers=h, json={"plan": plan, "version": 1}).is_success
        assert client.get(url, headers=h).json()["plan"]["rooms"][0]["finishes"] == STYLE
