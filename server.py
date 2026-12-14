
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import json, os, secrets, hashlib, time

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "game.json"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "change-this-password")
SESSIONS = {}

def initial():
    return {
        "player": {
            "name": "无名道友", "realm": 0, "level": 1, "exp": 0,
            "spirit_stones": 10000, "jade": 100, "recharge_total": 0,
            "qi": 0, "qi_rate": 10, "power": 100, "hp": 1000,
            "max_hp": 1000, "invincible": False,
            "equipment": [], "inventory": [
                {"name":"聚气丹","type":"丹药","count":5},
                {"name":"下品灵石","type":"材料","count":20}
            ]
        },
        "logs": []
    }

def load():
    if not DATA.exists():
        save(initial())
    return json.loads(DATA.read_text(encoding="utf-8"))

def save(obj):
    DATA.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")

REALMS = ["炼气","筑基","金丹","元婴","化神","炼虚","合体","大乘","渡劫","真仙","金仙","仙君","仙尊"]

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE), **kwargs)

    def send_json(self, data, code=200):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        n = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(n) or b"{}")

    def admin_ok(self):
        token = self.headers.get("X-Admin-Token", "")
        return token in SESSIONS

    def do_GET(self):
        if self.path == "/api/state":
            self.send_json(load())
        elif self.path == "/api/realms":
            self.send_json({"realms": REALMS})
        else:
            super().do_GET()

    def do_POST(self):
        try:
            data = self.body()
            db = load()
            p = db["player"]
            if self.path == "/api/admin/login":
                if data.get("password") != ADMIN_PASSWORD:
                    return self.send_json({"error":"密码错误"}, 401)
                token = secrets.token_urlsafe(24)
                SESSIONS[token] = True
                return self.send_json({"token": token})
            if self.path.startswith("/api/admin/") and not self.admin_ok():
                return self.send_json({"error":"需要管理员登录"}, 401)

            if self.path == "/api/train":
                gain = max(1, int(p["qi_rate"]))
                p["qi"] += gain
                if p["qi"] >= 100:
                    p["qi"] -= 100
                    p["exp"] += 10
                    if p["exp"] >= p["level"] * 100:
                        p["exp"] = 0
                        p["level"] += 1
                        p["power"] += 25
                        p["max_hp"] += 100
                        p["hp"] = p["max_hp"]
                msg = f"吐纳修炼完成，获得{gain}点修为"
            elif self.path == "/api/battle":
                if p["invincible"]:
                    msg = "无敌模式生效，你轻松战胜了试炼妖兽！"
                    reward = 100 + p["level"] * 10
                elif p["power"] >= 100:
                    msg = "你战胜了试炼妖兽！"
                    reward = 50 + p["level"] * 5
                    p["hp"] = max(1, p["hp"] - 80)
                else:
                    msg = "你暂时不敌妖兽，继续修炼提升战力吧。"
                    reward = 0
                p["spirit_stones"] += reward
            elif self.path == "/api/use-item":
                name = data.get("name", "")
                item = next((x for x in p["inventory"] if x["name"] == name and x["count"] > 0), None)
                if not item:
                    return self.send_json({"error":"道具数量不足"}, 400)
                item["count"] -= 1
                if name == "聚气丹":
                    p["qi"] += 50
                elif name == "回春丹":
                    p["hp"] = min(p["max_hp"], p["hp"] + 300)
                msg = f"使用了{name}"
            elif self.path == "/api/admin/grant":
                kind, amount = data.get("kind"), int(data.get("amount", 0))
                if amount < 0 or amount > 10**12:
                    return self.send_json({"error":"数量超出允许范围"}, 400)
                if kind == "jade": p["jade"] += amount
                elif kind == "stones": p["spirit_stones"] += amount
                elif kind == "recharge": p["recharge_total"] += amount; p["jade"] += amount
                elif kind == "item":
                    name = (data.get("name") or "自定义道具")[:40]
                    item = next((x for x in p["inventory"] if x["name"] == name), None)
                    if item: item["count"] += amount
                    else: p["inventory"].append({"name":name,"type":data.get("item_type","道具"),"count":amount})
                elif kind == "equipment":
                    p["equipment"].append({"name":(data.get("name") or "自定义法宝")[:40],"power":max(1,min(amount,100000000))})
                else: return self.send_json({"error":"未知发放类型"}, 400)
                msg = "后台发放成功"
            elif self.path == "/api/admin/modify":
                for key, val in data.items():
                    if key in ("name", "level", "realm", "power", "hp", "max_hp", "qi_rate", "jade", "spirit_stones"):
                        if key == "name": p[key] = str(val)[:20]
                        else: p[key] = max(0, min(int(val), 10**12))
                p["hp"] = min(p["hp"], p["max_hp"])
                msg = "角色属性已修改"
            elif self.path == "/api/admin/max":
                p.update({"realm":len(REALMS)-1,"level":999,"exp":0,"power":999999999,
                          "max_hp":999999999,"hp":999999999,"qi_rate":999999,"jade":999999999,
                          "spirit_stones":999999999,"qi":0})
                msg = "已一键满级"
            elif self.path == "/api/admin/invincible":
                p["invincible"] = bool(data.get("enabled"))
                msg = "无敌模式已" + ("开启" if p["invincible"] else "关闭")
            elif self.path == "/api/admin/reset":
                db = initial(); p = db["player"]; msg = "角色数据已重置"
            else:
                return self.send_json({"error":"未知接口"}, 404)

            db["logs"].insert(0, {"time":time.strftime("%Y-%m-%d %H:%M:%S"),"message":msg})
            db["logs"] = db["logs"][:100]
            save(db)
            self.send_json({"ok":True,"message":msg,"state":db})
        except Exception as e:
            self.send_json({"error":str(e)}, 400)

if __name__ == "__main__":
    print("太古仙途运行中：http://127.0.0.1:8000")
    print("首次管理员密码：change-this-password（请设置 ADMIN_PASSWORD 环境变量修改）")
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
