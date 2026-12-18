"""Fresh isolated team for browser checks. No external HTTP and no durable login artifacts."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

from r5_provision_team_browser import BACKEND, provision


def main(directory):
    provision(directory)
    sys.path.insert(0, str(BACKEND / "tests"))
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch
    from app.db.session import get_db, SessionLocal
    from app.main import app
    from app.services import commercial_track_subscriptions as tracks
    from test_r15_manifest import fixture, run, ENTRY
    from test_r12_radar import db_factory, due
    from test_commercial_r7_radar import ok

    def session():
        with SessionLocal() as db:
            yield db

    auth = json.loads((directory / "synthetic-access.json").read_text())
    accounts = auth["accounts"]
    ids = {"space": auth["space_id"], "admin": accounts["owner"]["user_id"], "editor":accounts["sa"]["user_id"]}
    with MonkeyPatch.context() as patch, TestClient(app) as client:
        patch.setitem(app.dependency_overrides, get_db, session)
        headers = {}
        for key, role in [("admin","owner"),("editor","sa")]:
            record = accounts[role]
            response = client.post("/api/commercial/auth/login",json={k:record[k] for k in ("username","password")})
            assert response.is_success
            headers[key] = {"Authorization":"Bearer "+response.json()["access_token"]}

        def req(actor, method, path, body=None):
            return client.request(method, path, headers=headers[actor], json=body)

        team = req, ids
        examples = [
            ("政务热线知识库升级", "智能坐席辅助与知识库平台建设", 15, ""),
            ("服务中心智能客服", "智能客服平台、知识库与应用开发", 49, ""),
            ("运营知识中台建设", "知识库软件开发与数据治理", 121, ""),
            ("数字档案一体化", "知识库软件与服务器", 22, "须整包响应，须提供原厂授权，不接受联合体投标。"),
            ("金融服务会话质检", "会话质检系统开发与部署", 75, "不接受联合体投标。"),
            ("知识库运行环境扩容", "服务器与系统集成", 95, ""),
            ("智慧图书资源", "知识库学术资源年度订阅", 70, ""),
            ("园区服务机器人", "智能客服与知识库系统开发", None, ""),
            ("政务服务工单分派", "业务系统开发，提供数据治理、接口对接与上线培训", 92, ""),
            ("公共数据底座", "多源数据归集与数据平台开发", 96, ""),
            ("会议室设备", "桌椅与音响", 72, ""),
        ]
        src, path, tid, urls, *_ = fixture(team, patch, count=len(examples), max_items=len(examples))
        second = ok(req("admin", "POST", path.removesuffix("/coverage-periods") + "/tracks", {
            "name": "客户服务与质检", "terms": ["智能客服", "会话质检", "坐席辅助"],
            "source_ids": [src["id"]], "idempotency_key": "quality",
        }))["id"]
        now = datetime.now(timezone(timedelta(hours=8)))

        def transport(url, config, remaining):
            if url == ENTRY:
                body = "<rss><channel>" + "".join(
                    f"<item><link>{u}</link></item>" for u in urls
                ) + "</channel></rss>"
            else:
                i = urls.index(url)
                title, subject, hours, rules = examples[i]
                heading = title + ("招标公告" if hours else "采购意向")
                text = [f"项目编号：SYN-{i + 1:03d}", "采购人：合成演示单位", "采购标的：" + subject]
                if hours:
                    end = now + timedelta(hours=hours)
                    text.append(f"投标截止时间：{end:%Y年%m月%d日 %H:%M}")
                if rules:
                    text.append(rules)
                body = f"<html><title>{heading}</title><article>" + "".join(
                    f"<p>{line}</p>" for line in text
                ) + "</article></html>"
            return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

        patch.setattr(tracks.intel, "http_read", transport)
        run(team, tid, "one")
        due(src, db_factory())
        run(team, second, "two")
        result = ok(req("admin", "GET", path.removesuffix("/coverage-periods")
                       + "/tracks?screen_track=" + tid + "&screen_track=" + second))
        assert len(result["rows"]) == len(examples) - 3, [(r["title"], r["queue"]) for r in result["rows"]]


if __name__ == "__main__":
    main(Path(sys.argv[1]))
