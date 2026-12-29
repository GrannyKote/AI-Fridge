"""Проверка миграции, ролей, однократности и изоляции на временном PostgreSQL."""
import os
import secrets
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pgserver


def check():
    from alembic import command
    from alembic.config import Config
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.config import settings
    from app.database import engine
    from app.routers import auth, family

    schema = settings.db_schema
    if settings.database_url != os.environ["TEMP_CLUSTER_URL"] or schema not in ("diplom_all", "diplom_demo"):
        raise RuntimeError("Разрешён только временный PostgreSQL")
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "0041")
    command.downgrade(cfg, "0040")
    # Повторно применяем 0041 и доводим схему до версии текущих моделей.
    command.upgrade(cfg, "head")

    def sql(query):
        with engine.begin() as conn:
            conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            return conn.execute(text(query))

    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(family.router)
    client = TestClient(app)

    def register(name):
        result = client.post("/api/auth/register", json={"login": name, "password": "fixture"})
        assert result.status_code == 201, result.text
        data = result.json()
        return data["id"], data["groups"][0]["id"], {"Authorization": "Bearer " + data["token"]}

    owner, gid, primary = register("owner")
    member, personal_id, secondary = register("member")
    other, other_id, foreign = register("other")
    path = f"/api/groups/{gid}/family"
    personal = f"/api/groups/{personal_id}/family"
    invitations = path + "/invitations"
    preview, join = "/api/families/preview", "/api/families/join"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=secondary).status_code == 403
    assert client.post(invitations, headers=foreign).status_code == 403

    def create():
        result = client.post(invitations, headers=primary)
        assert result.status_code == 201 and result.headers["cache-control"] == "no-store", result.text
        assert result.json()["code"] not in client.get(path, headers=primary).text
        assert result.json()["code"] != sql("SELECT digest FROM family_invitation ORDER BY id DESC").scalar()
        return result.json()

    def accept(row, account=secondary, group=gid, **extra):
        return client.post(join, headers=account, json={"code": row["code"], "group_id": group, **extra})

    bad = create()
    assert client.delete(f"{personal}/invitations/{bad['id']}", headers=secondary).status_code == 404
    assert client.delete(f"{invitations}/{bad['id']}", headers=primary).status_code == 204
    assert accept(bad).status_code == 404
    expired = create()
    sql(f"UPDATE family_invitation SET expires_at=now() WHERE id={expired['id']}")
    assert accept(expired).status_code == 404
    code = create()
    assert accept(code, group=other_id).status_code == 404
    assert accept(code, role="owner").status_code == 422
    assert accept(code, account=primary).status_code == 409
    result = client.post(preview, headers=secondary, json={"code": code["code"]}).json()
    assert result["invited_by"] == "owner" and result["group_id"] == gid and "members" not in result
    assert client.get(path, headers=secondary).status_code == 403
    barrier = Barrier(2)

    def race(row):
        barrier.wait(timeout=10)
        return accept(row).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(race, [code, code])) == [200, 404]
    assert accept(code, account=foreign).status_code == 404
    codes = [create(), create()]
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(race, codes)) == [409, 409]
    assert sql(f"SELECT count(*) FROM user_group_user WHERE id_user_group={gid}").scalar() == 2
    assert client.post(invitations, headers=secondary).status_code == 403
    assert client.delete(f"{invitations}/{codes[0]['id']}", headers=secondary).status_code == 403
    assert {g["id"] for g in client.get("/api/families", headers=secondary).json()} == {gid, personal_id}
    detail = client.get(path, headers=secondary).json()
    assert detail["invitations"] == [] and detail["purchase"] is None
    assert {m["user_id"]: m["role"] for m in detail["members"]} == {owner: "owner", member: "member"}
    print(schema, "migration / preview / revocation / expiration / concurrent join / roles OK")

    payload = dict(preferences=[" Рис ", "рис"], exclusions=["лук"], allergens=["Молоко"])
    url = path + "/preferences"
    assert client.put(url, headers=foreign, json=payload).status_code == 403
    for patch in [dict(user_id=owner), dict(role="owner"), dict(allergens=["?"]),
                  dict(preferences=[" "]), dict(exclusions=["x"]*41)]:
        assert client.put(url, headers=secondary, json={**payload, **patch}).status_code == 422
    assert client.put(url, headers=secondary, json=payload).status_code == 200
    people = client.get(path, headers=primary).json()["members"]
    assert people[0]["preferences"] == [] and people[1]["preferences"] == ["Рис"]
    assert people[1]["exclusions"] == ["лук"] and people[1]["allergens"] == ["молоко"]
    own = client.get(personal, headers=secondary).json()["members"][0]
    assert own["role"] == "owner" and own["exclusions"] == own["allergens"] == []

    def purchase(group):
        return sql(f"""INSERT INTO user_group_purchase (id_user_group, create_date_time)
                       VALUES ({group}, now()) RETURNING id""").scalar()

    current, unrelated = purchase(gid), purchase(other_id)

    def assign(person, active=current, account=primary):
        return client.put(path+"/assignee", headers=account, json={
            "purchase_id": active, "assignee_id": person,
        })

    assert assign(other).status_code == 422
    assert assign(member, active=unrelated).status_code == 409
    assert assign(member, account=secondary).status_code == 403
    assert assign(member).status_code == 200
    assert client.get(path, headers=secondary).json()["purchase"]["assignee_id"] == member
    assert assign(None).status_code == 200
    assert client.get(path, headers=primary).json()["purchase"]["assignee_id"] is None
    try:
        sql(f"INSERT INTO purchase_assignee VALUES ({gid}, {unrelated}, {owner})")
    except IntegrityError:
        pass
    else:
        raise AssertionError("Разрешена закупка чужой группы")
    sql(f"UPDATE user_group_purchase SET status='partial' WHERE id={current}")
    assert assign(owner).status_code == 200
    sql(f"UPDATE user_group_purchase SET status='completed', actual_date=now() WHERE id={current}")
    assert assign(member).status_code == 409
    assert client.get(path, headers=primary).json()["purchase"] is None
    sql(f"INSERT INTO user_group_user (id_user,id_user_group) VALUES ({member},{other_id})")
    legacy = f"/api/groups/{other_id}/family"
    for account in (foreign, secondary):
        assert client.post(legacy+"/invitations", headers=account).status_code == 403
    print(schema, "preferences / isolation / assignment / legacy groups OK", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Нужны включённые assert")
    if sys.argv[1:] == ["--temporary-child"]:
        check()
    else:
        with tempfile.TemporaryDirectory() as directory:
            cluster = pgserver.get_server(directory)
            try:
                url = cluster.get_uri().replace("postgresql://", "postgresql+psycopg://")
                for name in ("diplom_all", "diplom_demo"):
                    env = dict(os.environ, DATABASE_URL=url, TEMP_CLUSTER_URL=url, POSTGRES_HOST="",
                               JWT_SECRET=secrets.token_urlsafe(48), DB_SCHEMA=name)
                    subprocess.run([sys.executable, "-B", __file__, "--temporary-child"], env=env, check=True)
            finally:
                cluster.cleanup()
