def test_subject_and_unit_crud(client):
    res = client.post("/api/subjects", json={"name": "  数学 ", "color": "lavender"})
    assert res.status_code == 201
    subject = res.json()
    assert subject["name"] == "数学"  # 前後の空白は取り除かれる
    assert subject["units"] == []

    # 同じ名前は登録できない
    assert client.post("/api/subjects", json={"name": "数学"}).status_code == 409

    unit = client.post(f"/api/subjects/{subject['id']}/units", json={"name": "二次関数"}).json()
    assert unit["mastery"] is None

    res = client.patch(f"/api/units/{unit['id']}", json={"self_rating": "weak"})
    assert res.json()["self_rating"] == "weak"

    listed = client.get("/api/subjects").json()
    assert listed[0]["units"][0]["name"] == "二次関数"

    # 教科を消すと単元も消える
    assert client.delete(f"/api/subjects/{subject['id']}").status_code == 204
    assert client.get("/api/subjects").json() == []
    assert client.patch(f"/api/units/{unit['id']}", json={"name": "x"}).status_code == 404


def test_validation_errors(client):
    assert client.post("/api/subjects", json={"name": "   "}).status_code == 422
    assert client.post("/api/subjects", json={"name": "英語", "color": "black"}).status_code == 422
    assert client.post("/api/subjects/999/units", json={"name": "a"}).status_code == 404


def test_settings_roundtrip(client):
    assert client.get("/api/settings").json() == {"model": "gemma3:4b", "eval_model": "qwen3.5:4b"}
    res = client.put("/api/settings", json={"eval_model": "qwen3:4b"}).json()
    assert res == {"model": "gemma3:4b", "eval_model": "qwen3:4b"}  # 送った項目だけ変わる
