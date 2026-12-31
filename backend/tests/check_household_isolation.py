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
    sql("""UPDATE "user" SET is_admin=true, admin_role='owner' WHERE login='second'""")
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


def check_receipts(client, admin, user, sql, snapshot):
    route = "/api/catalog/receipt-preview"
    aliases = "/api/admin/catalog/aliases"
    before = snapshot()
    products = sql("SELECT * FROM product ORDER BY id").all()

    def preview(text):
        resp = client.post(route, headers=user, json={"text": text})
        assert resp.status_code == 200, resp.text
        return resp.json()

    assert client.post(route, json={"text": "мол"}).status_code == 401
    assert client.post(route, headers=user, json={"text": "  "}).status_code == 422
    assert client.post(route, headers=user, json={"text": "мол\nкеф"}).status_code == 422
    line = "МОЛ ПРОСТОКВ ПАСТ 3.2% 930МЛ"
    milk = preview(line)
    assert milk["original"] == line and milk["status"] == "suggested"
    assert milk["amount"]["quantity"] == 930 and milk["amount"]["base_unit"] == "мл"
    single, = milk["candidates"]
    assert single["name"] == "Молоко 3,2%"
    assert preview("МОЛ ОВСЯНОЕ 1Л")["status"] == "unknown"
    assert preview("МОЛ 8% 1Л")["status"] == "unknown"
    assert preview("КЕФ. 2.5% 2х0,5 л")["amount"]["quantity"] == 1000
    assert preview("Молоко")["amount"] is None
    assert client.get(aliases, headers=user).status_code == 403
    data = dict(name="МЛК", base_product_id=single["base_product_id"])
    assert client.post(aliases, headers=user, json=data).status_code == 403
    assert client.post(aliases, headers=admin, json=data).status_code == 409
    def change(base_id, operation="add"):
        edit = dict(text="МЛК", operation=operation, base_product_id=base_id)
        proof = client.post("/api/admin/products/preview", headers=admin, json=edit)
        proof.raise_for_status()
        client.post("/api/admin/products/apply", headers=admin,
                    json=dict(edit=edit, ticket=proof.json()["ticket"])).raise_for_status()
    change(data["base_product_id"])
    assert client.post("/api/admin/products/preview", headers=admin,
        json=dict(text="млк.", operation="add", base_product_id=data["base_product_id"])).status_code == 409
    found = client.get("/api/products/search", params={"query": "МЛК"}).json()
    assert found and all(row["base_product_id"] == data["base_product_id"] for row in found)
    assert preview("МЛК 3,2%")["candidates"] == [single]
    kefir = preview("кеф")["candidates"][0]
    change(kefir["base_product_id"])
    assert preview("млк")["status"] == "ambiguous"
    change(kefir["base_product_id"], "remove")
    assert preview("млк")["status"] == "suggested"
    assert snapshot() == before and sql("SELECT * FROM product ORDER BY id").all() == products
    print("receipt preview / aliases / ambiguity / no writes OK", flush=True)


def check_family_aliases(client, first, a, second, b, member, sql, snapshot):
    sql(f"""INSERT INTO user_group_user (id_user,id_user_group)
            SELECT id,{first} FROM "user" WHERE login='relative'""")
    path = f"/api/groups/{first}/catalog"
    other = f"/api/groups/{second}/catalog"
    aliases = path + "/aliases"
    line = "МОЛ. СЕМ 930 мл"
    before = snapshot()
    global_before = sql("SELECT * FROM product_alias ORDER BY id").all()
    products = sql("SELECT * FROM product ORDER BY id").all()
    bases = {r["name"]: r for r in client.get("/api/catalog/bases").json()}
    milk = bases["Молоко"]
    fat = {v["fat_percent"]: v["id"] for v in milk["variants"]}
    choice = dict(text=line, base_product_id=milk["id"], variant_id=fat[3.2])

    def preview(url, headers, text=line):
        resp = client.post(url + "/receipt-preview", headers=headers, json={"text": text})
        assert resp.status_code == 200, resp.text
        return resp.json()

    assert client.get(aliases).status_code == 401
    assert client.get(aliases, headers=b).status_code == 403
    assert client.put(aliases, headers=b, json=choice).status_code == 403
    assert client.post(path + "/receipt-preview", headers=b, json={"text": line}).status_code == 403
    assert preview(path, a)["status"] == "unknown"
    assert client.get(aliases, headers=a).json() == []
    for patch in [dict(variant_id=bases["Кефир"]["variants"][0]["id"]),
                  dict(text="Мол. сем 2,5% 1л"), dict(text="    "), dict(text="123"),
                  dict(id_user_group=second), dict(confirmed_by=1)]:
        assert client.put(aliases, headers=a, json={**choice, **patch}).status_code == 422

    def put(headers, data):
        return client.put(aliases, headers=headers, json=data)

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: put(a, choice), range(2)))
    assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    entry = responses[0].json()
    assert entry == responses[1].json() and entry["name_key"] == "мол сем"
    assert client.get(aliases, headers=member).json() == [entry]
    result = preview(path, member, "  мол   сем 2х0,5 л")
    assert result["household_alias_id"] == entry["id"] and result["amount"]["quantity"] == 1000
    assert result["candidates"][0]["variant_id"] == fat[3.2]
    assert preview(path, a, "мол сем 2,5% 1л")["status"] == "unknown"
    assert preview(other, b)["status"] == preview("/api/catalog", a)["status"] == "unknown"
    assert client.delete(f"{aliases}/{entry['id']}", headers=b).status_code == 403
    assert client.delete(f"{other}/aliases/{entry['id']}", headers=b).status_code == 404
    changed = dict(choice, variant_id=fat[2.5])
    assert client.put(other + "/aliases", headers=b, json=changed).status_code == 200
    assert preview(other, b)["candidates"][0]["variant_id"] == fat[2.5]
    assert preview(path, a)["candidates"][0]["variant_id"] == fat[3.2]
    assert put(member, changed).status_code == 409
    revised = put(member, dict(changed, expected_id=entry["id"])).json()
    assert revised["id"] != entry["id"] and revised["variant_id"] == fat[2.5]
    assert put(a, dict(choice, expected_id=entry["id"])).status_code == 409
    assert client.delete(f"{aliases}/{entry['id']}", headers=a).status_code == 404
    assert client.delete(f"{aliases}/{revised['id']}", headers=a).status_code == 204
    assert preview(path, member)["status"] == "unknown"
    assert preview(other, b)["status"] == "suggested"
    assert preview(path, a, "МОЛ")["candidates"][0]["variant_id"] is None
    override = put(a, dict(choice, text="МОЛ")).json()
    assert preview(path, member, "МОЛ")["candidates"][0]["variant_id"] == fat[3.2]
    assert client.delete(f"{aliases}/{override['id']}", headers=member).status_code == 204
    assert preview(path, a, "МОЛ")["candidates"][0]["variant_id"] is None
    assert snapshot() == before and sql("SELECT * FROM product ORDER BY id").all() == products
    assert sql("SELECT * FROM product_alias ORDER BY id").all() == global_before
    print("family alias / member / isolation / concurrent writes / stale changes / reset OK", flush=True)


def check_packages(client, group, headers, sql):
    path = f"/api/groups/{group}"
    units = {r["name"]: r["id"] for r in client.get("/api/units").json()}
    expiry = "2099-02-04"
    bottle = dict(kind="bottle", count=2, size=930, unit="мл")
    milk = dict(name="Молоко 3,2%", category="Молочные", unit_id=units["мл"],
                best_before=expiry, brand="  Марка   А ", package=bottle)

    def post(**patch):
        return client.post(path + "/products", headers=headers, json={**milk, **patch})

    first = post()
    assert first.status_code == 201, first.text
    item = first.json()
    assert item["quantity"] == 1860 and item["brand"] == "Марка А"
    second = post(brand="марка а", package=dict(bottle, size=0.93, unit="л")).json()
    assert second["package"]["id"] == item["package"]["id"]
    assert second["brand"] == item["brand"]
    assert post(brand="Марка Б").status_code == 201
    assert post(package=dict(bottle, kind="carton", size=900)).status_code == 201
    assert sql("SELECT count(*) FROM brand").scalar() == 2
    assert sql("SELECT count(*) FROM product_package").scalar() == 2
    assert len(client.get(path + "/products", headers=headers).json()) == 4
    for bad in [dict(count=0), dict(count=1.5), dict(size=0), dict(unit="г"), dict(unit="уп")]:
        assert post(package={**bottle, **bad}).status_code == 422
    assert post(quantity=930).status_code == 422
    assert post(unit_id=units["шт"], package=dict(bottle, size=1.5, unit="шт")).status_code == 422
    used = client.post(path + f"/products/{item['id']}/consumption", headers=headers,
                       json={"quantity": 500}).json()
    assert used["remaining"] == 1360 and used["package"] == item["package"]
    stock, = client.get(path + "/base-stock", headers=headers).json()
    assert stock["quantity"] == 1860 * 3 + 1800 - 500
    line = client.post(path + "/purchases", headers=headers, json=dict(
        name="Рис басмати", category="Крупы и макароны", quantity=300, unit_id=units["г"])).json()
    pack = dict(count=2, kind="bag", unit="кг", size=0.25)
    checkout = dict(id=line["id"], brand="Зерно", package=pack, storage_place_id=1, best_before=expiry)
    url = path + "/purchase/checkout"
    assert client.post(url, headers=headers, json={"items": [dict(checkout, quantity=300)]}).status_code == 422
    assert client.post(url, headers=headers, json={"items": [checkout]}).status_code == 204
    assert client.post(url, headers=headers, json={"items": [checkout]}).status_code == 422
    rice, = [r for r in client.get(path + "/products", headers=headers).json() if r["brand"] == "Зерно"]
    assert rice["quantity"] == 500 and rice["package"]["size"] == 250
    assert client.get(path + "/purchases", headers=headers).json() == []
    print("packages / brands / conversion / consumption / actual purchase / retry OK", flush=True)


def check_admin(client, user, admin):
    for endpoint in ("users", "feedback", "news"):
        url = "/api/admin/" + endpoint
        assert client.get(url, headers=user).status_code == 403
        assert client.get(url, headers=admin).status_code == 200
    message = {"header":"Сверка: гречка и пшено", "body":"Ёмкость 0,5 л. Осталось 250 г из 400 г."}
    url = "/api/admin/news"
    assert client.post(url, headers=user, json=message).status_code == 403
    created = client.post(url, headers=admin, json=message)
    assert created.status_code == 201, created.text
    key = created.json()["id"]
    seen = client.post(f"/api/news/{key}/seen", headers=user).json()
    assert seen["body"] == message["body"] and seen["header"] == message["header"]
    viewers = client.get(f"{url}/{key}/seen", headers=admin).json()
    assert any(v["login"] == "demo" for v in viewers)
    changed = dict(message, body="Исправление: ½ упаковки, 250 г")
    assert client.patch(f"{url}/{key}", headers=admin, json=changed).json()["body"] == changed["body"]
    assert client.delete(f"{url}/{key}", headers=admin).status_code == 204
    print("admin access / UTF-8 / news / seen OK", flush=True)
    question = "После сверки осталось 250 г. Как отменить расход?"
    sent = client.post("/api/feedback", headers=user, data={"text":question})
    assert sent.status_code == 201, sent.text
    ticket = "/api/admin/feedback/" + str(sent.json()["id"])
    assert client.get(ticket, headers=user).status_code == 403
    assert client.get(ticket, headers=admin).json()["feedback_text"] == question
    reply = dict(header="Ответ по сверке", body="Кладовая → История кладовой → Отменить операцию")
    response = client.post(ticket+"/reply", headers=admin, json=reply)
    assert response.status_code == 201, response.text
    personal = "/api/news/personal/" + str(response.json()["id"]) + "/seen"
    assert client.post(personal, headers=admin).status_code == 404
    result = client.post(personal, headers=user).json()
    assert result["body"] == reply["body"] and result["is_personal"]
    print("feedback / private reply / Cyrillic OK", flush=True)


def check_schema():
    from alembic import command
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.config import settings
    from app.database import engine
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
        return [sql(f"SELECT to_jsonb(t) - 'brand_id' - 'package_id' - 'package_count' - 'status' - 'undone_at' "
                    f"- 'needs_review' - 'estimated_best_before' FROM {name} t ORDER BY id").all() for name in tables]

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
    assert sql("SELECT status FROM user_group_purchase").scalar() == "planned"
    sql("UPDATE user_group_purchase SET status='cancelled' WHERE id=1")
    try:
        command.downgrade(cfg, "0024")
    except RuntimeError as exc:
        assert "отменённые закупки" in str(exc)
    else:
        raise AssertionError("Откат открыл бы отменённые закупки")
    sql("UPDATE user_group_purchase SET status='planned' WHERE id=1")
    rejects("UPDATE user_group_purchase SET status='completed' WHERE id=1")
    rejects("UPDATE user_group_purchase SET status='other' WHERE id=1")
    assert sql("SELECT brand_id, package_id, package_count FROM user_group_product").all() == [(None, None, None)]
    assert sql("SELECT needs_review FROM user_group_product").all() == [(False,)]
    assert sql("SELECT estimated_best_before FROM user_group_product").all() == [(None,)]
    for table in ("user_group_product_consumption", "user_group_product_waste"):
        assert sql(f"SELECT undone_at FROM {table}").all() == [(None,)]
    assert snapshot() == original
    command.downgrade(cfg, "0018")
    assert snapshot() == original
    sql("""INSERT INTO user_group_purchase (id_user_group,create_date_time,actual_date)
           VALUES (1,now(),now())""")
    sql("""INSERT INTO user_group_purchase_product
           (id_user_group,id_user_group_purchase,id_product,product_name,
            id_unit_of_measurement,quantity,id_product_category,create_date_time,is_purchased)
           VALUES (1,1,1,'Рис',1,300,1,now(),true)""")
    original = snapshot()
    command.upgrade(cfg, "head")
    assert sql("SELECT estimated_best_before FROM user_group_product").all() == [(None,)]
    assert snapshot() == original
    assert sql("SELECT status FROM user_group_purchase ORDER BY id").scalars().all() == [
        "partial", "completed"
    ]
    assert sql("SELECT count(*) FROM real_households").scalar() == 0
    if settings.is_demo:
        assert sql("SELECT id,name,base_product_id,variant_id FROM product").all() == [(1,"Молоко 1%",None,None)]
    rejects("INSERT INTO user_group_purchase (id_user_group,create_date_time) VALUES (1,now())")
    rejects("INSERT INTO user_group_purchase (id_user_group,create_date_time) VALUES (999,now())")
    other_mode = "real" if settings.is_demo else "demo"
    rejects(f"UPDATE user_group SET data_mode='{other_mode}' WHERE id=1")
    print(schema, "migration / rollback / constraints OK", flush=True)

    # Проверяем настоящую сборку маршрутов и политик, включая предпросмотр синонимов.
    from app.main import app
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

        def real_records():
            return [sql(f"SELECT * FROM diplom_all.{table} ORDER BY id").all()
                    for table in ("product", "user_group_product", "brand", "product_package")]

        real_before = real_records()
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
            assert real_records() == real_before
            check_catalog(client, second, other, sql)
            check_hierarchy(client, second, other, headers, sql, rejects)
            check_receipts(client, other, headers, sql, snapshot)
        else:
            assert snapshot()[:3] == original[:3]
            assert set(sql("SELECT id FROM real_households").scalars()) == {group, second}
        _, member = register("relative")
        check_family_aliases(client, group, headers, second, other, member, sql, snapshot)
        package_group, package_headers = register("packager")
        check_packages(client, package_group, package_headers, sql)
        state = f"/api/groups/{package_group}/purchase/status"
        assert client.get(state, headers=package_headers).json()["status"] == "completed"
        assert client.get(path + "/purchase/status", headers=other).status_code == 403
        active = client.get(path + "/purchase/status", headers=headers).json()
        assert active["status"] == "planned"
        cancel = path + f"/purchase/{active['id']}/cancel"
        assert client.post(cancel, headers=other).status_code == 403
        assert client.post(cancel, headers=headers).json()["status"] == "cancelled"
        assert client.get(path + "/purchase", headers=headers).status_code == 404
        assert plan(None) != active["id"]
        assert client.post(cancel, headers=headers).status_code == 409
        assert client.get(path + "/purchase/status", headers=headers).json()["status"] == "planned"
        current = client.get(path + "/purchase/status", headers=headers).json()["id"]
        finish = path + f"/purchase/{current}/finish"
        assert client.post(finish, headers=other, json={"pending_ids": []}).status_code == 403
        assert client.post(finish, headers=headers, json={"pending_ids": []}).status_code == 409
        gram = next(u["id"] for u in client.get("/api/units").json() if u["name"] == "г")
        line = client.post(path + "/purchases", headers=headers, json=dict(
            name="Рис", category="Крупы и макароны", quantity=400, unit_id=gram)).json()
        item = dict(id=line["id"], quantity=150, storage_place_id=1, best_before="2099-01-01")
        assert client.post(path + "/purchase/checkout", headers=headers, json={"items": [item]}).status_code == 204
        rest, = client.get(path + "/purchases", headers=headers).json()
        assert rest["quantity"] == 250
        assert client.post(finish, headers=headers, json={"pending_ids": []}).status_code == 409
        body = {"pending_ids": [rest["id"]]}
        assert client.post(finish, headers=headers, json=body).json()["status"] == "completed"
        assert client.post(finish, headers=headers, json=body).status_code == 409
        assert client.get(path + "/purchases", headers=headers).json() == []
        assert plan(None) != current
        assert client.post(finish, headers=headers, json=body).status_code == 409
        cycle = plan(None)
        next_url = path + f"/purchase/{cycle}/next"
        assert client.post(next_url, headers=other, json=body).status_code == 403
        assert client.post(next_url, headers=headers, json={"pending_ids": []}).status_code == 409
        data = dict(name="Рис", category="Крупы и макароны", quantity=400, unit_id=gram,
                    purchase_id=cycle)
        row = client.post(path + "/purchases", headers=headers, json=data).json()
        def receive(row_id, quantity):
            return client.post(path + "/purchase/checkout", headers=headers,
                               json={"items": [dict(item, id=row_id, quantity=quantity)]})

        assert receive(row["id"], 150).status_code == 204
        rest, = client.get(path + "/purchases", headers=headers).json()
        assert receive(rest["id"], 100).status_code == 204
        assert client.get(path + "/purchase/status", headers=headers).json()["id"] == cycle
        assert client.post(next_url, headers=headers, json={"pending_ids": [rest["id"]]}).status_code == 409
        last, = client.get(path + "/purchases", headers=headers).json()
        assert last["quantity"] == 150
        before = client.get(path + "/products", headers=headers).json()

        def start_next(_):
            return client.post(next_url, headers=headers, json={"pending_ids": [last["id"]]})

        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(start_next, range(2)))
        assert sorted(r.status_code for r in responses) == [201, 409]
        new = next(r.json() for r in responses if r.status_code == 201)
        assert new["id"] != cycle and new["status"] == "planned" and new["plan_date"] is None
        def events(cid):
            return sql(f"SELECT kind FROM purchase_event WHERE household_id={group} "
                       f"AND cycle_id={cid} AND kind <> 'list_action' ORDER BY id").scalars().all()
        assert events(active["id"])[-1] == "purchase_cancelled"
        assert events(current) == ["purchase_started", "first_line_added",
                                   "purchase_recorded", "purchase_closed"]
        assert events(cycle) == ["purchase_started", "first_line_added",
                                 "purchase_recorded", "purchase_recorded", "purchase_closed"]
        assert events(new["id"]) == ["purchase_started"]
        print(schema, "purchase events / cancellation / deduplication OK", flush=True)
        assert client.post(path + "/purchases", headers=headers, json=data).status_code == 422
        assert receive(last["id"], 150).status_code == 422
        assert client.get(path + "/purchases", headers=headers).json() == []
        assert client.get(path + "/products", headers=headers).json() == before
        print(schema, "top-up / concurrent next cycle / stale list OK", flush=True)
        preflight()
        # Проверяем защиту журнала закупок независимо от более поздних ограничений.
        purchases = ScriptDirectory.from_config(cfg).get_revision("0026")
        with engine.connect() as conn, Operations.context(MigrationContext.configure(conn)):
            try:
                purchases.module.downgrade()
            except RuntimeError as exc:
                assert "непустой журнал закупок" in str(exc)
            else:
                raise AssertionError("Откат уничтожил бы историю закупок")
        try:
            command.downgrade(cfg, "0024")
        except RuntimeError as exc:
            # Только в demo выше провели правки общих синонимов (0049).
            # В другой схеме первый запрет связан с паролями (0047).
            message = "непустой журнал изменений синонимов" if settings.is_demo else "Откат невозможен"
            assert message in str(exc)
        else:
            raise AssertionError("Откат уничтожил бы журнал")
        head = ScriptDirectory.from_config(cfg).get_current_head()
        assert sql("SELECT version_num FROM alembic_version").scalar_one() == head
        url = f"/api/groups/{group}/meals"
        library = client.get(url+"/catalog", headers=headers).json()
        from app.routers.meals import Plan
        for dish in library:
            Plan(name=dish["name"], portions=4, base_portions=dish["base_portions"],
                 planned_at="2027-01-01T12:00", ingredients=dish["ingredients"])
            assert dish["minutes"] > 0 and dish["difficulty"] and len(dish["steps"]) >= 2
            assert dish["nutrition"]["per_portion"] or dish["nutrition"]["missing"]
            assert dish["cost"]["per_portion"] is not None or dish["cost"]["missing"]
        assert [d["id"] for d in library] == list(range(1,501))
        assert sum(len(d["ingredients"]) for d in library[:80]) == 380
        assert client.get(url+"/catalog", headers=other).status_code == 403
        assert client.get(url+"/catalog").status_code in (401,403)
        assert client.get(url+"/recipes", headers=headers).json() == []
        pilaf = next(d for d in library if d["name"] == "Куриный плов")
        trial = {k:pilaf[k] for k in ("name","base_portions","ingredients")}
        trial.update(portions=4,planned_at="2031-04-03T18:00:00")
        planned_dish = client.post(url, headers=headers, json=trial).json()
        assert planned_dish["amounts"][0] == 360
        trial["ingredients"][0]["amount"] = 140
        changed = client.put(url+f"/{planned_dish['id']}?version=1",headers=headers,json=trial).json()
        assert changed["amounts"][0] == 280 and changed["original"]["ingredients"][0]["amount"] == 180
        original = client.get(url+"/catalog", headers=headers).json()
        assert next(d for d in original if d["id"] == pilaf["id"])["ingredients"][0]["amount"] == 180
        print(schema, "500 templates / steps / nutrition / prices / private access / immutable portions OK", flush=True)
        meal = dict(name="Рис", portions=2, planned_at="2027-01-01T12:00:00",
                    ingredients=[dict(name="Рис", amount=150, unit="г"),
                                 dict(name="Соль", amount=None, unit="г")], base_portions=2)
        assert client.post(url, headers=headers, json=dict(meal, portions=0)).status_code == 422
        created = client.post(url, headers=headers, json=dict(meal, save_recipe=True))
        assert created.status_code == 201, created.text
        edit = url + f"/{created.json()['id']}"
        change = dict(meal, portions=4, planned_at="2027-01-02T13:00:00")
        assert client.put(edit+"?version=1", headers=other, json=change).status_code == 403
        assert client.put(edit.replace(f"/{group}/", f"/{second}/")+"?version=1",
                          headers=other, json=change).status_code == 404
        updated = client.put(edit+"?version=1", headers=headers, json=change).json()
        assert updated["original"] == meal and updated["portions"] == 4
        assert updated["amounts"] == [300, None]
        assert client.put(edit+"?version=1", headers=headers, json=meal).status_code == 409
        def day(d):
            return client.get(url+f"?start={d}&end={d}", headers=headers).json()
        assert day("2027-01-01") == [] and day("2027-01-02") == [updated]
        assert client.post(edit+"/cancel?version=2", headers=headers).json()["cancelled"]
        assert day("2027-01-02")[0]["original"] == meal
        recipe, = client.get(url+"/recipes", headers=headers).json()
        assert recipe.pop("meal_id") == created.json()["id"] and recipe == meal
        modified = dict(recipe, ingredients=[dict(name="Рис", amount=180, unit="г")])
        assert client.post(url, headers=headers, json=modified).json()["amounts"] == [180]
        assert client.get(url+"/recipes", headers=headers).json()[0]["ingredients"] == meal["ingredients"]
        assert client.get(url+"/recipes", headers=other).status_code == 403
        assert client.get(f"/api/groups/{second}/meals/recipes", headers=other).json() == []
        print(schema, "recipe reuse / portions / unknown amount OK", flush=True)
        from base64 import b64encode, b64decode
        from io import BytesIO
        from PIL import Image
        photo = BytesIO()
        Image.new("RGB", (160, 90), "orange").save(photo, "JPEG")
        own = dict(trial, name="Свой рецепт", planned_at="2032-02-02T11:15:00",
                   template_id=34, instructions="Промыть рис.\nПриготовить плов.", save_recipe=True,
                   photo="data:image/jpeg;base64," + b64encode(photo.getvalue()).decode())
        assert client.post(url, headers=headers, json=dict(own, photo="data:,bad")).status_code == 422
        added = client.post(url, headers=headers, json=own)
        assert added.status_code == 201, added.text
        saved = client.get(url+"/recipes", headers=headers).json()[0]
        assert saved["instructions"] == own["instructions"] and saved["template_id"] == 34
        assert day("2032-02-02")[0]["photo"] == saved["photo"]
        with Image.open(BytesIO(b64decode(saved["photo"].split(",")[1]))) as thumb:
            thumb.load()
            assert thumb.size == (160, 90) and thumb.format == "JPEG"
        assert client.get(url+"/recipes", headers=other).status_code == 403
        assert client.get(f"/api/groups/{second}/meals/recipes", headers=other).json() == []
        print(schema,"private JPEG recipe / instructions / isolation OK",flush=True)
        review_url = url + "/reviews"
        zero = dict(name="Рис", unit="г", amount=0, state="confirmed", threshold=500)
        assert client.post(review_url, headers=headers, json=dict(zero, threshold=0)).status_code == 422
        assert client.post(review_url, headers=headers, json=dict(zero, state="unknown")).status_code == 422
        for payload in (zero, dict(zero, amount=200, best_before="2030-01-01"),
                        dict(zero, state="stale", amount=None), dict(zero, state="unknown", amount=None)):
            assert client.post(review_url, headers=headers, json=payload).status_code == 201
        history = client.get(review_url, headers=headers).json()
        assert [r["amount"] for r in history] == [None, None, 200, 0]
        assert all(r["threshold"] == 500 for r in history)
        assert all(r["checked_at"] and not r["changed"] for r in history)
        assert client.get(review_url, headers=other).status_code == 403
        sql(f"UPDATE user_group_product SET quantity=quantity+1 WHERE id_user_group={group} AND product_name='Рис'")
        assert client.get(review_url, headers=headers).json()[0]["changed"]
        print(schema, "stock review / history / changed quantity OK", flush=True)
        mid = day("2027-01-01")[0]["id"]
        origin = dict(ingredient="Рис", unit="г", versions={str(mid):1})
        planned = dict(data, purchase_id=new["id"], meal_source=origin)
        def add_planned(body):
            return client.post(path+"/purchases", headers=headers, json=body)
        assert add_planned(dict(planned, meal_source=dict(origin, versions={str(mid):2}))).status_code == 409
        saved = add_planned(planned)
        snapshot_source = dict(origin, meals=[dict(id=mid, name=meal["name"], planned_at=meal["planned_at"])])
        assert saved.status_code == 201 and saved.json()["meal_source"] == snapshot_source, saved.text
        assert saved.json()["author"] == "demo"
        assert add_planned(planned).status_code == 409
        assert add_planned(dict(planned, meal_source=None)).status_code == 201
        assert receive(saved.json()["id"], 100).status_code == 204
        lines = client.get(path+"/purchases", headers=headers).json()
        assert {r["quantity"] for r in lines} == {300,400}
        assert all(r["author"] == "demo" for r in lines)
        assert next(r for r in lines if r["quantity"] == 300)["meal_source"] == snapshot_source
        assert next(r for r in lines if r["quantity"] == 400)["meal_source"] is None
        assert next(r for r in lines if not r["meal_source"])["plan_check"] is None
        def current_check():
            return next(r["plan_check"] for r in client.get(path+"/purchases", headers=headers).json()
                        if r["meal_source"])
        assert "Уточните остаток" in current_check()
        assert client.post(review_url, headers=headers, json=zero).status_code == 201
        assert "Не хватает 180 г" in current_check(), current_check()
        print(schema, "meal origin / partial purchase / manual line OK", flush=True)
        manual = next(r for r in lines if r["meal_source"] is None)
        def revise(row, auth, amount):
            return client.patch(path+f"/purchases/{row['id']}", headers=auth, json={"quantity":amount})
        assert revise(manual, other, 350).status_code == 403
        edited = revise(manual, member, 350)
        assert edited.status_code == 200, edited.text
        assert revise(manual, headers, 410).status_code == 409
        assert receive(manual["id"], 400).status_code == 422
        latest = revise(edited.json(), headers, 400).json()
        assert latest["quantity"] == 400 and latest["author"] == "demo"
        assert [r["author"] for r in latest["edits"]] == ["relative", "demo"]
        print(schema, "shared list / two authors / stale edit OK", flush=True)
        cook = url+f"/{mid}/consume?version=1"
        def balance():
            return sum(p["remaining"] for p in client.get(path+"/products", headers=headers).json()
                       if p["name"] == "Рис")
        initial = balance()
        assert client.post(cook, headers=other, json={"best_before":"2099-01-01","amounts":[100]}).status_code == 403
        assert client.post(cook, headers=headers, json={"best_before":"2099-01-01","amounts":[999999]}).status_code == 409
        assert balance() == initial
        result = client.post(cook, headers=headers, json={"best_before":"2099-01-01","amounts":[100]})
        assert result.status_code == 200 and result.json()["cooked"], result.text
        assert "больше не требуется" in current_check()
        assert client.post(cook, headers=headers, json={"best_before":"2099-01-01","amounts":[100]}).status_code == 409
        assert balance() == initial - 100
        extra = client.post(url, headers=headers, json=meal).json()["id"]
        assert client.post(url+f"/{extra}/consume?version=1", headers=headers,
                           json={"best_before":"2099-01-01","amounts":[10,999999]}).status_code == 409
        assert balance() == initial - 100
        print(schema, "meal consumption / retry / rollback OK", flush=True)
        journal = path+"/stock-actions"
        assert client.get(journal, headers=other).status_code == 403
        actions = client.get(journal, headers=headers).json()
        assert actions[0]["kind"] == "meal" and actions[0]["meal_id"] == mid
        from datetime import datetime as clock
        from zoneinfo import ZoneInfo
        actual_day = clock.fromisoformat(actions[0]["created_at"]).astimezone(ZoneInfo("Europe/Moscow")).date()
        cooked_url = url+f"/history?start={actual_day}&end={actual_day}"
        assert client.get(cooked_url, headers=other).status_code == 403
        actual = client.get(cooked_url, headers=headers).json()
        assert actual[0]["id"] == mid and actual[0]["amounts"] == [100]
        assert actual[0]["cooked_at"].endswith("+03:00")
        assert len({a["cycle_id"] for a in actions if a["kind"] == "purchase"}) >= 2
        assert all(a["group_id"] == group and a["created_at"] for a in actions)
        assert client.get(journal+"?before="+str(actions[0]["id"]), headers=headers).json()[0] == actions[1]
        print(schema, "stock history / cycles / access OK", flush=True)
        def undo(a, auth=headers):
            return client.post(journal+f"/{a['id']}/undo", headers=auth)
        assert undo(actions[0], other).status_code == 403
        reverted = undo(actions[0])
        assert reverted.status_code == 200, reverted.text
        assert undo(actions[0]).status_code == 409
        assert balance() == initial
        assert not day("2027-01-01")[0]["cooked"]
        assert not any(m["id"] == mid for m in client.get(cooked_url, headers=headers).json())
        print(schema, "cooked history / Moscow time / undo OK", flush=True)
        assert client.get(journal, headers=headers).json()[0]["undone_at"]
        last_purchase = next(a for a in actions if a["kind"] == "purchase")
        assert undo(last_purchase).status_code == 200
        assert balance() == initial - float(last_purchase["lines"][0]["amount"])
        product = client.post(path+"/products", headers=headers, json=dict(
            name="Тест отмены", category="Крупы и макароны", quantity=300, unit_id=gram,
            storage_place_id=1, best_before="2099-01-01")).json()
        def latest():
            return client.get(journal, headers=headers).json()[0]
        addition = latest()
        for suffix, body in [("consumption", {"quantity":300}),
                             ("waste", {"quantity":125, "reason":"spoiled"})]:
            response = client.post(path+f"/products/{product['id']}/"+suffix, headers=headers, json=body)
            assert response.status_code == 201, response.text
            assert undo(addition).status_code == 409
            action = latest()
            with ThreadPoolExecutor(2) as pool:
                assert sorted(pool.map(lambda _:undo(action).status_code, range(2))) == [200,409]
            restored = client.get(path+"/products", headers=headers).json()
            assert next(r for r in restored if r["id"] == product["id"])["remaining"] == 300
        assert undo(addition).status_code == 200
        print(schema, "undo meal / purchase / consumption / waste / concurrent retry OK", flush=True)
        test_lot = client.post(path+"/products", headers=headers, json=dict(
            name="Сверка", category="Крупы и макароны", quantity=400, unit_id=gram,
            storage_place_id=1, best_before="2099-01-01")).json()
        item_url = path+f"/products/{test_lot['id']}"
        unknown = dict(remaining=None, expected=400, expected_review=False)
        assert client.post(item_url+"/review", headers=other, json=unknown).status_code == 403
        assert client.post(item_url+"/review", headers=headers, json=unknown).status_code == 200
        assert latest()["kind"] == "unknown"
        assert client.post(item_url+"/consumption", headers=headers, json={"quantity":10}).status_code == 422
        assert client.post(item_url+"/review", headers=headers, json=unknown).status_code == 409
        corrected = dict(remaining=250, expected=400, expected_review=True)
        assert client.post(item_url+"/review", headers=headers, json=corrected).status_code == 200
        assert latest()["kind"] == "correction"
        assert sql(f"SELECT count(*) FROM user_group_product_consumption WHERE id_user_group_product={test_lot['id']}").scalar() == 0
        assert client.post(item_url+"/review", headers=headers,
            json=dict(remaining=0, expected=250, expected_review=False)).status_code == 200
        assert not any(p["id"] == test_lot["id"] for p in client.get(path+"/products", headers=headers).json())
        print(schema, "unknown / correction / zero without fake consumption OK", flush=True)
        shared = client.post(path+"/products", headers=headers, json=dict(
            name="Общая крупа", category="Крупы и макароны", quantity=400, unit_id=gram,
            storage_place_id=1, best_before="2099-01-01")).json()
        shared_url = path+f"/products/{shared['id']}"
        def take(auth):
            return client.post(shared_url+"/consumption", headers=auth,
                               json=dict(quantity=100, expected=400)).status_code
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(take, [headers, member])) == [201,409]
        actions = client.get(journal, headers=headers).json()[:2]
        assert [a["kind"] for a in actions] == ["unknown","consumption"]
        assert actions[0]["lines"][0]["conflict"]
        assert {a["lines"][0]["actor"] for a in actions} == {"relative","demo"}
        def check_shared():
            return next(p for p in client.get(path+"/products", headers=member).json()
                        if p["id"] == shared["id"])
        assert check_shared()["remaining"] == 300 and check_shared()["needs_review"]
        assert client.post(shared_url+"/review", headers=member, json=dict(
            remaining=300, expected=300, expected_review=True)).status_code == 200
        assert client.post(shared_url+"/waste", headers=headers, json=dict(
            reason="spoiled", quantity=50, expected=400)).status_code == 409
        assert check_shared()["remaining"] == 300 and check_shared()["needs_review"]
        print(schema, "shared stock conflict / review / stale waste OK", flush=True)
        no_date = dict(name="Крупа без даты", category="Крупы и макароны", quantity=250, unit_id=gram,
                       storage_place_id=1, best_before=None)
        item = client.post(path+"/products",headers=headers,json=no_date)
        assert item.status_code == 201 and item.json()["best_before"] is None, item.text
        assert all(r["id"] != item.json()["id"] for r in client.get(path+"/reminders",headers=headers).json())
        assert client.get(path+"/base-stock",headers=headers).status_code == 200
        no_date_plan = client.post(url,headers=headers,json=dict(meal,planned_at="2031-04-08T12:00:00",
            ingredients=[dict(name=no_date["name"],amount=50,unit="г")])).json()
        use_lot = url+f"/{no_date_plan['id']}/consume?version=1"
        assert client.post(use_lot,headers=headers,json={"best_before":"2099-01-01","amounts":[50]}).status_code == 409
        response = client.patch(path+f"/products/{item.json()['id']}",headers=headers,
            json=dict(no_date,best_before="2099-01-01"))
        assert response.status_code == 200, response.text
        assert client.post(use_lot,headers=headers,json={"best_before":"2099-01-01","amounts":[50]}).status_code == 200
        print(schema,"unknown expiry / reminders / correction / consumption OK",flush=True)
        schedule = url + f"/recipes/{created.json()['id']}/schedule"
        batch = dict(dates=["2027-02-01","2027-02-03"], at="18:30", portions=4)
        def assign(payload):
            return client.post(schedule, headers=headers, json=payload)
        assert client.post(schedule, headers=other, json=batch).status_code == 403
        assert assign(dict(batch, dates=[])).status_code == 422
        assert assign(dict(batch, dates=["2027-02-01"]*2)).status_code == 422
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(lambda _: assign(batch).status_code, range(2))) == [201,409]
        assert assign(dict(batch, dates=["2027-02-03","2027-02-04"])).status_code == 409
        assert day("2027-02-04") == [] and day("2027-02-02") == []
        for d in batch["dates"]:
            planned_meal, = day(d)
            assert planned_meal["amounts"] == [300, None]
        print(schema, "batch scheduling / conflict / atomicity OK", flush=True)
        def approve(ids):
            return client.post(path+f"/purchase/{new['id']}/approve",headers=headers,json={"pending_ids":ids})
        ids = [r["id"] for r in client.get(path+"/purchases",headers=headers).json()]
        assert approve(ids[:-1]).status_code == 409
        snapshot_id = approve(ids).json()["id"]
        assert approve(ids).json()["id"] == snapshot_id
        assert client.get(path+"/purchase/versions",headers=other).status_code == 403
        version, = client.get(path+"/purchase/versions",headers=member).json()
        assert version["author"] == "demo"
        stock_before = client.get(path+"/products",headers=headers).json()
        assert client.post(path+f"/purchase/{new['id']}/finish",headers=headers,json={"pending_ids":ids}).status_code == 200
        repeat_url = path+f"/purchase/{new['id']}/repeat/{snapshot_id}"
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(lambda _:client.post(repeat_url,headers=member).status_code,range(2))) == [200,409]
        copies = client.get(path+"/purchases",headers=headers).json()
        assert len(copies) == len(ids) and all(r["id"] not in ids and not r["meal_source"] for r in copies)
        assert client.get(path+"/products",headers=headers).json() == stock_before
        print(schema,"approved snapshot / concurrent repeat / stock unchanged OK",flush=True)
        if not settings.is_demo:
            with patch.object(settings, "commercial_access", True):
                account = dict(login="TrialMember", password=secrets.token_urlsafe(16))
                created_user = client.post("/api/auth/register", json=account).json()
                family = created_user["groups"][0]["id"]
                auth_header = {"Authorization": "Bearer " + created_user["token"]}
                dates = f"SELECT trial_start_at,trial_end_at FROM user_group WHERE id={family}"
                before = sql(dates).one()
                assert (before[1]-before[0]).total_seconds() == 168*3600
                assert client.post("/api/auth/login", json=account).status_code == 200
                assert sql(dates).one() == before
                family_path = f"/api/groups/{family}"
                def auto():
                    return client.post(family_path+"/catalog/receipt-preview",
                                       headers=auth_header, json={"text":"Рис 300 г"}).status_code
                assert auto() == 200
                sql(f"UPDATE user_group SET trial_start_at=now()-interval '168 hours', trial_end_at=now() WHERE id={family}")
                assert auto() == 403
                assert client.get(family_path+"/purchases",headers=auth_header).status_code == 200
                assert client.get(family_path+"/products",headers=auth_header).status_code == 200
                sql(f"UPDATE user_group SET paid_until=now()+interval '1 hour' WHERE id={family}")
                assert auto() == 200
                print("trial / repeated login / manual access / paid entitlement OK", flush=True)
        sql("""UPDATE "user" SET is_admin=true, admin_role='owner' WHERE login='second'""")
        check_admin(client, headers, other)
        print(schema, "meal calendar / stale edits / isolation OK", flush=True)
        print(schema, "purchase status / cancellation / stale request OK", flush=True)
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
