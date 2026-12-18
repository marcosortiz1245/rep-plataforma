"""REP Academy, served alongside the public portal by the Render web runtime."""
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import smtplib
import sqlite3
import ssl
import threading
import time
from email.message import EmailMessage
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field

HERE = Path(__file__).parent
ROOT = HERE.parent
MODE = os.getenv("REP_ACADEMY_MODE", "preview")
PREVIEW = MODE == "preview"
QA_PILOT = os.getenv("REP_ACADEMY_QA_PILOT") == "1"
PILOT_PROGRAMS = frozenset({"ehep", "esquemas-2026"})
MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
ORIGIN = (os.getenv("REP_ACADEMY_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/")
DB = Path(os.getenv("REP_ACADEMY_DB", str(HERE / "preview.sqlite")))
ADMIN = os.getenv("REP_ACADEMY_ADMIN", "")
ADMIN_SECRET = os.getenv("REP_ACADEMY_ADMIN_SECRET", "")
SMTP_HOST = os.getenv("REP_ACADEMY_SMTP_HOST", "")
SMTP_FROM = os.getenv("REP_ACADEMY_SMTP_FROM", "")
MAX_IMAGE = 3 * 1024 * 1024
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
Image.MAX_IMAGE_PIXELS = 16_000_000
auth = HTTPBasic(auto_error=False)
seed = json.JSONDecoder().raw_decode((ROOT / "index.html").read_text().split("const REP_SEED=", 1)[1])[0]
BASE = {item["id"]: (group, item) for group in ("events", "courses") for item in seed[group]}
limits = {}
limits_lock = threading.Lock()


@contextmanager
def database(write=False):
    connection = sqlite3.connect(DB, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        connection.commit()
    finally:
        connection.close()


@asynccontextmanager
async def lifespan(_app):
    if MODE not in {"preview", "production"}:
        raise RuntimeError("Modo de Academy inválido")
    if QA_PILOT and not PREVIEW:
        raise RuntimeError("El piloto de Academy requiere el modo de prueba")
    if PREVIEW and ADMIN and not ADMIN.lower().endswith(".test"):
        raise RuntimeError("El administrador de prueba debe usar un correo .test")
    if not PREVIEW:
        mounted = next((p for p in DB.resolve().parents if p != Path("/") and p.is_mount()), None)
        if not (checked_url(ORIGIN) and mounted and len(ADMIN_SECRET) >= 32 and ADMIN and SMTP_HOST and SMTP_FROM):
            raise RuntimeError("Academy requiere origen HTTPS, volumen persistente, administrador y SMTP")
    os.umask(0o077)
    with sqlite3.connect(DB) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript((HERE / "schema.sql").read_text())
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, next_handler):
    path = request.url.path
    if request.method not in {"GET", "HEAD"}:
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or int(size) > MAX_IMAGE + 65536:
            return Response(status_code=413)
        expected = ORIGIN or f"{request.url.scheme}://{request.url.netloc}"
        supplied = request.headers.get("origin")
        if (supplied and supplied != expected) or request.headers.get("x-rep-academy") != "1":
            return Response(status_code=403)
    result = await next_handler(request)
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["Referrer-Policy"] = "no-referrer"
    result.headers["X-Frame-Options"] = "DENY"
    if path.startswith(("/api/", "/academy/")):
        result.headers["Cache-Control"] = "no-store"
        result.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "img-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
    return result


def fail(status, message):
    raise HTTPException(status, message)


def admin(request: Request, credentials: HTTPBasicCredentials | None = Depends(auth)):
    if credentials and ADMIN and len(ADMIN_SECRET) >= 32:
        username = secrets.compare_digest(credentials.username.encode(), ADMIN.encode())
        password = secrets.compare_digest(credentials.password.encode(), ADMIN_SECRET.encode())
        if username and password:
            return ADMIN
    if credentials:
        limit(request, "admin_login", 12)
    raise HTTPException(401, "Acceso administrativo requerido", headers={"WWW-Authenticate": 'Basic realm="REP Academy"'})


def limit(request, action, maximum):
    key = (action, request.client.host if request.client else "")
    now = time.monotonic()
    with limits_lock:
        if len(limits) > 1024:
            old = [k for k, (_, start) in limits.items() if now - start >= 900]
            for stale in old:
                del limits[stale]
        if key not in limits and len(limits) >= 4096:
            fail(429, "Inténtalo más tarde.")
        count, start = limits.get(key, (0, now))
        if now - start >= 900:
            count, start = 0, now
        if count >= maximum:
            fail(429, "Inténtalo más tarde.")
        limits[key] = count + 1, start


def checked_url(value, hosts=()):
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and url.hostname and not url.username and not url.password
                and not url.port and not re.search(r"[\s\\]", value)
                and (not hosts or url.hostname in hosts))
    except ValueError:
        return False


def image_data(raw):
    if len(raw) > MAX_IMAGE:
        fail(413, "La imagen supera 3 MB.")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                fail(422, "La resolución de la imagen es demasiado alta.")
            clean = ImageOps.exif_transpose(image).convert("RGB")
            clean.thumbnail((1800, 1800))
            output = BytesIO()
            clean.save(output, "JPEG", quality=90)
            return output.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        fail(422, "Usa una imagen JPEG, PNG o WebP válida.")


def product(db, key):
    group, original = BASE.get(key, ("events", {}))
    row = db.execute("SELECT public FROM products WHERE id=?", (key,)).fetchone()
    changes = json.loads(row["public"]) if row else {}
    return {"group": group, "active": True, "accepting": True, **original, **changes} if original or changes else None


def enrollment_open(item):
    if not item or not item["active"] or not item["accepting"] or item.get("registrationUrl"):
        return False
    today = datetime.now(ZoneInfo("America/Guayaquil")).date().isoformat()
    return not item.get("endDate") or today <= item["endDate"] or item.get("recordingsAvailable") is True


def can_register(key, item):
    return (not QA_PILOT or key in PILOT_PROGRAMS) and enrollment_open(item)


def cents(value):
    if value is None:
        return None
    if not value.is_finite() or value < 0 or value > 100_000 or value != value.quantize(Decimal("0.01")):
        fail(422, "Indica un importe válido con hasta dos decimales.")
    return int(value * 100)


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Registration(Input):
    product: str = Field(max_length=64)
    name: str = Field(min_length=3, max_length=100)
    email: str = Field(max_length=254)
    modality: str = Field(min_length=1, max_length=80)
    tariff: str = Field(pattern="^(general|member)$")
    privacy: bool


class Profile(Input):
    name: str = Field(min_length=3, max_length=100)
    email: str = Field(max_length=254)
    privacy: bool


class ProfileActivation(Input):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class Product(Input):
    group: str = Field(pattern="^(events|courses)$")
    title: str = Field(min_length=3, max_length=180)
    kind: str = Field(min_length=2, max_length=50)
    description: str = Field(min_length=4, max_length=1200)
    date: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    endDate: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    dates: str = Field(default="", max_length=150)
    schedule: str = Field(default="", max_length=150)
    duration: str = Field(default="", max_length=100)
    academicHours: str = Field(default="", max_length=100)
    teachers: str = Field(default="", max_length=600)
    program: str = Field(default="", max_length=2800)
    modality: str = Field(default="", max_length=80)
    certificateValue: str = Field(default="", max_length=180)
    promotion: str = Field(default="", max_length=180)
    generalPrice: Decimal | None = None
    preferredPrice: Decimal | None = None
    options: list[str] | None = Field(default=None, max_length=12)
    registrationUrl: str = Field(default="", max_length=400)
    video: str = Field(default="", max_length=400)
    classroom: str = Field(default="", max_length=400)
    active: bool = True
    accepting: bool = True
    recordingsAvailable: bool = False


class Review(Input):
    action: str = Field(pattern="^(quote|monthly_quote|enroll|access|complete|certificate|cancel)$")
    amount: Decimal | None = None
    instructions: str = Field(default="", max_length=1200)
    membership_verified: bool = False
    evidence: str = Field(default="", max_length=300)
    periods: list[str] = Field(default_factory=list, max_length=24)


class ReceiptReview(Input):
    approved: bool
    bank_reference: str = Field(default="", max_length=80)
    amount: Decimal | None = None
    evidence: str = Field(min_length=3, max_length=300)


def audit(db, subject, actor, action, details=""):
    db.execute("INSERT INTO audit(subject,actor,action,details) VALUES (?,?,?,?)", (subject, actor, action, details))


def queue(db, record, kind, body):
    job = secrets.token_hex(16)
    db.execute("INSERT INTO mail(id,registration,kind,body) VALUES (?,?,?,?)", (job, record, kind, body))
    return job


def deliver(job):
    if PREVIEW:
        return
    with database(True) as db:
        row = db.execute(
            "SELECT m.*, r.email FROM mail m JOIN registrations r ON r.id=m.registration WHERE m.id=? AND m.state='queued'",
            (job,),
        ).fetchone()
        if not row:
            return
        db.execute("UPDATE mail SET state='sending' WHERE id=?", (job,))
    message = EmailMessage()
    message["From"] = SMTP_FROM
    message["To"] = row["email"]
    message["Subject"] = {"verify": "Verifica tu correo en REP Academy", "welcome": "Bienvenida a REP Academy", "quote": "Instrucciones de REP Academy"}[row["kind"]]
    message["Message-ID"] = f"<{job}@{urlsplit(ORIGIN).hostname}>"
    message.set_content(row["body"])
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, int(os.getenv("REP_ACADEMY_SMTP_PORT", "465")), timeout=15, context=ssl.create_default_context()) as smtp:
            if os.getenv("REP_ACADEMY_SMTP_USER"):
                smtp.login(os.environ["REP_ACADEMY_SMTP_USER"], os.environ["REP_ACADEMY_SMTP_SECRET"])
            smtp.send_message(message)
        state = "accepted"
    except (OSError, smtplib.SMTPException, KeyError):
        state = "review"
    with database(True) as db:
        db.execute("UPDATE mail SET state=?, body=CASE WHEN ?='accepted' THEN '' ELSE body END WHERE id=?", (state, state, job))


def authorized_registration(db, request):
    header = request.headers.get("authorization", "")
    if not header and QA_PILOT:
        profile = current_profile(db, request)
        record = request.headers.get("x-rep-registration", "")
        if profile and re.fullmatch(r"[a-f0-9]{20}", record):
            row = db.execute("SELECT * FROM registrations WHERE id=? AND email=? AND verified=1",
                             (record, profile["email"])).fetchone()
            if row:
                return row
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        fail(401, "Abre el enlace privado de seguimiento.")
    row = db.execute("SELECT * FROM registrations WHERE token_hash=?", (sha256(token.encode()).hexdigest(),)).fetchone()
    if not row:
        fail(401, "Enlace de seguimiento inválido.")
    return row


def current_profile(db, request):
    token = request.cookies.get("rep_academy_profile", "")
    if QA_PILOT and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return db.execute("SELECT name,email FROM profiles WHERE session_hash=? AND session_expires>?",
                          (sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
    return None


def paid(db, record):
    return db.execute("SELECT coalesce(sum(amount),0) FROM receipts WHERE registration=? AND state='verified'", (record,)).fetchone()[0]


def is_monthly(record):
    return record["product"] == "esquemas-2026" and record["modality"] == "Mensualidad"


def monthly_periods(db, record):
    return db.execute(
        """SELECT p.period, p.receipt, r.state FROM monthly_periods p
           LEFT JOIN receipts r ON r.id=p.receipt
           WHERE p.registration=? ORDER BY p.period""",
        (record,),
    ).fetchall()


def payment_open(record):
    return bool(record["verified"]) and (
        record["state"] == "quoted"
        or (is_monthly(record) and record["state"] in {"enrolled", "access"})
    )


def approve_periods(db, row, item, periods):
    if not is_monthly(row):
        if periods:
            fail(422, "Los meses solo corresponden a la modalidad mensual de Esquemas.")
        return
    original = BASE[row["product"]][1]
    first = item["startDate"][:7]
    last = (item.get("endDate") or original["endDate"])[:7]
    if not periods or any(not MONTH.fullmatch(p) or not first <= p <= last for p in periods):
        fail(422, "Indica los meses de la edición en formato AAAA-MM.")
    existing = {entry["period"] for entry in monthly_periods(db, row["id"])}
    if len(set(periods)) != len(periods) or existing.intersection(periods):
        fail(409, "Ya se aprobó alguno de los meses indicados.")
    db.executemany("INSERT INTO monthly_periods(registration,period) VALUES (?,?)",
                   ((row["id"], period) for period in sorted(periods)))


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html")


@app.get("/robots.txt")
def robots():
    return FileResponse(ROOT / "robots.txt")


@app.get("/sitemap.xml")
def sitemap():
    return FileResponse(ROOT / "sitemap.xml")


@app.get("/healthz")
def health():
    with database() as db:
        db.execute("SELECT count(*) FROM products").fetchone()
    return {"status": "ok", "preview": PREVIEW, "payments_enabled": False}


@app.get("/academy/inscripcion")
@app.get("/academy/seguimiento")
@app.get("/academy/perfil")
def enrollment_page():
    return FileResponse(HERE / "enrollment.html")


@app.get("/academy/admin")
def admin_page(_actor=Depends(admin)):
    return FileResponse(HERE / "admin.html")


@app.get("/academy/{asset}")
def assets(asset: str):
    if asset not in {"academy.css", "enrollment.js", "admin.js", "favicon.webp"}:
        fail(404, "Recurso no encontrado.")
    return FileResponse(HERE / asset)


@app.get("/api/academy/catalog")
def catalog():
    with database() as db:
        rows = db.execute("SELECT id,public,image IS NOT NULL AS cover FROM products ORDER BY id")
        changes = [{"id": row["id"], **json.loads(row["public"]), **({"cover": f"/api/academy/cover/{row['id']}"} if row["cover"] else {})} for row in rows]
    public = [item if item.get("active") else {"id": item["id"], "active": False} for item in changes]
    return {"preview": PREVIEW, "changes": public,
            "pilot_programs": sorted(PILOT_PROGRAMS) if QA_PILOT else None}


@app.get("/api/academy/cover/{key}")
def cover(key: str):
    with database() as db:
        row = db.execute("SELECT image FROM products WHERE id=?", (key,)).fetchone()
        if not row or not row[0] or not product(db, key)["active"]:
            fail(404, "Imagen no disponible.")
        return Response(row[0], media_type="image/jpeg")


@app.get("/api/academy/offer/{key}")
def offer(key: str):
    with database() as db:
        item = product(db, key)
        if not can_register(key, item):
            fail(404, "Este formulario no está habilitado.")
        return {"title": item["title"], "modalities": modalities(item), "preview": PREVIEW, "profile_required": QA_PILOT,
                "general": item.get("generalPrice"), "member": item.get("preferredPrice"),
                "terms": item.get("value", "")}


def modalities(item):
    if item.get("options"):
        return item["options"]
    if item.get("modality"):
        return [item["modality"]]
    return ["Acceso asincrónico"] if item["group"] == "courses" else ["Participación individual"]


@app.get("/api/academy/profile")
def profile_status(request: Request):
    if not QA_PILOT:
        fail(404, "Perfil no disponible.")
    with database() as db:
        profile = current_profile(db, request)
        if not profile:
            return {"profile": None, "registrations": []}
        registrations = db.execute(
            "SELECT id,title,state FROM registrations WHERE email=? AND verified=1 ORDER BY created_at DESC",
            (profile["email"],),
        ).fetchall()
        return {"profile": dict(profile), "registrations": [dict(row) for row in registrations]}


@app.post("/api/academy/profile", status_code=202)
def create_profile(form: Profile, request: Request):
    if not QA_PILOT:
        fail(404, "Perfil no disponible.")
    limit(request, "profile", 18)
    email = form.email.lower()
    if not form.privacy or not EMAIL.fullmatch(email) or not email.isascii() or not email.endswith(".test"):
        fail(422, "Usa un correo ficticio .test y acepta el tratamiento de datos.")
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with database(True) as db:
        result = db.execute(
            """INSERT INTO profiles(email,name,activation_hash,activation_expires) VALUES (?,?,?,?)
               ON CONFLICT(email) DO UPDATE SET name=excluded.name, activation_hash=excluded.activation_hash,
               activation_expires=excluded.activation_expires
               WHERE profiles.session_hash IS NULL AND profiles.activation_expires<=?""",
            (email, form.name, sha256(token.encode()).hexdigest(), now + 900, now),
        )
    return {"activation": token if result.rowcount else None}


@app.post("/api/academy/profile/activation")
def activate_profile(form: ProfileActivation, request: Request, response: Response):
    if not QA_PILOT:
        fail(404, "Perfil no disponible.")
    limit(request, "profile_activation", 30)
    token = secrets.token_urlsafe(32)
    recovery = secrets.token_urlsafe(32)
    token_hash = sha256(token.encode()).hexdigest()
    supplied = sha256(form.token.encode()).hexdigest()
    now = int(time.time())
    duration = 7 * 86400
    with database(True) as db:
        result = db.execute(
            """UPDATE profiles SET activation_hash=NULL,recovery_hash=?,session_hash=?,session_expires=?
               WHERE activation_hash=? AND activation_expires>?""",
            (sha256(recovery.encode()).hexdigest(), token_hash, now + duration, supplied, now),
        )
        if not result.rowcount:
            result = db.execute("UPDATE profiles SET session_hash=?,session_expires=? WHERE recovery_hash=?",
                                (token_hash, now + duration, supplied))
            if not result.rowcount:
                fail(401, "El enlace privado no es válido o la activación ya se usó.")
            recovery = None
    response.set_cookie("rep_academy_profile", token, max_age=duration, httponly=True,
                        secure=request.url.scheme == "https" or ORIGIN.startswith("https://"), samesite="strict")
    return {"active": True, "recovery": recovery}


@app.post("/api/academy/profile/logout")
def logout_profile(request: Request, response: Response):
    if not QA_PILOT:
        fail(404, "Perfil no disponible.")
    token = request.cookies.get("rep_academy_profile", "")
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        with database(True) as db:
            db.execute("UPDATE profiles SET session_expires=0 WHERE session_hash=?",
                       (sha256(token.encode()).hexdigest(),))
    response.delete_cookie("rep_academy_profile")
    return {"active": False}


@app.post("/api/academy/registrations", status_code=202)
def register(form: Registration, request: Request, tasks: BackgroundTasks):
    limit(request, "register", 18)
    email = form.email.lower()
    if not form.privacy or not EMAIL.fullmatch(email) or not email.isascii():
        fail(422, "Revisa el correo y acepta el tratamiento de datos.")
    if PREVIEW and not email.endswith(".test"):
        fail(422, "En esta vista de prueba usa un correo ficticio terminado en .test.")
    token = secrets.token_urlsafe(32)
    record = secrets.token_hex(10)
    with database(True) as db:
        profile = current_profile(db, request)
        if QA_PILOT and (not profile or email != profile["email"]):
            fail(401, "Activa tu perfil REP para solicitar un cupo.")
        item = product(db, form.product)
        if not can_register(form.product, item) or form.modality not in modalities(item):
            fail(422, "La capacitación o modalidad seleccionada ya no está habilitada.")
        existing = db.execute("SELECT id,verified FROM registrations WHERE product=? AND email=?", (form.product, email)).fetchone()
        if existing:
            if profile and not existing["verified"]:
                db.execute("UPDATE registrations SET verified=1 WHERE id=?", (existing["id"],))
                audit(db, existing["id"], "participant", "profile_verified")
            return {"preview": PREVIEW, "tracking": f"/academy/seguimiento?solicitud={existing['id']}" if profile else None}
        db.execute(
            "INSERT INTO registrations(id,product,title,name,email,modality,tariff,token_hash,verified) VALUES (?,?,?,?,?,?,?,?,?)",
            (record, form.product, item["title"], profile["name"] if profile else form.name, email,
             form.modality, form.tariff, sha256(token.encode()).hexdigest(), bool(profile)),
        )
        audit(db, record, "participant", "received")
        if profile:
            audit(db, record, "participant", "profile_verified")
            return {"preview": True, "tracking": f"/academy/seguimiento?solicitud={record}"}
        link = f"/academy/seguimiento#{token}"
        job = queue(db, record, "verify", f"Verifica tu correo y consulta tu solicitud privada:\n{ORIGIN}{link}")
    tasks.add_task(deliver, job)
    return {"preview": PREVIEW, "tracking": link if PREVIEW else None}


@app.post("/api/academy/verification")
def verify(request: Request):
    with database(True) as db:
        row = authorized_registration(db, request)
        if not row["verified"]:
            db.execute("UPDATE registrations SET verified=1 WHERE id=?", (row["id"],))
            audit(db, row["id"], "participant", "email_verified")
    return {"verified": True}


@app.get("/api/academy/registration")
def status(request: Request):
    with database() as db:
        row = authorized_registration(db, request)
        fields = ("id", "title", "state", "amount", "verified", "instructions", "certificate")
        payload = {key: row[key] for key in fields}
        payload["paid"] = paid(db, row["id"])
        periods = monthly_periods(db, row["id"]) if is_monthly(row) else []
        payload["periods"] = [{"period": r["period"], "state": r["state"]} for r in periods]
        pending = db.execute("SELECT 1 FROM receipts WHERE registration=? AND state='pending'", (row["id"],)).fetchone()
        single = row["product"] == "ehep" or bool(periods)
        payload["can_upload"] = payment_open(row) and (row["amount"] or 0) > payload["paid"] and not (single and pending)
        payload["full_receipt"] = single
        payload["classroom"] = row["classroom"] if row["state"] in {"access", "complete", "certificate"} else ""
        payload["receipts"] = [dict(r) for r in db.execute(
            "SELECT reference,state,amount FROM receipts WHERE registration=? ORDER BY id DESC", (row["id"],)
        )]
        return payload


@app.post("/api/academy/receipt", status_code=201)
async def receipt(request: Request):
    limit(request, "receipt", 30)
    with database() as db:
        authorized_registration(db, request)
    async with request.form(max_files=1, max_fields=2) as form:
        upload = form.get("file")
        if not callable(getattr(upload, "read", None)):
            fail(422, "Adjunta el comprobante.")
        raw = await upload.read(MAX_IMAGE + 1)
        reference = str(form.get("reference", "")).strip().upper()
        try:
            amount = cents(Decimal(str(form.get("amount", ""))))
        except ArithmeticError:
            fail(422, "Indica el importe pagado.")
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{3,63}", reference) or amount is None or amount <= 0:
        fail(422, "Indica una referencia y un importe válidos.")
    image = image_data(raw)
    with database(True) as db:
        row = authorized_registration(db, request)
        balance = (row["amount"] or 0) - paid(db, row["id"])
        if not payment_open(row) or amount > balance:
            fail(409, "El comprobante excede el saldo o tu solicitud aún no admite pagos.")
        periods = monthly_periods(db, row["id"]) if is_monthly(row) else []
        if row["product"] == "ehep" or periods:
            if amount != balance:
                fail(422, "El comprobante debe cubrir el total del abono autorizado.")
            pending = db.execute("SELECT 1 FROM receipts WHERE registration=? AND state='pending'", (row["id"],)).fetchone()
            if pending:
                fail(409, "REP ya tiene un comprobante pendiente para este abono.")
        try:
            cursor = db.execute("INSERT INTO receipts(registration,reference,fingerprint,image,amount) VALUES (?,?,?,?,?)",
                                (row["id"], reference, sha256(image).hexdigest(), image, amount))
        except sqlite3.IntegrityError:
            fail(409, "La referencia o imagen ya está registrada.")
        if periods:
            db.execute("UPDATE monthly_periods SET receipt=? WHERE registration=? AND receipt IS NULL",
                       (cursor.lastrowid, row["id"]))
        audit(db, row["id"], "participant", "receipt_received", reference)
    return {"state": "pending"}


@app.get("/api/academy/admin")
def dashboard(q: str = "", _actor=Depends(admin)):
    search = "%"+q.strip()[:120].lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")+"%"
    with database() as db:
        keys = set(BASE) | {r[0] for r in db.execute("SELECT id FROM products")}
        products = [product(db, key) for key in sorted(keys)]
        rows = db.execute("""
            SELECT product, max(title) title, count(*) registrations,
                   sum(CASE WHEN state IN ('enrolled','access','complete','certificate') THEN 1 ELSE 0 END) enrolled,
                   sum(coalesce((SELECT sum(amount) FROM receipts WHERE registration=r.id AND state='verified'),0)) sales
              FROM registrations r GROUP BY product ORDER BY title
        """)
        report = [dict(row) for row in rows]
        registrations = [dict(row) for row in db.execute("""
            SELECT id,title,name,email,modality,tariff,state,amount,verified,certificate,
                   (SELECT coalesce(sum(amount),0) FROM receipts WHERE registration=r.id AND state='verified') paid
              FROM registrations r
             WHERE lower(title || ' ' || name || ' ' || email || ' ' || id) LIKE ? ESCAPE '!'
             ORDER BY created_at DESC, id DESC LIMIT 200
        """, (search,))]
        return {"products": [{k: v for k, v in item.items() if k in Product.model_fields or k == "id"} for item in products],
                "report": report, "registrations": registrations, "preview": PREVIEW}


@app.get("/api/academy/admin/registration/{record}")
def admin_registration(record: str, _actor=Depends(admin)):
    with database() as db:
        row = db.execute("SELECT id,title,product,modality,state,amount,verified,instructions FROM registrations WHERE id=?", (record,)).fetchone()
        if not row:
            fail(404, "Solicitud no encontrada.")
        return {
            "registration": dict(row),
            "periods": [dict(p) for p in monthly_periods(db, record)] if is_monthly(row) else [],
            "receipts": [dict(r) for r in db.execute("SELECT id,reference,amount,state,bank_reference FROM receipts WHERE registration=? ORDER BY id DESC", (record,))],
            "mail": [dict(r) for r in db.execute("SELECT id,kind,state,created_at FROM mail WHERE registration=?", (record,))],
            "audit": [dict(r) for r in db.execute("SELECT actor,action,details,created_at FROM audit WHERE subject=? ORDER BY id DESC", (record,))],
        }


@app.get("/api/academy/admin/product/{key}")
def admin_product(key: str, _actor=Depends(admin)):
    with database() as db:
        item = product(db, key)
        if not item:
            fail(404, "Capacitación no encontrada.")
        row = db.execute("SELECT classroom FROM products WHERE id=?", (key,)).fetchone()
        return {**{k: v for k, v in item.items() if k in Product.model_fields},
                "classroom": row["classroom"] if row else ""}


@app.put("/api/academy/admin/product/{key}")
def save_product(key: str, form: Product, actor=Depends(admin)):
    if not ID.fullmatch(key):
        fail(422, "El identificador debe usar letras minúsculas, números y guiones.")
    for date in (form.date, form.endDate):
        if date:
            try:
                datetime.strptime(date, "%Y-%m-%d")
            except ValueError:
                fail(422, "Fecha inválida.")
    if form.date and form.endDate and form.date > form.endDate:
        fail(422, "El cierre debe ser posterior al inicio.")
    if form.registrationUrl and not checked_url(form.registrationUrl, ("forms.gle", "docs.google.com")):
        fail(422, "Indica un enlace HTTPS a un formulario Google verificado.")
    if form.registrationUrl and urlsplit(form.registrationUrl).hostname == "docs.google.com":
        if not re.fullmatch(r"/forms/d/(?:e/)?[\w-]+/viewform/?", urlsplit(form.registrationUrl).path):
            fail(422, "Usa el enlace público de respuesta del formulario.")
    if form.video and not checked_url(form.video, ("youtube.com", "www.youtube.com", "youtu.be", "www.youtube-nocookie.com")):
        fail(422, "Indica un enlace público de YouTube.")
    if form.classroom and not checked_url(form.classroom, ("classroom.google.com",)):
        fail(422, "Indica un enlace privado de Google Classroom.")
    if form.options and any(not option or len(option) > 80 for option in form.options):
        fail(422, "Revisa las modalidades registradas.")
    general, member = cents(form.generalPrice), cents(form.preferredPrice)
    if member is not None and (general is None or member > general):
        fail(422, "La tarifa preferencial requiere una tarifa general igual o mayor.")
    fields = form.model_dump(exclude={"classroom", "generalPrice", "preferredPrice"})
    if form.options is None:
        fields.pop("options")
    fields.update(id=key, generalPrice=general, preferredPrice=member)
    with database(True) as db:
        db.execute("""
            INSERT INTO products(id,public,classroom) VALUES (?,?,?)
            ON CONFLICT(id) DO UPDATE SET public=excluded.public,classroom=excluded.classroom
        """, (key, json.dumps(fields, ensure_ascii=False), form.classroom))
        audit(db, key, actor, "product_saved")
    return {"id": key}


@app.put("/api/academy/admin/cover/{key}")
async def set_cover(key: str, request: Request, actor=Depends(admin)):
    image = image_data(await request.body())
    with database(True) as db:
        if not db.execute("SELECT 1 FROM products WHERE id=?", (key,)).fetchone():
            fail(409, "Guarda la ficha antes de subir una imagen.")
        db.execute("UPDATE products SET image=? WHERE id=?", (image, key))
        audit(db, key, actor, "cover_saved")
    return {"id": key}


@app.get("/api/academy/admin/receipt/{receipt_id}")
def evidence_image(receipt_id: int, actor=Depends(admin)):
    with database(True) as db:
        row = db.execute("SELECT registration,image FROM receipts WHERE id=?", (receipt_id,)).fetchone()
        if not row:
            fail(404, "Comprobante no encontrado.")
        audit(db, row["registration"], actor, "receipt_viewed", str(receipt_id))
        return Response(row["image"], media_type="image/jpeg", headers={"Content-Disposition": "attachment; filename=comprobante.jpg"})


@app.post("/api/academy/admin/receipt/{receipt_id}")
def reconcile(receipt_id: int, form: ReceiptReview, actor=Depends(admin)):
    with database(True) as db:
        row = db.execute("SELECT * FROM receipts WHERE id=?", (receipt_id,)).fetchone()
        if not row:
            fail(404, "Comprobante no encontrado.")
        record = db.execute("SELECT * FROM registrations WHERE id=?", (row["registration"],)).fetchone()
        if row["state"] != "pending" or not payment_open(record):
            fail(409, "El comprobante no está pendiente de conciliación.")
        if form.approved:
            reference = form.bank_reference.upper()
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{3,79}", reference) or cents(form.amount) != row["amount"]:
                fail(422, "Verifica el importe exacto y registra la referencia bancaria.")
            if paid(db, record["id"]) + row["amount"] > record["amount"]:
                fail(409, "El abono excede el saldo confirmado.")
            try:
                db.execute("UPDATE receipts SET state='verified',bank_reference=? WHERE id=?", (reference, receipt_id))
            except sqlite3.IntegrityError:
                fail(409, "La referencia bancaria ya fue conciliada.")
        else:
            db.execute("UPDATE receipts SET state='rejected' WHERE id=?", (receipt_id,))
            db.execute("UPDATE monthly_periods SET receipt=NULL WHERE registration=? AND receipt=?",
                       (record["id"], receipt_id))
        action = "payment_verified" if form.approved else "receipt_rejected"
        audit(db, record["id"], actor, action, f"{receipt_id} · {form.evidence}")
    return {"state": action}


@app.post("/api/academy/admin/registration/{record}")
def review_registration(record: str, form: Review, tasks: BackgroundTasks, actor=Depends(admin)):
    job = None
    with database(True) as db:
        row = db.execute("SELECT * FROM registrations WHERE id=?", (record,)).fetchone()
        if not row:
            fail(404, "Solicitud no encontrada.")
        item = product(db, row["product"])
        match form.action:
            case "quote" if row["state"] == "received" and row["verified"] and item and item["active"]:
                amount = cents(form.amount)
                if amount is None or (amount and not form.instructions):
                    fail(422, "Indica el importe y, si corresponde, las instrucciones de pago.")
                if is_monthly(row) and not amount:
                    fail(422, "Indica el importe confirmado para esos meses.")
                if row["tariff"] == "member" and not form.membership_verified:
                    fail(409, "Verifica la membresía antes de aplicar la tarifa preferencial.")
                advertised = item.get("preferredPrice" if row["tariff"] == "member" else "generalPrice")
                if advertised is not None and amount != advertised and not form.evidence:
                    fail(422, "Documenta la autorización de la diferencia de precio.")
                approve_periods(db, row, item, form.periods)
                db.execute("UPDATE registrations SET amount=?,instructions=?,member_verified=? WHERE id=?",
                           (amount, form.instructions, form.membership_verified, record))
                state = "quoted"
                job = queue(db, record, "quote", f"REP revisó tu solicitud para {row['title']}. Consulta el importe y las instrucciones en tu enlace privado de seguimiento.")
            case "monthly_quote" if is_monthly(row) and row["state"] in {"enrolled", "access"} and item and item["active"]:
                if paid(db, record) != row["amount"] or not monthly_periods(db, record):
                    fail(409, "Primero concilia el abono anterior y sus meses aprobados.")
                amount = cents(form.amount)
                if not amount or not form.instructions:
                    fail(422, "Indica el importe de los nuevos meses y las instrucciones de pago.")
                approve_periods(db, row, item, form.periods)
                db.execute("UPDATE registrations SET amount=amount+?,instructions=? WHERE id=?",
                           (amount, form.instructions, record))
                audit(db, record, actor, "monthly_quote", ", ".join(sorted(form.periods)))
                return {"state": row["state"]}
            case "enroll" if row["state"] == "quoted" and row["verified"] and paid(db, record) == row["amount"]:
                state = "enrolled"
                job = queue(db, record, "welcome", f"REP confirmó tu matrícula en {row['title']}. Consulta la habilitación de tu aula en el enlace privado de seguimiento.")
            case "access" if row["state"] == "enrolled" and form.evidence:
                classroom = db.execute("SELECT classroom FROM products WHERE id=?", (row["product"],)).fetchone()
                if not classroom or not classroom[0]:
                    fail(409, "Configura el aula y verifica la invitación autorizada antes de habilitar.")
                db.execute("UPDATE registrations SET classroom=? WHERE id=?", (classroom[0], record))
                state = "access"
            case "complete" if row["state"] in {"enrolled", "access"} and form.evidence:
                state = "complete"
            case "certificate" if row["state"] == "complete" and form.evidence:
                try:
                    db.execute("UPDATE registrations SET certificate=? WHERE id=?", (form.evidence, record))
                except sqlite3.IntegrityError:
                    fail(409, "La referencia del certificado ya está asignada.")
                state = "certificate"
            case "cancel" if row["state"] in {"received", "quoted"} and paid(db, record) == 0 and form.evidence:
                state = "cancelled"
            case _:
                fail(409, "La solicitud aún no cumple los requisitos para esta acción.")
        db.execute("UPDATE registrations SET state=? WHERE id=?", (state, record))
        audit(db, record, actor, state, form.evidence)
    if job:
        tasks.add_task(deliver, job)
    return {"state": state}


@app.post("/api/academy/admin/mail/{job}")
def retry_mail(job: str, tasks: BackgroundTasks, _actor=Depends(admin)):
    with database() as db:
        row = db.execute("SELECT state FROM mail WHERE id=?", (job,)).fetchone()
        if not row or row[0] != "queued":
            fail(409, "Solo se pueden despachar mensajes que aún están en cola.")
    tasks.add_task(deliver, job)
    return {"state": "queued"}
