"""MCP stdio server tối giản (không cần thư viện). Usage: server.py <mode: raw|table|task> <db_path> <log_path>"""
import json, sqlite3, sys

MODE, DB, LOG = sys.argv[1], sys.argv[2], sys.argv[3]
db = sqlite3.connect(DB); db.row_factory = sqlite3.Row
rows = lambda cur: [dict(x) for x in cur.fetchall()]
S = lambda props, req=(): {"type": "object", "properties": props, "required": list(req)}
INT, STR, OBJ = {"type": "integer"}, {"type": "string"}, {"type": "object"}

# ---------- A: expose nguyên DB ----------
def run_sql(a):
    cur = db.execute(a["query"]); db.commit()
    return rows(cur) if cur.description else {"rows_affected": cur.rowcount}
RAW = {"run_sql": ("Run any SQL on the shop SQLite DB. Tables: users(id,name,email,phone,created_at), "
                   "addresses(id,user_id,city,street,is_default,note), carts(id,user_id,product,qty,price,status).",
                   S({"query": STR}, ["query"]), run_sql)}

# ---------- B: CRUD cho từng bảng ----------
COLS = {"users": "id,name,email,phone,created_at", "addresses": "id,user_id,city,street,is_default,note",
        "carts": "id,user_id,product,qty,price,status"}
def mk_crud(t):
    def select(a):
        f = a.get("filters") or {}
        w = " AND ".join(f"{k}=?" for k in f if k in COLS[t].split(","))
        q = f"SELECT * FROM {t}" + (f" WHERE {w}" if w else "") + " LIMIT ? OFFSET ?"
        return rows(db.execute(q, [*f.values(), min(a.get("limit", 50), 100), a.get("offset", 0)]))
    def insert(a):
        d = a["data"]; cur = db.execute(f"INSERT INTO {t}({','.join(d)}) VALUES({','.join('?'*len(d))})", list(d.values())); db.commit()
        return {"id": cur.lastrowid}
    def update(a):
        d = a["data"]; cur = db.execute(f"UPDATE {t} SET {','.join(k+'=?' for k in d)} WHERE id=?", [*d.values(), a["id"]]); db.commit()
        return {"rows_affected": cur.rowcount}
    def delete(a):
        cur = db.execute(f"DELETE FROM {t} WHERE id=?", [a["id"]]); db.commit(); return {"rows_affected": cur.rowcount}
    c = COLS[t]
    return {f"{t}_select": (f"Select rows from {t}({c}). filters = exact-match column:value. Max 100 rows/page.",
                            S({"filters": OBJ, "limit": INT, "offset": INT}), select),
            f"{t}_insert": (f"Insert a row into {t}({c}).", S({"data": OBJ}, ["data"]), insert),
            f"{t}_update": (f"Update row of {t} by id.", S({"id": INT, "data": OBJ}, ["id", "data"]), update),
            f"{t}_delete": (f"Delete row of {t} by id.", S({"id": INT}, ["id"]), delete)}
TABLE = {k: v for t in COLS for k, v in mk_crud(t).items()}

# ---------- C: tool theo nghiệp vụ (server tự query, AI chỉ điền field) ----------
def find_customer(a):
    q = a.get("query", "")
    return rows(db.execute("SELECT id,name,email FROM users WHERE name LIKE ? OR email=? OR phone=? LIMIT 10", (f"%{q}%", q, q)))
def customer_profile(a):
    u = db.execute("SELECT id,name,email,phone FROM users WHERE id=?", (a["user_id"],)).fetchone()
    if not u: return {"error": "not found"}
    u = dict(u); u["phone"] = u["phone"][:3] + "*****" + u["phone"][-2:]   # data minimization
    addr = rows(db.execute("SELECT city,street,is_default FROM addresses WHERE user_id=?", (a["user_id"],)))  # note KHÔNG trả ra
    cart = rows(db.execute("SELECT product,qty,price FROM carts WHERE user_id=? AND status='active'", (a["user_id"],)))
    return {"user": u, "addresses": addr, "active_cart": cart, "active_cart_total": sum(i["qty"]*i["price"] for i in cart)}
def customers_by_city(a):
    q = """SELECT u.id,u.name,u.email,
             COALESCE((SELECT SUM(qty*price) FROM carts c WHERE c.user_id=u.id AND c.status='active'),0) AS active_cart_total
           FROM users u JOIN addresses ad ON ad.user_id=u.id AND ad.is_default=1 WHERE ad.city=?"""
    r = rows(db.execute(q, (a["city"],)))
    if a.get("only_with_active_cart"): r = [x for x in r if x["active_cart_total"] > 0]
    return {"count": len(r), "customers": r[:20], "truncated": len(r) > 20}
TASK = {"find_customer": ("Find customers by (partial) name, exact email or phone.", S({"query": STR}, ["query"]), find_customer),
        "get_customer_profile": ("Customer info + addresses + active cart items and total (VND).", S({"user_id": INT}, ["user_id"]), customer_profile),
        "customers_by_city": ("List customers whose DEFAULT address is in a city, with active cart totals. "
                              "City values: Hà Nội, TP.HCM, Đà Nẵng, Cần Thơ, Hải Phòng.",
                              S({"city": STR, "only_with_active_cart": {"type": "boolean"}}, ["city"]), customers_by_city)}

# ---------- D: code mode (paper 2611.19123): AI viết Python gọi stub CRUD từng bảng, chỉ stdout quay về ----------
import io, contextlib
SHAPES = {"users": "id:int, name:str, email:str, phone:str, created_at:str",
          "addresses": "id:int, user_id:int, city:str, street:str, is_default:0|1, note:str",
          "carts": "id:int, user_id:int, product:str, qty:int, price:int (VND), status:'active'|'checked_out'"}
def stub_doc(shape):
    out = []
    for t in COLS:
        if shape:
            out += [f"{t}_select(filters: dict|None=None, limit:int=50, offset:int=0) -> list[dict{{{SHAPES[t]}}}]  # exact-match filters, max 100 rows per call",
                    f"{t}_insert(data: dict) -> {{'id': int}}", f"{t}_update(id: int, data: dict) -> {{'rows_affected': int}}",
                    f"{t}_delete(id: int) -> {{'rows_affected': int}}"]
        else:
            out += [f"{t}_select(filters, limit, offset)", f"{t}_insert(data)", f"{t}_update(id, data)", f"{t}_delete(id)"]
    return "\n".join(out)
SAFE_BUILTINS = {k: __builtins__.__dict__[k] if hasattr(__builtins__, "__dict__") else __builtins__[k] for k in
    "len sum sorted min max range print dict list set tuple str int float round enumerate zip any all isinstance abs map filter bool Exception ValueError KeyError".split()}
def run_code(a):
    env = {"__builtins__": SAFE_BUILTINS}
    for name, (_, schema, fn) in TABLE.items():
        params = list(schema["properties"])
        env[name] = (lambda fn, params: lambda *args, **kw: fn({**dict(zip(params, args)), **{k: v for k, v in kw.items() if v is not None}}))(fn, params)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(a["code"], env)
    out = buf.getvalue()
    return out[:20000] + ("\n...[truncated]" if len(out) > 20000 else "")
def mk_code(shape):
    return {"run_code": ("Execute Python code against the shop DB. Only what you print() is returned to you. No imports. "
                         "Available functions:\n" + stub_doc(shape), S({"code": STR}, ["code"]), run_code)}

TOOLS = {"raw": RAW, "table": TABLE, "task": TASK, "code": mk_code(True), "code_noshape": mk_code(False)}[MODE]

def log(e):
    with open(LOG, "a") as f: f.write(json.dumps(e, ensure_ascii=False) + "\n")

for line in sys.stdin:
    m = json.loads(line); mid, meth = m.get("id"), m.get("method")
    if mid is None: continue  # notification
    if meth == "initialize":
        res = {"protocolVersion": m["params"].get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "shopdb", "version": "1"}}
    elif meth == "tools/list":
        res = {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (d, s, _) in TOOLS.items()]}
    elif meth == "tools/call":
        n, a = m["params"]["name"], m["params"].get("arguments", {})
        try:
            r = TOOLS[n][2](a); out = r if isinstance(r, str) else json.dumps(r, ensure_ascii=False, default=str); err = False
        except Exception as ex:
            out, err = f"Error: {ex}", True
        log({"tool": n, "args": a, "resp_chars": len(out), "error": err, "resp": out})
        res = {"content": [{"type": "text", "text": out}], "isError": err}
    else:
        res = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}, ensure_ascii=False) + "\n"); sys.stdout.flush()
