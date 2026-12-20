"""REP Academy, served alongside the public portal by the Render web runtime."""
from contextlib import asynccontextmanager
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from . import mail, passwords, storage

HERE = Path(__file__).parent
ROOT = HERE.parent
MODE = os.getenv("REP_ACADEMY_MODE", "preview")
PREVIEW = MODE != "production"
QA_PILOT = os.getenv("REP_ACADEMY_QA_PILOT") == "1"
ENABLE_PROFILES = os.getenv("REP_ACADEMY_PROFILES") == "1"
PILOT_PROGRAMS = frozenset({"ehep", "esquemas-2026"})
ACADEMY_TIMEZONE = ZoneInfo("America/Guayaquil")
FORENSES_LIVE_END = datetime(2026, 12, 19, 19, tzinfo=ACADEMY_TIMEZONE)
MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
DATABASE_URL = os.getenv("REP_ACADEMY_DATABASE_URL", "")
SCHEMA = "rep_academy" if MODE == "production" else "rep_academy_smoke"
PUBLIC_ORIGIN = os.getenv("REP_ACADEMY_PUBLIC_ORIGIN", "").rstrip("/")
ORIGIN = (os.getenv("REP_ACADEMY_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/")
DB = Path(os.getenv("REP_ACADEMY_DB", str(HERE / "preview.sqlite")))
ADMIN = os.getenv("REP_ACADEMY_ADMIN", "")
ADMIN_SECRET = os.getenv("REP_ACADEMY_ADMIN_SECRET", "")
OPERATOR_CONFIG = os.getenv("REP_ACADEMY_OPERATORS", "")
OPERATORS = {}
CAPABILITIES = frozenset({"catalog", "academic", "finance", "mail"})
MAIL_URL = os.getenv("REP_ACADEMY_MAIL_URL", "")
MAIL_SECRET = os.getenv("REP_ACADEMY_MAIL_SECRET", "")
MAX_IMAGE = 3 * 1024 * 1024
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
Image.MAX_IMAGE_PIXELS = 16_000_000
auth = HTTPBasic(auto_error=False)
seed = json.JSONDecoder().raw_decode((ROOT / "index.html").read_text().split("const REP_SEED=", 1)[1])[0]
BASE = {item["id"]: (group, item) for group in ("events", "courses") for item in seed[group]}
limits = {}
limits_lock = threading.Lock()


def database(write=False):
    return storage.transaction(DB, DATABASE_URL, SCHEMA, write)


@asynccontextmanager
async def lifespan(_app):
    if MODE not in {"preview", "smoke", "production"}:
        raise RuntimeError("Modo de Academy inválido")
    if QA_PILOT and not PREVIEW:
        raise RuntimeError("El piloto de Academy requiere el modo de prueba")
    if PREVIEW and ADMIN and not ADMIN.lower().endswith(".test"):
        raise RuntimeError("El administrador de prueba debe usar un correo .test")
    OPERATORS.clear()
    if OPERATOR_CONFIG:
        try:
            configuration = json.loads(OPERATOR_CONFIG)
            seen = {ADMIN_SECRET}
            for email, entry in configuration.items():
                roles, password = entry["roles"], entry["secret"]
                if (not EMAIL.fullmatch(email) or email == ADMIN or PREVIEW and not email.endswith(".test")
                        or not isinstance(roles, list) or not roles or not set(roles) <= CAPABILITIES
                        or not isinstance(password, str) or len(password) < 32 or password in seen):
                    raise ValueError
                OPERATORS[email] = (password, frozenset(roles))
                seen.add(password)
        except (AttributeError, KeyError, TypeError, ValueError):
            raise RuntimeError("Revisa la configuración de operadores de Academy") from None
    if MODE in {"smoke", "production"}:
        if not (checked_url(ORIGIN) and checked_url(PUBLIC_ORIGIN) and DATABASE_URL and len(ADMIN_SECRET) >= 32 and ADMIN):
            raise RuntimeError("Academy requiere PostgreSQL, orígenes HTTPS y administrador")
    if not PREVIEW:
        mail_path = urlsplit(MAIL_URL).path
        if not (checked_url(MAIL_URL, ("script.google.com",)) and re.fullmatch(r"/macros/s/[\w-]+/exec", mail_path)
                and len(MAIL_SECRET) >= 32):
            raise RuntimeError("Academy requiere el puente autorizado de Google Apps Script")
    os.umask(0o077)
    storage.initialize(DB, DATABASE_URL, SCHEMA)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    if request.url.path.startswith("/api/academy/profile"):
        return JSONResponse({"detail": "Revisa los datos del perfil."}, status_code=422)
    return await request_validation_exception_handler(request, error)


@app.middleware("http")
async def protect(request: Request, next_handler):
    path = request.url.path
    if request.method not in {"GET", "HEAD"}:
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or int(size) > MAX_IMAGE + 65536:
            return Response(status_code=413)
        expected = ORIGIN or f"{request.url.scheme}://{request.url.netloc}"
        supplied = request.headers.get("origin")
        if (supplied and supplied not in {expected, PUBLIC_ORIGIN}) or request.headers.get("x-rep-academy") != "1":
            return Response(status_code=403)
    result = await next_handler(request)
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["Referrer-Policy"] = "no-referrer"
    result.headers["X-Frame-Options"] = "DENY"
    if path.startswith(("/api/", "/academy/")):
        result.headers["Cache-Control"] = "no-store"
        result.headers["X-Robots-Tag"] = "noindex, nofollow"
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
        operator = OPERATORS.get(credentials.username)
        if operator and secrets.compare_digest(credentials.password.encode(), operator[0].encode()):
            return credentials.username
        limit(request, "admin_login", 12)
    raise HTTPException(401, "Acceso administrativo requerido", headers={"WWW-Authenticate": 'Basic realm="REP Academy"'})


def allowed_roles(actor):
    return CAPABILITIES if actor == ADMIN else OPERATORS[actor][1]


def require_role(actor, *roles):
    if not allowed_roles(actor).intersection(roles):
        fail(403, "El operador no tiene permiso para esta acción.")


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


def product_details(key, changes):
    group, original = BASE.get(key, ("events", {}))
    return {"group": group, "active": True, "accepting": True, **original, **changes} if original or changes else None


def product(db, key):
    row = db.execute("SELECT public FROM products WHERE id=?", (key,)).fetchone()
    return product_details(key, json.loads(row["public"]) if row else {})


def enrollment_open(item):
    if not item or not item["active"] or not item["accepting"] or item.get("registrationUrl"):
        return False
    today = datetime.now(ZoneInfo("America/Guayaquil")).date().isoformat()
    return not item.get("endDate") or today <= item["endDate"] or item.get("recordingsAvailable") is True


def can_register(key, item):
    return ((not QA_PILOT or key in PILOT_PROGRAMS) and enrollment_open(item)
            and (key != FORENSES or datetime.now(ACADEMY_TIMEZONE) < FORENSES_LIVE_END
                 or item.get("recordingsAvailable") is True)
            and (PREVIEW or item.get("commercialApproved") is True))


def cents(value):
    if value is None:
        return None
    if not value.is_finite() or value < 0 or value > 100_000 or value != value.quantize(Decimal("0.01")):
        fail(422, "Indica un importe válido con hasta dos decimales.")
    return int(value * 100)


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


FORENSES = "forenses-2026"
FREE = "Asistencia gratuita"
PACKAGE = "Paquete académico opcional"


def free_live(row):
    return row["product"] == FORENSES and row["modality"] == FREE


class Registration(Input):
    package_consent: bool = Field(default=False, strict=True)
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
    password: SecretStr = Field(min_length=12, max_length=128)


class ProfileToken(Input):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class ProfileActivation(ProfileToken):
    password: SecretStr = Field(min_length=12, max_length=128)


class ProfileLogin(Input):
    email: str = Field(max_length=254)
    password: SecretStr = Field(min_length=12, max_length=128)


class ProfileResetRequest(Input):
    email: str = Field(max_length=254)


class ProfileReset(ProfileToken):
    password: SecretStr = Field(min_length=12, max_length=128)


class ProfileUpdate(Input):
    name: str = Field(min_length=3, max_length=100)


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
    commercialApproved: bool = False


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


def deliver(job, *, profile_mail=False):
    if PREVIEW:
        return
    table = "profile_mail" if profile_mail else "mail"
    with database(True) as db:
        if profile_mail:
            db.execute("UPDATE profile_mail SET state='expired',body='' WHERE id=? AND state='queued' AND expires<=?",
                       (job, int(time.time())))
            query = "SELECT kind,email,body FROM profile_mail WHERE id=? AND state='queued'"
        else:
            query = ("SELECT m.kind,r.email,m.body FROM mail m JOIN registrations r ON r.id=m.registration "
                     "WHERE m.id=? AND m.state='queued'")
        row = db.execute(query, (job,)).fetchone()
        if not row:
            return
        db.execute(f"UPDATE {table} SET state='sending' WHERE id=?", (job,))
    state = mail.dispatch(MAIL_URL, MAIL_SECRET, job=job, kind=row["kind"], email=row["email"], body=row["body"])
    with database(True) as db:
        db.execute(f"UPDATE {table} SET state=?, body=CASE WHEN ?='accepted' THEN '' ELSE body END WHERE id=?",
                   (state, state, job))


def authorized_registration(db, request):
    header = request.headers.get("authorization", "")
    if not header and profiles_enabled():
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
    if profiles_enabled() and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return db.execute("SELECT name,email FROM profiles WHERE session_hash=? AND session_expires>?",
                          (sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
    return None


def profiles_enabled():
    return QA_PILOT or ENABLE_PROFILES


def paid(db, record):
    return db.execute("SELECT coalesce(sum(amount),0) FROM receipts WHERE registration=? AND state='verified'", (record,)).fetchone()[0]


def ehep_access_end(db, record):
    confirmed = db.execute(
        "SELECT min(created_at) FROM audit WHERE subject=? AND action='enrolled'", (record,),
    ).fetchone()[0]
    if confirmed is None:
        return None
    if isinstance(confirmed, str):
        confirmed = datetime.fromisoformat(confirmed)
    if confirmed.tzinfo is None:
        confirmed = confirmed.replace(tzinfo=timezone.utc)
    return confirmed.astimezone(ACADEMY_TIMEZONE).date() + timedelta(days=180)


def ehep_access_active(end):
    today = datetime.now(ACADEMY_TIMEZONE).date()
    return end is not None and end - timedelta(days=180) <= today < end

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
    return not free_live(record) and bool(record["verified"]) and (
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
    for period in sorted(periods):
        db.execute("INSERT INTO monthly_periods(registration,period) VALUES (?,?)", (row["id"], period))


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
    return {"status": "ok", "preview": PREVIEW, "payments_enabled": False,
            "database": "postgresql" if DATABASE_URL else "sqlite"}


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
    by_id = {item["id"]: item for item in changes}
    enrollable = sorted(key for key in set(BASE) | set(by_id)
                        if can_register(key, product_details(key, by_id.get(key, {}))))
    return {"preview": PREVIEW, "changes": public, "profiles_enabled": profiles_enabled(),
            "pilot_programs": sorted(PILOT_PROGRAMS) if QA_PILOT else None, "enrollment_programs": enrollable}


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
        return {"title": item["title"], "modalities": modalities(item), "preview": PREVIEW, "profile_required": profiles_enabled(),
                "general": item.get("generalPrice"), "member": item.get("preferredPrice"),
                "terms": item.get("value", "")}


def modalities(item):
    if item["id"] == FORENSES and datetime.now(ACADEMY_TIMEZONE) >= FORENSES_LIVE_END:
        return [PACKAGE] if item.get("recordingsAvailable") is True else []
    if item.get("options"):
        return item["options"]
    if item.get("modality"):
        return [item["modality"]]
    return ["Acceso asincrónico"] if item["group"] == "courses" else ["Participación individual"]


def require_profiles():
    if not profiles_enabled():
        fail(404, "Perfil no disponible.")


def profile_token_hash(token):
    return sha256(token.encode()).hexdigest()


def attach_profile_session(request, response, token, duration):
    response.set_cookie("rep_academy_profile", token, max_age=duration, httponly=True,
                        secure=not PREVIEW or request.url.scheme == "https" or ORIGIN.startswith("https://"),
                        samesite="strict")


def queue_profile_mail(db, email, kind, token, expires):
    job = secrets.token_hex(16)
    ending = "?recuperar=1" if kind == "profile_reset" else ""
    body = f"Abre este enlace privado de REP Academy en los próximos 15 minutos:\n{ORIGIN}/academy/perfil{ending}#{token}"
    db.execute("INSERT INTO profile_mail(id,email,kind,body,expires) VALUES (?,?,?,?,?)",
               (job, email, kind, body, expires))
    return job


@app.get("/api/academy/profile")
def profile_status(request: Request):
    require_profiles()
    with database() as db:
        profile = current_profile(db, request)
        if not profile:
            return {"profile": None, "registrations": [], "preview": PREVIEW}
        registrations = db.execute(
            "SELECT id,title,state FROM registrations WHERE email=? AND verified=1 ORDER BY created_at DESC",
            (profile["email"],),
        ).fetchall()
        return {"profile": dict(profile), "registrations": [dict(row) for row in registrations], "preview": PREVIEW}


@app.patch("/api/academy/profile")
def update_profile(form: ProfileUpdate, request: Request):
    require_profiles()
    with database(True) as db:
        profile = current_profile(db, request)
        if not profile:
            fail(401, "Inicia sesión en tu perfil REP.")
        db.execute("UPDATE profiles SET name=? WHERE email=?", (form.name, profile["email"]))
        audit(db, profile_token_hash(profile["email"]), "participant", "profile_name_updated")
    return {"name": form.name}


@app.post("/api/academy/profile", status_code=202)
def create_profile(form: Profile, request: Request, tasks: BackgroundTasks):
    require_profiles()
    limit(request, "profile", 10)
    email = form.email.lower()
    if not form.privacy or not EMAIL.fullmatch(email) or not email.isascii():
        fail(422, "Revisa el correo y acepta el tratamiento de datos.")
    if PREVIEW and not email.endswith(".test"):
        fail(422, "En la prueba usa un correo ficticio .test.")
    token = secrets.token_urlsafe(32)
    expiry = int(time.time()) + 900
    now = expiry - 900
    encoded = passwords.encode_password(form.password.get_secret_value())
    with database(True) as db:
        result = db.execute(
            """INSERT INTO profiles(email,name,activation_hash,activation_expires) VALUES (?,?,?,?)
               ON CONFLICT(email) DO UPDATE SET name=excluded.name, activation_hash=excluded.activation_hash,
               activation_expires=excluded.activation_expires
               WHERE profiles.activation_hash IS NOT NULL AND profiles.activation_expires<=?""",
            (email, form.name, profile_token_hash(token), expiry, now),
        )
        if not result.rowcount:
            return {"activation": None}
        db.execute("""INSERT INTO profile_credentials(email,password_hash) VALUES (?,?)
                      ON CONFLICT(email) DO UPDATE SET password_hash=excluded.password_hash""", (email, encoded))
        job = queue_profile_mail(db, email, "profile_verify", token, expiry)
    tasks.add_task(deliver, job, profile_mail=True)
    return {"activation": token if PREVIEW else None}


@app.post("/api/academy/profile/activation")
def activate_profile(form: ProfileActivation, request: Request, response: Response):
    require_profiles()
    limit(request, "profile_activation", 30)
    supplied = profile_token_hash(form.token)
    with database() as db:
        credentials = db.execute(
            """SELECT c.password_hash FROM profile_credentials c JOIN profiles p ON p.email=c.email
               WHERE p.activation_hash=? AND p.activation_expires>?""", (supplied, int(time.time())),
        ).fetchone()
    encoded = credentials["password_hash"] if credentials else None
    if not passwords.password_matches(form.password.get_secret_value(), encoded):
        fail(401, "Revisa la contraseña y la vigencia del enlace de activación.")
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    duration = 7 * 86400
    with database(True) as db:
        result = db.execute(
            """UPDATE profiles SET activation_hash=NULL,recovery_hash=NULL,session_hash=?,session_expires=?
               WHERE activation_hash=? AND activation_expires>?
                 AND EXISTS (SELECT 1 FROM profile_credentials c WHERE c.email=profiles.email AND c.password_hash=?)""",
            (profile_token_hash(token), now + duration, supplied, now, encoded),
        )
        if not result.rowcount:
            fail(401, "El enlace privado no es válido o la activación ya se usó.")
    attach_profile_session(request, response, token, duration)
    return {"active": True}


@app.post("/api/academy/profile/login")
def login_profile(form: ProfileLogin, request: Request, response: Response):
    require_profiles()
    limit(request, "profile_login", 16)
    email = form.email.lower()
    with database() as db:
        credentials = db.execute(
            """SELECT c.password_hash FROM profile_credentials c JOIN profiles p ON p.email=c.email
               WHERE c.email=? AND p.activation_hash IS NULL""", (email,)
        ).fetchone()
    encoded = credentials["password_hash"] if credentials else None
    if not passwords.password_matches(form.password.get_secret_value(), encoded):
        fail(401, "El correo o la contraseña no son válidos.")
    token = secrets.token_urlsafe(32)
    duration = 7 * 86400
    with database(True) as db:
        result = db.execute(
            """UPDATE profiles SET session_hash=?,session_expires=?
               WHERE email=? AND EXISTS (SELECT 1 FROM profile_credentials c WHERE c.email=? AND c.password_hash=?)""",
            (profile_token_hash(token), int(time.time()) + duration, email, email, encoded),
        )
        if not result.rowcount:
            fail(401, "El correo o la contraseña no son válidos.")
    attach_profile_session(request, response, token, duration)
    return {"active": True}


@app.post("/api/academy/profile/reset", status_code=202)
def request_profile_reset(form: ProfileResetRequest, request: Request, tasks: BackgroundTasks):
    require_profiles()
    limit(request, "profile_reset", 10)
    email = form.email.lower()
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    expiry = now + 900
    with database(True) as db:
        result = db.execute(
            """UPDATE profile_credentials SET reset_hash=?,reset_expires=?
               WHERE email=? AND reset_expires<=?
                 AND EXISTS (SELECT 1 FROM profiles p WHERE p.email=? AND p.activation_hash IS NULL)""",
            (profile_token_hash(token), expiry, email, now, email),
        )
        if not result.rowcount:
            return {"reset": None}
        job = queue_profile_mail(db, email, "profile_reset", token, expiry)
    tasks.add_task(deliver, job, profile_mail=True)
    return {"reset": token if PREVIEW else None}


@app.post("/api/academy/profile/reset/complete")
def complete_profile_reset(form: ProfileReset, request: Request, response: Response):
    require_profiles()
    limit(request, "profile_reset_complete", 15)
    supplied = profile_token_hash(form.token)
    with database() as db:
        if not db.execute("SELECT 1 FROM profile_credentials WHERE reset_hash=? AND reset_expires>?",
                          (supplied, int(time.time()))).fetchone():
            fail(401, "El enlace de recuperación no es válido o venció.")
    encoded = passwords.encode_password(form.password.get_secret_value())
    with database(True) as db:
        updated = db.execute(
            """UPDATE profile_credentials SET password_hash=?,reset_hash=NULL,reset_expires=0
               WHERE reset_hash=? AND reset_expires>? RETURNING email""",
            (encoded, supplied, int(time.time())),
        ).fetchone()
        if not updated:
            fail(401, "El enlace de recuperación no es válido o venció.")
        db.execute("UPDATE profiles SET session_hash=NULL,session_expires=0,recovery_hash=NULL WHERE email=?",
                   (updated["email"],))
        audit(db, profile_token_hash(updated["email"]), "participant", "profile_password_reset")
    response.delete_cookie("rep_academy_profile")
    return {"active": False}


@app.post("/api/academy/profile/logout")
def logout_profile(request: Request, response: Response):
    require_profiles()
    token = request.cookies.get("rep_academy_profile", "")
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        with database(True) as db:
            db.execute("UPDATE profiles SET session_hash=NULL,session_expires=0 WHERE session_hash=?",
                       (profile_token_hash(token),))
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
        if profiles_enabled() and (not profile or email != profile["email"]):
            fail(401, "Activa tu perfil REP para solicitar un cupo.")
        item = product(db, form.product)
        if not can_register(form.product, item) or form.modality not in modalities(item):
            fail(422, "La capacitación o modalidad seleccionada ya no está habilitada.")
        if form.product == FORENSES:
            if form.modality not in (FREE, PACKAGE) or form.package_consent != (form.modality == PACKAGE):
                fail(422, "Confirma por separado el paquete opcional o elige asistencia gratuita.")
            if form.modality == FREE and form.tariff != "general":
                fail(422, "La asistencia gratuita no requiere membresía.")
        existing = db.execute("SELECT id,verified FROM registrations WHERE product=? AND email=?", (form.product, email)).fetchone()
        if existing:
            if profile and not existing["verified"]:
                db.execute("UPDATE registrations SET verified=1 WHERE id=?", (existing["id"],))
                audit(db, existing["id"], "participant", "profile_verified")
            return {"preview": PREVIEW, "tracking": f"/academy/seguimiento?solicitud={existing['id']}" if profile else None}
        db.execute(
            "INSERT INTO registrations(id,product,title,name,email,modality,tariff,token_hash,verified) VALUES (?,?,?,?,?,?,?,?,?)",
            (record, form.product, item["title"], profile["name"] if profile else form.name, email,
             form.modality, form.tariff, sha256(token.encode()).hexdigest(), int(bool(profile))),
        )
        audit(db, record, "participant", "received")
        if form.product == FORENSES and form.package_consent:
            audit(db, record, "participant", "package_requested")
        if profile:
            audit(db, record, "participant", "profile_verified")
            return {"preview": PREVIEW, "tracking": f"/academy/seguimiento?solicitud={record}"}
        link = f"/academy/seguimiento#{token}" if not PUBLIC_ORIGIN else f"/academy/enrollment.html?seguimiento=1#{token}"
        public_url = PUBLIC_ORIGIN + link if PUBLIC_ORIGIN else link
        job = queue(db, record, "verify", f"Verifica tu correo y consulta tu solicitud privada:\n{PUBLIC_ORIGIN or ORIGIN}{link}")
    tasks.add_task(deliver, job)
    return {"preview": PREVIEW, "tracking": public_url if PREVIEW else None}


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
        classroom = row["classroom"] if row["state"] in {"access", "complete", "certificate"} else ""
        access_end = ehep_access_end(db, row["id"]) if row["product"] == "ehep" and classroom else None
        if row["product"] == "ehep" and not ehep_access_active(access_end):
            classroom = ""
        payload.update(classroom=classroom, access_end=access_end)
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
            saved = db.execute(
                "INSERT INTO receipts(registration,reference,fingerprint,image,amount) VALUES (?,?,?,?,?) RETURNING id",
                (row["id"], reference, sha256(image).hexdigest(), image, amount),
            ).fetchone()
        except storage.integrity_errors:
            fail(409, "La referencia o imagen ya está registrada.")
        if periods:
            db.execute("UPDATE monthly_periods SET receipt=? WHERE registration=? AND receipt IS NULL",
                       (saved["id"], row["id"]))
        audit(db, row["id"], "participant", "receipt_received", reference)
    return {"state": "pending"}


def finance_report(db):
    return [dict(row) for row in db.execute("""
        WITH totals AS (
            SELECT registration,
                   sum(CASE WHEN state='verified' THEN amount ELSE 0 END) AS verified_cents,
                   sum(CASE WHEN state='pending' THEN 1 ELSE 0 END) AS pending_receipts
              FROM receipts GROUP BY registration
        )
        SELECT r.product, max(r.title) AS title, count(*) AS registrations,
               sum(CASE WHEN r.state IN ('enrolled','access','complete','certificate') THEN 1 ELSE 0 END) AS enrolled,
               sum(CASE WHEN coalesce(t.verified_cents,0)>0 THEN 1 ELSE 0 END) AS paying_registrations,
               sum(coalesce(t.pending_receipts,0)) AS pending_receipts,
               sum(coalesce(t.verified_cents,0)) AS sales
          FROM registrations r LEFT JOIN totals t ON t.registration=r.id
         GROUP BY r.product ORDER BY title,r.product
    """)]


@app.get("/api/academy/admin/finance-report.csv")
def export_finance_report(actor=Depends(admin)):
    require_role(actor, "finance")
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(("Programa", "Solicitudes", "Matrículas", "Solicitudes con abono conciliado",
                     "Comprobantes pendientes", "Centavos USD conciliados"))
    with database() as db:
        for item in finance_report(db):
            title = item["title"]
            if title.lstrip().startswith(("=", "+", "-", "@")) or title.startswith(("\t", "\r", "\n")):
                title = "'" + title
            writer.writerow((title, item["registrations"], item["enrolled"], item["paying_registrations"],
                             item["pending_receipts"], item["sales"]))
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="rep-academy-conciliacion.csv"'})


@app.get("/api/academy/admin")
def dashboard(q: str = "", actor=Depends(admin)):
    roles = allowed_roles(actor)
    search = "%"+q.strip()[:120].lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")+"%"
    with database() as db:
        keys = set(BASE) | {r[0] for r in db.execute("SELECT id FROM products")}
        products = [product(db, key) for key in sorted(keys)]
        report = finance_report(db) if "finance" in roles else []
        registrations = [dict(row) for row in db.execute("""
            SELECT id,title,name,email,modality,tariff,state,amount,verified,certificate,
                   (SELECT coalesce(sum(amount),0) FROM receipts WHERE registration=r.id AND state='verified') paid
              FROM registrations r
             WHERE lower(title || ' ' || name || ' ' || email || ' ' || id) LIKE ? ESCAPE '!'
             ORDER BY created_at DESC, id DESC LIMIT 200
        """, (search,))]
        return {"products": [{k: v for k, v in item.items() if k in Product.model_fields or k == "id"}
                             for item in products] if "catalog" in roles else [],
                "report": report,
                "registrations": registrations if roles.intersection({"finance", "academic"}) else [],
                "roles": sorted(roles), "can_approve_offers": actor == ADMIN, "preview": PREVIEW}


@app.get("/api/academy/admin/registration/{record}")
def admin_registration(record: str, actor=Depends(admin)):
    require_role(actor, "academic", "finance")
    roles = allowed_roles(actor)
    with database() as db:
        row = db.execute("SELECT id,title,product,modality,state,amount,verified,instructions FROM registrations WHERE id=?", (record,)).fetchone()
        if not row:
            fail(404, "Solicitud no encontrada.")
        return {
            "registration": dict(row),
            "periods": [dict(p) for p in monthly_periods(db, record)] if is_monthly(row) else [],
            "receipts": [dict(r) for r in db.execute("SELECT id,reference,amount,state,bank_reference FROM receipts WHERE registration=? ORDER BY id DESC", (record,))] if "finance" in roles else [],
            "mail": [dict(r) for r in db.execute("SELECT id,kind,state,created_at FROM mail WHERE registration=?", (record,))] if "mail" in roles else [],
            "audit": [dict(r) for r in db.execute("SELECT actor,action,details,created_at FROM audit WHERE subject=? ORDER BY id DESC", (record,))],
        }


@app.get("/api/academy/admin/product/{key}")
def admin_product(key: str, actor=Depends(admin)):
    require_role(actor, "catalog")
    with database() as db:
        item = product(db, key)
        if not item:
            fail(404, "Capacitación no encontrada.")
        row = db.execute("SELECT classroom FROM products WHERE id=?", (key,)).fetchone()
        return {**{k: v for k, v in item.items() if k in Product.model_fields},
                "classroom": row["classroom"] if row else ""}


@app.put("/api/academy/admin/product/{key}")
def save_product(key: str, form: Product, actor=Depends(admin)):
    require_role(actor, "catalog")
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
    if form.commercialApproved and actor != ADMIN:
        fail(403, "Solo la coordinación responsable puede aprobar la oferta.")
    if form.commercialApproved and (general is None or form.group == "courses"
                                    and not (form.recordingsAvailable and form.classroom)):
        fail(422, "Confirma el precio y, para cursos grabados, la disponibilidad y el aula.")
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
    require_role(actor, "catalog")
    image = image_data(await request.body())
    with database(True) as db:
        if not db.execute("SELECT 1 FROM products WHERE id=?", (key,)).fetchone():
            fail(409, "Guarda la ficha antes de subir una imagen.")
        db.execute("UPDATE products SET image=? WHERE id=?", (image, key))
        audit(db, key, actor, "cover_saved")
    return {"id": key}


@app.get("/api/academy/admin/receipt/{receipt_id}")
def evidence_image(receipt_id: int, actor=Depends(admin)):
    require_role(actor, "finance")
    with database(True) as db:
        row = db.execute("SELECT registration,image FROM receipts WHERE id=?", (receipt_id,)).fetchone()
        if not row:
            fail(404, "Comprobante no encontrado.")
        audit(db, row["registration"], actor, "receipt_viewed", str(receipt_id))
        return Response(row["image"], media_type="image/jpeg", headers={"Content-Disposition": "attachment; filename=comprobante.jpg"})


@app.post("/api/academy/admin/receipt/{receipt_id}")
def reconcile(receipt_id: int, form: ReceiptReview, actor=Depends(admin)):
    require_role(actor, "finance")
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
            except storage.integrity_errors:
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
    require_role(actor, "finance" if form.action in {"quote", "monthly_quote", "cancel"} else "academic")
    job = None
    with database(True) as db:
        row = db.execute("SELECT * FROM registrations WHERE id=?", (record,)).fetchone()
        if not row:
            fail(404, "Solicitud no encontrada.")
        item = product(db, row["product"])
        if free_live(row):
            if form.action == "quote" and (form.amount != 0 or form.instructions):
                fail(422, "La asistencia gratuita no admite importes ni instrucciones de pago.")
            if form.action in {"access", "certificate"}:
                fail(409, "Gestiona el directo gratuito por separado del aula y certificado del paquete.")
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
                if not free_live(row) and advertised is not None and amount != advertised and not form.evidence:
                    fail(422, "Documenta la autorización de la diferencia de precio.")
                approve_periods(db, row, item, form.periods)
                db.execute("UPDATE registrations SET amount=?,instructions=?,member_verified=? WHERE id=?",
                           (amount, form.instructions, int(form.membership_verified), record))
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
                if row["product"] == "ehep":
                    access_end = ehep_access_end(db, record)
                    if not ehep_access_active(access_end):
                        fail(409, "Verifica la fecha de matrícula y la vigencia de EHEP.")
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
                except storage.integrity_errors:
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
def retry_mail(job: str, tasks: BackgroundTasks, actor=Depends(admin)):
    require_role(actor, "mail")
    with database() as db:
        row = db.execute("SELECT state FROM mail WHERE id=?", (job,)).fetchone()
        if not row or row[0] != "queued":
            fail(409, "Solo se pueden despachar mensajes que aún están en cola.")
    tasks.add_task(deliver, job)
    return {"state": "queued"}


@app.get("/api/academy/admin/profile-mail")
def pending_profile_mail(actor=Depends(admin)):
    require_role(actor, "mail")
    with database() as db:
        jobs = db.execute(
            """SELECT id,kind,state,created_at FROM profile_mail
               WHERE state IN ('queued','review','sending') AND expires>?
               ORDER BY created_at DESC LIMIT 50""", (int(time.time()),)
        )
        return {"jobs": [dict(row) for row in jobs]}


@app.post("/api/academy/admin/profile-mail/{job}")
def retry_profile_mail(job: str, tasks: BackgroundTasks, actor=Depends(admin)):
    require_role(actor, "mail")
    with database() as db:
        row = db.execute("SELECT 1 FROM profile_mail WHERE id=? AND state='queued' AND expires>?",
                         (job, int(time.time()))).fetchone()
        if not row:
            fail(409, "Solo se pueden despachar mensajes vigentes en cola.")
    tasks.add_task(deliver, job, profile_mail=True)
    return {"state": "queued"}


if PUBLIC_ORIGIN:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[PUBLIC_ORIGIN],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-REP-Academy"],
    )
