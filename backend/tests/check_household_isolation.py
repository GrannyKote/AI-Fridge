"""Запускать из backend. Только временный PostgreSQL, без доступа к рабочим данным."""

import os
import secrets
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pgserver


def check_catalog(client, group, headers, sql):
    path = f"/api/groups/{group}/products"
    rows = client.get("/api/units", headers=headers).json()
    units = {row["name"]: row for row in rows}
    assert len(rows) == len(units) == 5
    assert units["л"]["factor"] == 1000 and units["кг"]["base_unit"] == "г"
    ml, litre = units["мл"]["id"], units["л"]["id"]
    base = dict(name="Тест 3,2%", category="Проверка каталога",
                quantity=930, unit_id=ml, best_before="2030-01-01")

    def add(**patch):
        response = client.post(path, headers=headers, json={**base, **patch})
        assert response.status_code == 201, response.text
        return response.json()

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda name: add(name=name), ["Тест 3,2%", "  ТЕСТ   3,2% "])
    assert a["product_id"] == b["product_id"]
    pid = a["product_id"]
    assert add(category="Другая категория")["product_id"] != pid
    assert add(name="Тест 1%")["product_id"] != pid
    search = client.get("/api/products/search", params={"query": "тест   3,2%"}, headers=headers)
    assert len(search.json()) == 2, search.text
    assert client.get("/api/products/search", params={"query": "%"}, headers=headers).json() == []
    sql(f"UPDATE product SET quantity=930, id_unit_of_measurement={ml} WHERE id={pid}")
    item = add(product_id=pid, quantity=None, unit_id=litre)
    assert item["quantity"] == 0.93
    for patch in [dict(product_id=pid, name="Другое"), dict(unit_id=99999),
                  dict(product_id=pid, unit_id=units["г"]["id"], quantity=None), dict(name="   ")]:
        assert client.post(path, headers=headers, json={**base, **patch}).status_code == 422
    for record, amount in [(item, 0.5), (a, 30), (add(unit_id=units["шт"]["id"], quantity=2), 1)]:
        used = client.post(f"{path}/{record['id']}/consumption", headers=headers, json={"quantity": amount})
        assert used.status_code == 201, used.text
        if record == item:
            assert used.json()["remaining"] == 0.43
    assert client.patch(f"{path}/{item['id']}", headers=headers, json=base).status_code == 422
    stats = client.get(f"/api/groups/{group}/usage", headers=headers).json()
    assert {r["unit"]: r["consumed"] for r in stats["categories"]} == {"мл": 530, "шт": 1}
    assert len(stats["products"]) == 2
    fresh = add(name="Без истории")
    changed = client.patch(f"{path}/{fresh['id']}", headers=headers,
                           json=dict(base, name="Без истории", unit_id=litre, quantity=0.93))
    assert changed.status_code == 200 and changed.json()["remaining"] == 0.93, changed.text
    sql(f"INSERT INTO product (name,id_product_category) SELECT name,id_product_category FROM product WHERE id={pid}")
    assert client.post(path, headers=headers, json=base).status_code == 422
    assert add(product_id=pid)["product_id"] == pid
    print("catalog / concurrent creation / units / usage OK", flush=True)


def check_hierarchy(client, group, headers, foreign, sql, rejects):
    path = f"/api/groups/{group}"
    bases = {b["name"]: b for b in client.get("/api/catalog/bases").json()}
    assert len(bases) == 6 and sum(len(b["variants"]) for b in bases.values()) == 9
    milk = bases["Молоко"]
    variants = {v["fat_percent"]: v["id"] for v in milk["variants"]}
    assert set(variants) == {2.5, 3.2}
    units = {u["name"]: u["id"] for u in client.get("/api/units").json()}

    def add(name, quantity, unit="мл", expiry="2099-01-01", category="Молочные"):
        resp = client.post(path + "/products", headers=headers, json=dict(
            name=name, quantity=quantity, unit_id=units[unit], best_before=expiry, category=category))
        assert resp.status_code == 201, resp.text
        return resp.json()

    a = add("МОЛОКО 2.5%", 300)
    b = add("Молоко 3,2 %", 0.4, "л")
    assert a["product_id"] != b["product_id"]
    assert a["base_product_id"] == b["base_product_id"] == milk["id"]
    assert a["variant_id"] == variants[2.5] and b["variant_id"] == variants[3.2]
    assert add("Молоко овсяное", 500)["base_product_id"] is None
    assert add("Молоко", 100, category="Другая категория")["base_product_id"] is None
    add("Молоко", 700, expiry="2000-01-01")
    summary = path + "/base-stock"
    assert client.get(summary, headers=foreign).status_code == 403
    stock, = client.get(summary, headers=headers).json()
    assert stock["quantity"] == 700 and stock["unit"] == "мл"
    assert {i["variant_id"]: i["quantity"] for i in stock["variants"]} == {
        variants[2.5]: 300, variants[3.2]: 400}
    generic = add("Молоко", 100)
    assert generic["variant_id"] is None and generic["base_product_id"] == milk["id"]
    add("Молоко", 1, "шт")
    assert client.post(path + f"/products/{a['id']}/consumption", headers=headers,
                       json={"quantity": 50}).status_code == 201
    assert {r["unit"]: r["quantity"] for r in client.get(summary, headers=headers).json()} == {
        "мл": 750, "шт": 1}
    response = client.post(path + "/purchases", headers=headers, json=dict(
        name="Молоко 3.2%", category="Молочные", unit_id=units["л"], quantity=1))
    assert response.status_code == 201 and response.json()["variant_id"] == variants[3.2], response.text
    unknown = add("Пример бренда", 250)
    pid = unknown["product_id"]
    admin_path = f"/api/admin/products/{pid}/classification"
    link = dict(base_product_id=milk["id"], variant_id=variants[2.5])
    assert client.put(admin_path, headers=headers, json=link).status_code == 403
    sql("""UPDATE "user" SET is_admin=true WHERE login='second'""")
    bad = dict(link, base_product_id=bases["Кефир"]["id"])
    assert client.put(admin_path, headers=headers, json=bad).status_code == 422
    rejects(f"UPDATE product SET base_product_id={bad['base_product_id']}, variant_id={variants[2.5]} WHERE id={pid}")
    assert client.put(admin_path, headers=headers, json=link).status_code == 204
    result, = client.get("/api/products/search", params={"query": "Пример бренда"}).json()
    assert result["id"] == pid and result["variant_id"] == variants[2.5]
    url = "/api/admin/catalog/bases"
    data = dict(name="Йогурт", category_id=milk["category_id"])
    assert client.post(url, headers=foreign, json=data).status_code == 403
    created = client.post(url, headers=headers, json=data)
    assert created.status_code == 201, created.text
    base_id = created.json()["id"]
    url += f"/{base_id}/variants"
    variant = client.post(url, headers=headers, json=dict(name="Йогурт 3,5%", fat_percent=3.5))
    assert variant.status_code == 201, variant.text
    assert client.post(url, headers=headers, json=dict(name="йогурт 3.5 %")).status_code == 422
    assert client.post(url, headers=headers, json=dict(name="Йогурт", fat_percent=101)).status_code == 422
    yogurt = add("Йогурт 3.5%", 200, "г")
    assert yogurt["base_product_id"] == base_id and yogurt["variant_id"] == variant.json()["id"]
    print("hierarchy / 300 + 400 ml / classification / isolation OK", flush=True)


def check_schema():
    from alembic import command
    from alembic.config import Config
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.config import settings
    from app.database import engine
    from app.routers import admin, auth, pantry, shopping
    import seed_consumption
    import seed_demo

    if settings.database_url != os.environ["TEMP_CLUSTER_URL"]:
        raise RuntimeError("Разрешено только временное подключение")
    schema = settings.db_schema
    assert schema in ("diplom_all", "diplom_demo")
    cfg = Config("alembic.ini")

    def sql(query):
        with engine.begin() as conn:
            conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            return conn.execute(text(query))

    def rejects(query):
        try:
            sql(query)
        except IntegrityError:
            return
        raise AssertionError("Ожидалось ограничение БД")

    command.upgrade(cfg, "0018")
    if settings.is_demo:
        sql("INSERT INTO product (name,id_product_category) VALUES ('Молоко 1%',1)")
    sql("INSERT INTO user_group (name) VALUES ('Старая группа')")
    sql("""INSERT INTO user_group_product
        (id_user_group,id_product,product_name,id_unit_of_measurement,quantity,
         best_before,id_product_category)
        VALUES (1,1,'Прежняя партия',1,400,current_date,1)""")
    sql("""INSERT INTO user_group_product_consumption
        (id_user_group_product,quantity,date_time) VALUES (1,150,now())""")
    sql("""INSERT INTO user_group_product_waste
        (id_user_group_product,quantity,date_time) VALUES (1,20,now())""")
    sql("INSERT INTO user_group_purchase (id_user_group,create_date_time) VALUES (1,now())")
    tables = ["user_group_product", "user_group_product_consumption",
              "user_group_product_waste", "user_group_purchase"]

    def snapshot():
        return [sql(f"SELECT * FROM {name} ORDER BY id").all() for name in tables]

    def preflight():
        query = Path("check_households.sql").read_text().replace("diplom_all", schema)
        with engine.connect() as conn:
            conn.exec_driver_sql(query)

    original = snapshot()
    preflight()
    sql("INSERT INTO user_group_purchase (id_user_group,create_date_time) VALUES (1,now())")
    try:
        command.upgrade(cfg, "head")
    except RuntimeError as exc:
        assert "повтор id_user_group" in str(exc)
    else:
        raise AssertionError("Миграция не остановилась на двух открытых списках")
    assert sql("SELECT version_num FROM alembic_version").scalar() == "0018"
    assert sql("SELECT count(*) FROM user_group_purchase").scalar() == 2
    # Удаляем только дубликат, созданный выше в одноразовом кластере.
    sql("DELETE FROM user_group_purchase WHERE id=2")
    command.upgrade(cfg, "head")
    preflight()
    assert sql("SELECT data_mode FROM user_group").scalar() == "legacy"
    assert snapshot() == original
    command.downgrade(cfg, "0018")
    assert snapshot() == original
    command.upgrade(cfg, "head")
    assert snapshot() == original
    assert sql("SELECT count(*) FROM real_households").scalar() == 0
    if settings.is_demo:
        assert sql("SELECT id,name,base_product_id,variant_id FROM product").all() == [(1,"Молоко 1%",None,None)]
    rejects("INSERT INTO user_group_purchase (id_user_group,create_date_time) VALUES (1,now())")
    rejects("INSERT INTO user_group_purchase (id_user_group,create_date_time) VALUES (999,now())")
    other_mode = "real" if settings.is_demo else "demo"
    rejects(f"UPDATE user_group SET data_mode='{other_mode}' WHERE id=1")
    print(schema, "migration / rollback / constraints OK", flush=True)

    app = FastAPI()
    for module in (auth, pantry, shopping, admin):
        app.include_router(module.router)
    with TestClient(app) as client:
        def register(login):
            result = client.post("/api/auth/register", json={
                "login": login, "password": secrets.token_urlsafe(16), "data_mode": other_mode,
            })
            assert result.status_code == 201, result.status_code
            account = result.json()
            group = account["groups"][0]
            assert group["data_mode"] == ("demo" if settings.is_demo else "real")
            return group["id"], {"Authorization": "Bearer " + account["token"]}

        group, headers = register("demo")
        second, other = register("second")
        rejects(f"""INSERT INTO user_group_purchase_product
            (id_user_group,id_user_group_purchase,id_product,product_name,
             id_unit_of_measurement,quantity,id_product_category,create_date_time)
            VALUES ({group},1,1,'Рис',1,300,1,now())""")
        path = f"/api/groups/{group}"
        for suffix in ("/products", "/purchases"):
            assert client.get(path + suffix, headers=headers).json() == []
            assert client.get(path + suffix, headers=other).status_code == 403
            assert client.get(path + suffix).status_code == 401
        assert client.get(path + "/usage", headers=other).status_code == 403
        assert client.patch(path + "/purchase/plan", headers=other,
                            json={"plan_date": "2027-01-01"}).status_code == 403
        assert client.get(f"/api/groups/{second}/products", headers=other).json() == []

        def plan(_):
            response = client.patch(path + "/purchase/plan", headers=headers,
                                    json={"plan_date": "2027-01-01"})
            assert response.status_code == 200
            return response.json()["id"]

        with ThreadPoolExecutor(2) as pool:
            assert len(set(pool.map(plan, range(2)))) == 1

        with patch.object(settings, "db_schema", "other_schema"):
            resp = client.get(path + "/products", headers=headers)
            assert resp.status_code == 401

        def run_seed(module, allowed):
            with patch.object(sys, "argv", [module.__name__, "--login", "demo"]):
                try:
                    module.main()
                except SystemExit as exc:
                    assert not allowed and exc.code, exc
                else:
                    assert allowed

        for module in (seed_demo, seed_consumption):
            run_seed(module, settings.is_demo)
            after = snapshot()
            run_seed(module, False)
            assert snapshot() == after
        assert client.get(f"/api/groups/{second}/products", headers=other).json() == []
        if settings.is_demo:
            assert len(client.get(path + "/products", headers=headers).json()) == 20
            assert sql("SELECT count(*) FROM user_group_product_consumption").scalar() > 1
            assert sql("SELECT count(*) FROM real_households").scalar() == 0
            assert sql("SELECT count(*) FROM diplom_all.product").scalar() == 0
            assert sql("SELECT count(*) FROM diplom_all.user_group_product").scalar() == 1
            check_catalog(client, second, other, sql)
            check_hierarchy(client, second, other, headers, sql, rejects)
        else:
            assert snapshot()[:3] == original[:3]
            assert set(sql("SELECT id FROM real_households").scalars()) == {group, second}
    print(schema, "registration / access / parallel plan / seeds OK", flush=True)
    engine.dispose()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Проверка требует включённых assert")
    if sys.argv[1:] == ["--temporary-child"]:
        check_schema()
    else:
        with tempfile.TemporaryDirectory() as directory:
            cluster = pgserver.get_server(directory)
            try:
                url = cluster.get_uri().replace("postgresql://", "postgresql+psycopg://")
                env = dict(os.environ, DATABASE_URL=url, TEMP_CLUSTER_URL=url, POSTGRES_HOST="",
                           JWT_SECRET=secrets.token_urlsafe(48))
                for name in ("diplom_all", "diplom_demo"):
                    subprocess.run([sys.executable, "-B", __file__, "--temporary-child"],
                                   env=dict(env, DB_SCHEMA=name), check=True)
            finally:
                cluster.cleanup()
