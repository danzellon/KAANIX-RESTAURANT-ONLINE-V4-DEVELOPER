"""Customer-facing, read-mostly KAANIX cloud dashboard WSGI application."""

import math
import json
import os
import secrets
import uuid
from urllib.parse import urlencode
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
import click
from markupsafe import Markup, escape
from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session as browser_session, url_for
from sqlalchemy import Numeric, and_, cast, func, inspect, or_, select, text
from sqlalchemy.exc import IntegrityError

from .database import create_database_engine, session_factory
from .models import (Branch, CloudLoginAttempt, CloudPaymentAllocation, CloudPosSession, CloudTerminal, CloudUser, CloudUserBranch, Company, CompanySettings, CustomerLedgerEntry, Device,
                     FinancialLine, FinancialProjection, InventoryCategory, MasterProjection,
                     ProductBarcode, ReceivedEvent, SecurityAudit, StockMovement, VendorLedgerEntry, now_utc)
from .cloud_pos import SaleValidationError, WRITE_ROLES, create_cloud_sale
from .payment_methods import configured_methods, pos_payment_options
from .discounts import configured_discount_presets
from .receipt_sharing import (normalize_pakistan_mobile, receipt_whatsapp_message,
                              refund_whatsapp_message, whatsapp_handoff_url)
from .customer_web import register_customer_routes
from .vendor_web import register_vendor_routes
from .inventory_web import register_inventory_routes
from .analytics_web import register_analytics_routes
from .admin_web import DEFAULTS, register_admin_routes
from .returns_web import register_return_routes
from .reconciliation import reconcile_company
from .localization import localize_html, translate
from .migration_web import register_migration_routes
from .pos_session_web import register_pos_session_routes
from .connected_restaurant import (OnlineDineBill, OnlineDineOrder, OnlineDineOrderLine, OnlineFinancialRefund,
                                   OnlineRestaurantFloor, OnlineRestaurantTable, register_connected_restaurant_routes)
from .restaurant_operations import register_restaurant_operations_routes
from .backup_web import register_backup_routes
from .kitchen_printing import AGENT_ENDPOINTS, register_kitchen_print_routes
from .migration_status import current_alembic_head
from .permissions import ENDPOINT_PERMISSIONS, GROUPS, ROLE_DEFAULTS, ROLE_LABELS, has_permission
from .release import ASSET_VERSION


passwords = PasswordHasher()


def ui_icon(name, class_name=""):
    """Render an icon from the vendored Lucide sprite (templates/_icon_sprite.html)."""
    css = ("i " + str(class_name)).strip()
    return Markup('<svg class="%s" aria-hidden="true" focusable="false"><use href="#i-%s"></use></svg>') % (css, escape(name))
ROLES = set(ROLE_LABELS)
ADMIN_ROLES = {"OWNER", "ADMIN"}
PAGE_SIZE = 25
PAGE_SIZES = {25, 50, 100}
PRESETS={"ROLE_DEFAULT","CASHIER","STORE_MANAGER","ACCOUNTANT","READ_ONLY"}

def _indian_money(value):
    """Two decimals with Pakistani/Indian lakh/crore digit grouping."""
    number = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    sign = "-" if number < 0 else ""
    whole, fraction = f"{abs(number):.2f}".split(".")
    if len(whole) > 3:
        lead, tail = whole[:-3], whole[-3:]
        groups = []
        while lead:
            groups.insert(0, lead[-2:]); lead = lead[:-2]
        whole = ",".join(groups + [tail])
    return f"{sign}{whole}.{fraction}"

def _valid_password(value):
    return len(value)>=12 and any(x.islower() for x in value) and any(x.isupper() for x in value) and any(x.isdigit() for x in value) and value.lower() not in {"password12345","kaanix123456"}


def _int_arg(name, default=1, minimum=1, maximum=1000000):
    try: value = int(request.args.get(name, default))
    except (TypeError, ValueError): value = default
    return max(minimum, min(value, maximum))


def _page_result(db, statement, count_statement, per_page=PAGE_SIZE):
    page = _int_arg("page")
    if per_page == PAGE_SIZE:
        requested = _int_arg("per_page", PAGE_SIZE, PAGE_SIZE, 100)
        per_page = requested if requested in PAGE_SIZES else PAGE_SIZE
    total = int(db.scalar(count_statement) or 0)
    pages = max(1, math.ceil(total / per_page))
    page = min(page, pages)
    rows = db.scalars(statement.limit(per_page).offset((page - 1) * per_page)).all()
    first = (page - 1) * per_page + 1 if total else 0
    return {"rows": rows, "page": page, "pages": pages, "total": total, "per_page": per_page,
            "first": first, "last": min(page * per_page, total)}


def _payload(row, *keys, default="—"):
    data = row.projection if hasattr(row, "projection") else row.attributes
    for key in keys:
        value = (data or {}).get(key)
        if value not in (None, ""): return value
    return default


def create_web_app(engine=None, environment=None, session_secret=None):
    engine = engine or create_database_engine()
    sessions = session_factory(engine)
    environment = (environment or os.environ.get("KAANIX_ENV", "development")).strip().lower()
    if environment not in {"test", "staging", "production", "development"}:
        raise RuntimeError("KAANIX_ENV must be test, staging, production, or development")
    secret = session_secret or os.environ.get("KAANIX_WEB_SESSION_SECRET", "")
    if environment in {"staging", "production"} and len(secret) < 32:
        raise RuntimeError("KAANIX_WEB_SESSION_SECRET must contain at least 32 characters")
    if not secret: secret = secrets.token_urlsafe(32)

    app = Flask(__name__, template_folder="web/templates", static_folder="web/static")
    app.jinja_env.globals["icon"] = ui_icon
    app.config.update(
        SECRET_KEY=secret, DEBUG=False, TESTING=environment == "test", ENVIRONMENT=environment,
        TEMPLATES_AUTO_RELOAD=environment in {"development", "test"},
        SESSION_COOKIE_NAME="kaanix_web_session", SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=environment in {"staging", "production"}, SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=max(5, min(int(os.environ.get("KAANIX_WEB_SESSION_MINUTES", "30")), 1440))),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    )
    if environment in {"staging", "production"}: app.debug = False
    app.extensions["kaanix_engine"] = engine
    app.extensions["kaanix_sessions"] = sessions

    def db():
        if "web_db" not in g: g.web_db = sessions()
        return g.web_db

    @app.teardown_request
    def close_db(_error=None):
        value = g.pop("web_db", None)
        if value is not None: value.close()

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; worker-src 'self'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'")
        # A browser must re-check the database-backed rolling lockout rather
        # than retaining a previously rendered 401/429 login response.
        if request.path == "/login":
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        if environment in {"staging", "production"}:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if response.mimetype == "text/html" and g.get("web_user") and g.web_user.language == "ar":
            response.set_data(localize_html(response.get_data(as_text=True), "ar"))
        return response

    def branch_ids(user):
        if user.role in ADMIN_ROLES or user.all_branches:
            return list(db().scalars(select(Branch.id).where(Branch.company_id == user.company_id)).all())
        return list(db().scalars(select(CloudUserBranch.branch_id).where(CloudUserBranch.user_id == user.id)).all())

    @app.before_request
    def load_user_and_csrf():
        g.web_user = None
        user_id = browser_session.get("user_id")
        if user_id:
            user = db().get(CloudUser, int(user_id))
            stamp = browser_session.get("password_changed")
            current_stamp = user.password_changed_at_utc.isoformat() if user else ""
            if not user or not user.is_active or user.company_id != browser_session.get("company_id") or stamp != current_stamp:
                browser_session.clear()
            else:
                g.web_user = user
                g.company_settings=db().scalar(select(CompanySettings).where(CompanySettings.company_id==user.company_id))
                browser_session.permanent = True
        if "csrf_token" not in browser_session:
            browser_session["csrf_token"] = secrets.token_urlsafe(32)
        if g.web_user and browser_session.get("pos_locked") and request.endpoint not in {"pos_lock_page","pos_unlock","logout","static","company_logo"}:
            return redirect(url_for("pos_lock_page"))
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.endpoint not in AGENT_ENDPOINTS:
            supplied = request.form.get("csrf_token", "") or request.headers.get("X-CSRF-Token", "")
            if not supplied or not secrets.compare_digest(supplied, browser_session.get("csrf_token", "")):
                abort(400, "CSRF validation failed")
            if g.web_user and g.web_user.permission_preset in {"ACCOUNTANT","READ_ONLY"} and request.endpoint not in {"logout","save_appearance"}:abort(403)
            if g.web_user and g.web_user.permission_preset=="CASHIER" and request.endpoint not in {"logout","save_appearance","pos_create_sale","pos_customer_create","open_dine_order","open_service_order","open_delivery_order","assign_delivery_rider","transition_delivery","handover_rider_cash","add_dine_line","place_dine_order","transition_kds","cancel_dine_line","settle_dine_order","connected_refund","pos_session_page"}:abort(403)
        if g.web_user and g.web_user.permission_preset=="CASHIER" and request.endpoint not in {"static","dashboard","pos_page","pos_products","pos_barcode","pos_customers","pos_customer_create","pos_offline_bootstrap","pos_sync_token","pos_create_sale","sale_detail","appearance_page","save_appearance","logout","offline_pos_shell","pos_service_worker","dine_in_page","dine_order_page","delivery_page","connected_kds_page","connected_kds_snapshot","connected_refund_page","connected_refund_source","restaurant_order_context","open_dine_order","open_service_order","open_delivery_order","assign_delivery_rider","transition_delivery","handover_rider_cash","add_dine_line","place_dine_order","transition_kds","cancel_dine_line","settle_dine_order","connected_refund","pos_session_page"}:abort(403)
        required=ENDPOINT_PERMISSIONS.get(request.endpoint)
        if g.web_user and g.web_user.role=="RIDER" and request.endpoint=="dine_order_page":required="delivery.view"
        if g.web_user and required and not has_permission(g.web_user,required):abort(403)

    @app.context_processor
    def common_context():
        def pagination_url(page, per_page=None):
            values = request.args.to_dict(flat=True)
            values["page"] = max(1, int(page))
            if per_page is not None: values["per_page"] = int(per_page)
            return request.path + ("?" + urlencode(values) if values else "")
        settings_row=g.get("company_settings");business=dict(DEFAULTS["business"]);business.update((settings_row.business if settings_row else {}) or {})
        receipt=dict(DEFAULTS["receipt"]);receipt.update((settings_row.receipt if settings_row else {}) or {});pos_settings=dict(DEFAULTS["pos"]);pos_settings.update((settings_row.pos if settings_row else {}) or {})
        language=g.web_user.language if g.get("web_user") and g.web_user.language in {"en","ar"} else "en"
        def display_quantity(value):
            number=Decimal(str(value or 0))
            rendered=format(number,"f").rstrip("0").rstrip(".")
            return rendered or "0"
        return {"current_user": g.get("web_user"), "csrf_token": browser_session.get("csrf_token", ""),"asset_version":ASSET_VERSION,"currency_symbol":business["currency_symbol"],"business_settings":business,"receipt_settings":receipt,"pos_settings":pos_settings,"language":language,"can":lambda key:has_permission(g.get("web_user"),key),"_":lambda value:translate(value,language),
                "money": _indian_money, "payload": _payload,"generated_at":now_utc(),
                "quantity":display_quantity,"pagination_url": pagination_url}

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.web_user: return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        return wrapped

    def admin_required(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            required=ENDPOINT_PERMISSIONS.get(request.endpoint)
            if g.web_user.role not in ADMIN_ROLES and not (required and has_permission(g.web_user,required)): abort(403)
            return view(*args, **kwargs)
        return wrapped

    def pos_required(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.web_user.role not in WRITE_ROLES or g.web_user.permission_preset in {"ACCOUNTANT","READ_ONLY"}: abort(403)
            return view(*args, **kwargs)
        return wrapped

    def scoped(model):
        ids = branch_ids(g.web_user)
        return [model.company_id == g.web_user.company_id, model.branch_id.in_(ids)]

    @app.get("/login")
    def login():
        if g.web_user: return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.get("/pos-lock")
    @login_required
    def pos_lock_page():
        if not browser_session.get("pos_locked"):return redirect(browser_session.pop("pos_lock_return","/pos"))
        blocked_until=float(browser_session.get("pos_lock_blocked_until",0) or 0);remaining=max(0,int(blocked_until-datetime.now(timezone.utc).timestamp()))
        error=(f"Please wait {remaining} seconds before trying again." if remaining else request.args.get("error",""))
        return render_template("pos_lock.html",error=error)

    @app.post("/pos-lock")
    @login_required
    def pos_lock():
        if not has_permission(g.web_user,"pos.view"):abort(403)
        target=request.form.get("return_to") or request.referrer or "/pos"
        if not target.startswith("/") or target.startswith("//"):target="/pos"
        browser_session["pos_locked"]=True;browser_session["pos_lock_user_id"]=g.web_user.id;browser_session["pos_lock_return"]=target;browser_session["pos_lock_failures"]=0
        app.extensions["kaanix_admin_audit"]("POS_LOCKED","SECURITY","USER",g.web_user.id,{});db().commit()
        return redirect(url_for("pos_lock_page"))

    @app.post("/pos-unlock")
    @login_required
    def pos_unlock():
        if not browser_session.get("pos_locked"):return redirect("/pos")
        now=datetime.now(timezone.utc).timestamp();blocked=float(browser_session.get("pos_lock_blocked_until",0) or 0)
        if now<blocked:return redirect(url_for("pos_lock_page"))
        valid=False
        try:valid=passwords.verify(g.web_user.password_hash,request.form.get("password","") or "")
        except VerifyMismatchError:pass
        if not valid:
            failures=int(browser_session.get("pos_lock_failures",0) or 0)+1
            if failures>=5:browser_session["pos_lock_failures"]=0;browser_session["pos_lock_blocked_until"]=now+30
            else:browser_session["pos_lock_failures"]=failures
            return redirect(url_for("pos_lock_page",error="Unable to unlock POS. Check your password and try again."))
        target=browser_session.get("pos_lock_return","/pos")
        for key in ("pos_locked","pos_lock_user_id","pos_lock_return","pos_lock_failures","pos_lock_blocked_until"):browser_session.pop(key,None)
        app.extensions["kaanix_admin_audit"]("POS_UNLOCKED","SECURITY","USER",g.web_user.id,{});db().commit()
        return redirect(target if str(target).startswith("/") and not str(target).startswith("//") else "/pos")

    @app.get("/health/ready")
    def readiness():
        try:
            database=db();database.execute(select(1))
            if not inspect(database.get_bind()).has_table("alembic_version"):
                return jsonify(status="migration_required",database="reachable",migration=None),503
            revision=database.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
            # Readiness is intentionally strict: only the sole Alembic head
            # packaged with this exact application build is accepted.
            ready=revision == current_alembic_head()
            return jsonify(status="ready" if ready else "migration_required",database="reachable",migration=revision),200 if ready else 503
        except Exception:
            return jsonify(status="unavailable",database="unreachable"),503

    @app.post("/login")
    def login_post():
        identity = request.form.get("identity", "").strip().lower()[:254]
        password = request.form.get("password", "")
        remote = (request.remote_addr or "unknown")[:64]
        cutoff = now_utc() - timedelta(minutes=15)
        failures = db().scalar(select(func.count()).select_from(CloudLoginAttempt).where(
            CloudLoginAttempt.succeeded.is_(False), CloudLoginAttempt.attempted_at_utc >= cutoff,
            or_(CloudLoginAttempt.identity == identity, CloudLoginAttempt.remote_address == remote))) or 0
        if failures >= 5:
            abort(429, "Too many login attempts. Try again later.")
        user = db().scalar(select(CloudUser).where(or_(func.lower(CloudUser.email) == identity,
                                                       func.lower(CloudUser.username) == identity)))
        valid = False
        if user and user.is_active:
            try: valid = passwords.verify(user.password_hash, password)
            except VerifyMismatchError: valid = False
        db().add(CloudLoginAttempt(identity=identity, remote_address=remote, succeeded=valid))
        db().commit()
        if not valid:
            flash("Invalid credentials or inactive account.", "error")
            return render_template("login.html"), 401
        user.last_login_at_utc=now_utc();db().add(SecurityAudit(company_id=user.company_id,user_id=user.id,username=user.username,action="LOGIN_SUCCESS",module="SECURITY",entity_type="USER",entity_reference=str(user.id),details={},created_at_utc=now_utc()));db().commit()
        browser_session.clear()
        browser_session.update(user_id=user.id, company_id=user.company_id,
                               password_changed=user.password_changed_at_utc.isoformat(),
                               csrf_token=secrets.token_urlsafe(32), permanent=True)
        return redirect(url_for("dashboard"))

    @app.post("/logout")
    @login_required
    def logout():
        g.web_user.last_logout_at_utc=now_utc();db().add(SecurityAudit(company_id=g.web_user.company_id,user_id=g.web_user.id,username=g.web_user.username,action="LOGOUT",module="SECURITY",entity_type="USER",entity_reference=str(g.web_user.id),details={},created_at_utc=now_utc()));db().commit()
        browser_session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @login_required
    def dashboard():
        # KAANIX Home mirrors the approved Restaurant launcher.  It is
        # navigation-only and deliberately performs no operational writes.
        context=app.extensions["kaanix_dashboard_context"]()
        return render_template("home.html",**context)

    @app.get("/dashboard")
    @login_required
    def business_dashboard():
        if g.web_user.permission_preset=="CASHIER":return redirect(url_for("dashboard"))
        context=app.extensions["kaanix_dashboard_context"]()
        return render_template("dashboard.html",**context)

    @app.get("/pos")
    @pos_required
    def pos_page():
        ids = branch_ids(g.web_user)
        branches = db().scalars(select(Branch).where(Branch.company_id == g.web_user.company_id,
            Branch.id.in_(ids),Branch.is_active.is_(True)).order_by(Branch.name)).all()
        settings=db().scalar(select(CompanySettings).where(CompanySettings.company_id==g.web_user.company_id))
        pos_settings=(settings.pos if settings else {}) or {}
        return render_template("pos.html", branches=branches,payment_methods=[m for m in configured_methods(pos_settings) if m["enabled"]],payment_options=pos_payment_options(pos_settings),discount_presets=configured_discount_presets(pos_settings))

    @app.get("/offline-pos-shell")
    def offline_pos_shell():
        """Cacheable shell with no session token or tenant data; IndexedDB supplies scoped data."""
        response = app.make_response(render_template("offline_pos.html"))
        response.headers["Cache-Control"] = "public, max-age=3600"
        return response

    @app.get("/pos-sw.js")
    def pos_service_worker():
        response = app.send_static_file("pos-sw.js")
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/api/pos/offline-bootstrap")
    @pos_required
    def pos_offline_bootstrap():
        ids = branch_ids(g.web_user)
        branch_id = _int_arg("branch_id", default=ids[0] if ids else 0, minimum=0)
        if branch_id not in ids: abort(403)
        if not db().scalar(select(Branch.id).where(Branch.id==branch_id,Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True))):abort(422,"Selected branch is archived")
        terminal_uuid=request.args.get("terminal_id","").strip()[:36]
        if terminal_uuid:
            try:terminal_uuid=str(__import__('uuid').UUID(terminal_uuid))
            except ValueError:abort(422,"Valid terminal ID required")
            terminal=db().scalar(select(CloudTerminal).where(CloudTerminal.company_id==g.web_user.company_id,CloudTerminal.terminal_uuid==terminal_uuid))
            if terminal and (not terminal.is_active or terminal.assigned_user_id!=g.web_user.id or terminal.branch_id!=branch_id):
                return jsonify(error="This POS device needs administrator activation for this user and branch.",code="TERMINAL_ASSIGNMENT_REQUIRED",can_activate=g.web_user.role in ADMIN_ROLES),403
            if not terminal:terminal=CloudTerminal(company_id=g.web_user.company_id,terminal_uuid=terminal_uuid,name="Browser POS",assigned_user_id=g.web_user.id,branch_id=branch_id,is_active=True,last_seen_at_utc=now_utc(),created_at_utc=now_utc());db().add(terminal)
            else:terminal.last_seen_at_utc=now_utc()
            db().commit()
        page = _int_arg("page", 1)
        per_page = 200
        filters = [MasterProjection.company_id == g.web_user.company_id,
            MasterProjection.entity_type == "PRODUCT", MasterProjection.is_active.is_(True),
            # Explicit Restaurant classification wins.  A legacy product with no
            # flag remains eligible only when it has a positive selling price;
            # zero-price raw ingredients cannot become menu products because
            # stock exists. Explicit false is always excluded.
            or_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(True),
                and_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(None),
                     cast(MasterProjection.attributes["selling_price"].as_string(), Numeric(18, 2)) > 0))]
        total = int(db().scalar(select(func.count()).select_from(MasterProjection).where(*filters)) or 0)
        pages = max(1, math.ceil(total / per_page)); page = min(page, pages)
        products = db().scalars(select(MasterProjection).where(*filters).order_by(
            MasterProjection.name, MasterProjection.id).limit(per_page).offset((page - 1) * per_page)).all()
        gids = [row.global_id for row in products]
        quantities = dict(db().execute(select(StockMovement.product_global_id,
            func.coalesce(func.sum(StockMovement.quantity_delta), 0)).where(
            StockMovement.company_id == g.web_user.company_id, StockMovement.branch_id == branch_id,
            StockMovement.product_global_id.in_(gids)).group_by(StockMovement.product_global_id)).all()) if gids else {}
        customers = []
        if page == 1:
            rows = db().scalars(select(MasterProjection).where(
                MasterProjection.company_id == g.web_user.company_id,
                MasterProjection.branch_id == branch_id, MasterProjection.entity_type == "CUSTOMER",
                MasterProjection.is_active.is_(True)).order_by(MasterProjection.name).limit(1000)).all()
            customers = [{"global_id":row.global_id,"name":row.name,
                "contact":(row.attributes or {}).get("contact", ""),
                "outstanding":(row.attributes or {}).get("outstanding", 0),
                "credit_limit":(row.attributes or {}).get("credit_limit", 0)} for row in rows]
        open_session=db().scalar(select(CloudPosSession).where(CloudPosSession.company_id==g.web_user.company_id,CloudPosSession.branch_id==branch_id,CloudPosSession.open_user_id==g.web_user.id,CloudPosSession.status=="OPEN"))
        expiry = now_utc() + timedelta(hours=12)
        settings_row=g.get("company_settings");offline_business=dict(DEFAULTS["business"]);offline_business.update((settings_row.business if settings_row else {}) or {});offline_receipt=dict(DEFAULTS["receipt"]);offline_receipt.update((settings_row.receipt if settings_row else {}) or {})
        return jsonify(scope={"company_id":g.web_user.company_id,"user_id":g.web_user.id,
            "branch_id":branch_id,"branch_name":db().get(Branch, branch_id).name,
            "display_name":g.web_user.display_name,
            "theme_mode":g.web_user.theme_mode if g.web_user.theme_mode in {"light","dark"} else "light",
            "theme_accent":g.web_user.theme_accent if g.web_user.theme_accent in {"purple","blue","green"} else "purple",
            "expires_at":expiry.isoformat(),"terminal_uuid":terminal_uuid,
            "pos_session":{"public_id":open_session.public_id,"branch_id":open_session.branch_id} if open_session else None,
            "policies":dict(DEFAULTS["pos"],**(((g.get("company_settings").pos if g.get("company_settings") else {}) or {}))),
            "business":{"legal_name":offline_business.get("legal_name"),"phone":offline_business.get("phone"),"address":offline_business.get("address"),"footer":offline_business.get("footer"),"logo_ext":offline_business.get("logo_ext")},
            "receipt":{"show_logo":offline_receipt.get("show_logo"),"show_business_name":offline_receipt.get("show_business_name"),"show_phone":offline_receipt.get("show_phone"),"show_address":offline_receipt.get("show_address"),"footer":offline_receipt.get("footer"),"thank_you":offline_receipt.get("thank_you")}},
            products=[{"global_id":row.global_id,"name":row.name,
                "barcode":(row.attributes or {}).get("barcode", ""),
                "category":(row.attributes or {}).get("category", "General"),
                "selling_price":float(Decimal(str((row.attributes or {}).get("selling_price", 0)))),
                "inventory_mode":str((row.attributes or {}).get("inventory_mode") or "STANDARD").upper(),
                "stock":float(quantities.get(row.global_id, 0)),"active":True} for row in products],
            customers=customers,page=page,pages=pages,total=total)

    @app.post("/api/pos/terminal/activate")
    @admin_required
    def pos_terminal_activate():
        """Explicitly reassign this browser terminal; revocation is never bypassed silently."""
        payload=request.get_json(silent=True) or {}
        try:terminal_uuid=str(uuid.UUID(str(payload.get("terminal_id") or "")))
        except ValueError:return jsonify(error="Valid terminal ID required"),422
        branch_id=int(payload.get("branch_id") or 0)
        if branch_id not in branch_ids(g.web_user):abort(403)
        branch=db().scalar(select(Branch).where(Branch.id==branch_id,Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True)))
        if not branch:return jsonify(error="Select an active branch before activating this POS device."),422
        terminal=db().scalar(select(CloudTerminal).where(CloudTerminal.company_id==g.web_user.company_id,CloudTerminal.terminal_uuid==terminal_uuid).with_for_update())
        old=None
        if not terminal:
            terminal=CloudTerminal(company_id=g.web_user.company_id,terminal_uuid=terminal_uuid,name="Browser POS",assigned_user_id=g.web_user.id,branch_id=branch_id,is_active=True,last_seen_at_utc=now_utc(),created_at_utc=now_utc());db().add(terminal)
        else:
            old={"assigned_user_id":terminal.assigned_user_id,"branch_id":terminal.branch_id,"active":terminal.is_active}
            terminal.assigned_user_id=g.web_user.id;terminal.branch_id=branch_id;terminal.is_active=True;terminal.last_seen_at_utc=now_utc()
        app.extensions["kaanix_admin_audit"]("TERMINAL_REASSIGNED","SECURITY","TERMINAL",terminal.terminal_uuid,{"old":old,"new":{"assigned_user_id":g.web_user.id,"branch_id":branch_id,"active":True}},branch_id)
        db().commit()
        return jsonify(ok=True,message="This browser is activated for the selected branch.")

    @app.get("/api/pos/sync-token")
    @pos_required
    def pos_sync_token():
        return jsonify(csrf_token=browser_session.get("csrf_token", ""))

    @app.get("/api/pos/products")
    @pos_required
    def pos_products():
        ids = branch_ids(g.web_user)
        branch_id = _int_arg("branch_id", default=ids[0] if ids else 0, minimum=0)
        if branch_id not in ids: abort(403)
        query = request.args.get("q", "").strip()[:120]
        category = request.args.get("category", "").strip()[:120]
        menu_filters = [MasterProjection.company_id == g.web_user.company_id,
            MasterProjection.entity_type == "PRODUCT", MasterProjection.is_active.is_(True),
            or_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(True),
                and_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(None),
                     cast(MasterProjection.attributes["selling_price"].as_string(), Numeric(18, 2)) > 0))]
        filters = list(menu_filters)
        if query:
            match = "%" + query + "%"
            filters.append(or_(MasterProjection.name.ilike(match),
                MasterProjection.attributes["barcode"].as_string().ilike(match)))
        if category:
            filters.append(MasterProjection.attributes["category"].as_string() == category)
        result = _page_result(db(), select(MasterProjection).where(*filters).order_by(
            MasterProjection.name, MasterProjection.id),
            select(func.count()).select_from(MasterProjection).where(*filters), per_page=24)
        gids = [row.global_id for row in result["rows"]]
        quantities = dict(db().execute(select(StockMovement.product_global_id,
            func.coalesce(func.sum(StockMovement.quantity_delta), 0)).where(
            StockMovement.company_id == g.web_user.company_id,
            StockMovement.branch_id == branch_id,
            StockMovement.product_global_id.in_(gids)).group_by(StockMovement.product_global_id)).all()) if gids else {}
        category_values = db().scalars(select(func.distinct(MasterProjection.attributes["category"].as_string())).where(*menu_filters)).all()
        categories = sorted({str(value or "General") for value in category_values})
        return jsonify(items=[{"global_id":row.global_id,"name":row.name,
            "image_url":url_for("product_image",row_id=row.id,v=(row.attributes or {}).get("image_version","")) if (row.attributes or {}).get("image_ext") in {"png","jpg","webp"} else "",
            "barcode":(row.attributes or {}).get("barcode", ""),
            "category":(row.attributes or {}).get("category", "General"),
            "selling_price":float(Decimal(str((row.attributes or {}).get("selling_price", 0)))),
            "inventory_mode":str((row.attributes or {}).get("inventory_mode") or "STANDARD").upper(),
            "is_kitchen_item":bool((row.attributes or {}).get("is_kitchen_item", False)),
            "stock":float(quantities.get(row.global_id, 0))} for row in result["rows"]],
            page=result["page"], pages=result["pages"], total=result["total"], categories=categories)

    @app.get("/api/pos/barcode/<path:barcode>")
    @pos_required
    def pos_barcode(barcode):
        ids = branch_ids(g.web_user)
        branch_id = _int_arg("branch_id", default=ids[0] if ids else 0, minimum=0)
        if branch_id not in ids: abort(403)
        code = barcode.strip()[:120]
        registered = db().scalar(select(ProductBarcode).where(ProductBarcode.company_id == g.web_user.company_id,
            ProductBarcode.barcode == code, ProductBarcode.is_active.is_(True)))
        product = db().scalar(select(MasterProjection).where(
            MasterProjection.company_id == g.web_user.company_id,
            MasterProjection.entity_type == "PRODUCT", MasterProjection.is_active.is_(True),
            or_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(True),
                and_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(None),
                     cast(MasterProjection.attributes["selling_price"].as_string(), Numeric(18, 2)) > 0)),
            MasterProjection.global_id == registered.product_global_id)) if registered else db().scalar(select(MasterProjection).where(
            MasterProjection.company_id == g.web_user.company_id,
            MasterProjection.entity_type == "PRODUCT", MasterProjection.is_active.is_(True),
            or_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(True),
                and_(MasterProjection.attributes["is_menu_item"].as_boolean().is_(None),
                     cast(MasterProjection.attributes["selling_price"].as_string(), Numeric(18, 2)) > 0)),
            MasterProjection.attributes["barcode"].as_string() == code))
        if not product: return jsonify(error="Product not found"), 404
        stock = db().scalar(select(func.coalesce(func.sum(StockMovement.quantity_delta), 0)).where(
            StockMovement.company_id == g.web_user.company_id, StockMovement.branch_id == branch_id,
            StockMovement.product_global_id == product.global_id)) or 0
        return jsonify(global_id=product.global_id, name=product.name,
            image_url=url_for("product_image",row_id=product.id,v=(product.attributes or {}).get("image_version","")) if (product.attributes or {}).get("image_ext") in {"png","jpg","webp"} else "",
            barcode=(product.attributes or {}).get("barcode", ""),
            category=(product.attributes or {}).get("category", "General"),
            selling_price=float(Decimal(str((product.attributes or {}).get("selling_price", 0)))),
            inventory_mode=str((product.attributes or {}).get("inventory_mode") or "STANDARD").upper(),
            is_kitchen_item=bool((product.attributes or {}).get("is_kitchen_item", False)), stock=float(stock))

    @app.get("/api/pos/customers")
    @pos_required
    def pos_customers():
        ids = branch_ids(g.web_user)
        branch_id = _int_arg("branch_id", default=ids[0] if ids else 0, minimum=0)
        if branch_id not in ids: abort(403)
        query=request.args.get("q","").strip()[:120]
        filters=[MasterProjection.company_id == g.web_user.company_id,MasterProjection.entity_type == "CUSTOMER",
            MasterProjection.is_active.is_(True)]
        if query:
            match="%"+query+"%";filters.append(or_(MasterProjection.name.ilike(match),
                MasterProjection.attributes["mobile"].as_string().ilike(match),
                MasterProjection.attributes["phone"].as_string().ilike(match),
                MasterProjection.attributes["email"].as_string().ilike(match),
                MasterProjection.attributes["customer_code"].as_string().ilike(match)))
        balances=select(CustomerLedgerEntry.customer_global_id,
            func.sum(CustomerLedgerEntry.debit-CustomerLedgerEntry.credit).label("outstanding")).where(
            CustomerLedgerEntry.company_id==g.web_user.company_id).group_by(CustomerLedgerEntry.customer_global_id).subquery()
        rows=db().execute(select(MasterProjection,func.coalesce(balances.c.outstanding,0)).outerjoin(
            balances,balances.c.customer_global_id==MasterProjection.global_id).where(*filters).order_by(
            MasterProjection.name,MasterProjection.id).limit(500)).all()
        return jsonify([{"global_id":row.global_id,"name":row.name,
            "contact":(row.attributes or {}).get("mobile",(row.attributes or {}).get("contact", "")),
            "outstanding":float(outstanding),"credit_limit":float(Decimal(str((row.attributes or {}).get("credit_limit",0) or 0)))}
            for row,outstanding in rows])

    @app.get("/api/pos/waiters")
    @pos_required
    def pos_waiters():
        ids=branch_ids(g.web_user);branch_id=_int_arg("branch_id",default=ids[0] if ids else 0,minimum=0)
        if branch_id not in ids:abort(403)
        query=request.args.get("q","").strip()[:120]
        filters=[CloudUser.company_id==g.web_user.company_id,CloudUser.is_active.is_(True),
                 or_(CloudUser.permission_preset=="CASHIER",CloudUser.role.in_(["OWNER","ADMIN","MANAGER","CASHIER","WAITER"]))]
        if query:
            match="%"+query+"%";filters.append(or_(CloudUser.display_name.ilike(match),CloudUser.username.ilike(match)))
        users=db().scalars(select(CloudUser).where(*filters).order_by(CloudUser.display_name,CloudUser.id)).all()
        scoped=[]
        for user in users:
            if user.all_branches or db().scalar(select(CloudUserBranch.id).where(CloudUserBranch.user_id==user.id,CloudUserBranch.branch_id==branch_id)):
                scoped.append({"id":user.id,"name":user.display_name,"role":user.role,"preset":user.permission_preset})
        return jsonify(scoped)

    @app.get("/api/pos/tables")
    @pos_required
    def pos_tables():
        ids=branch_ids(g.web_user);branch_id=_int_arg("branch_id",default=ids[0] if ids else 0,minimum=0)
        if branch_id not in ids:abort(403)
        floors=db().scalars(select(OnlineRestaurantFloor).where(OnlineRestaurantFloor.company_id==g.web_user.company_id,OnlineRestaurantFloor.branch_id==branch_id,OnlineRestaurantFloor.is_active.is_(True)).order_by(OnlineRestaurantFloor.sort_order,OnlineRestaurantFloor.name)).all()
        floor_ids=[row.id for row in floors]
        tables=db().scalars(select(OnlineRestaurantTable).where(OnlineRestaurantTable.company_id==g.web_user.company_id,OnlineRestaurantTable.branch_id==branch_id,OnlineRestaurantTable.is_active.is_(True),OnlineRestaurantTable.floor_id.in_(floor_ids)).order_by(OnlineRestaurantTable.name)).all() if floor_ids else []
        active=db().scalars(select(OnlineDineOrder).where(OnlineDineOrder.company_id==g.web_user.company_id,OnlineDineOrder.branch_id==branch_id,OnlineDineOrder.status!="CLOSED")).all()
        orders={row.table_id:row for row in active};floor_names={row.id:row.name for row in floors}
        return jsonify([{"id":table.id,"name":table.name,"code":table.code,"seats":table.seats,"floor":floor_names.get(table.floor_id,""),"status":"OCCUPIED" if table.id in orders else "AVAILABLE","order_id":orders[table.id].id if table.id in orders else None,"order_number":orders[table.id].order_number if table.id in orders else None,"order_version":orders[table.id].version if table.id in orders else None,"selected":False} for table in tables])

    @app.post("/api/pos/sales")
    @pos_required
    def pos_create_sale():
        if not request.is_json: return jsonify(error="application/json required"), 415
        try:
            payload=request.get_json(silent=False);terminal_uuid=str((payload or {}).get("terminal_id") or "")
            has_discount=str((payload or {}).get("discount_type") or "NONE").upper()!="NONE" or any(str(x.get("discount_type") or "NONE").upper()!="NONE" for x in ((payload or {}).get("lines") or []) if isinstance(x,dict))
            if has_discount and not has_permission(g.web_user,"pos.discount"):
                return jsonify(error="You do not have permission to apply discounts."),403
            def is_complimentary(kind,value):
                if str(kind or "").upper()!="PERCENT":return False
                try:return Decimal(str(value or 0))==100
                except (InvalidOperation,TypeError,ValueError):return False
            complimentary=is_complimentary((payload or {}).get("discount_type"),(payload or {}).get("discount_value")) or any(is_complimentary(x.get("discount_type"),x.get("discount_value")) for x in ((payload or {}).get("lines") or []) if isinstance(x,dict))
            if complimentary and not has_permission(g.web_user,"pos.comp"):return jsonify(error="Manager authorization is required for complimentary items."),403
            sale_branch_id=int((payload or {}).get("branch_id") or 0)
            if not db().scalar(select(Branch.id).where(Branch.id==sale_branch_id,Branch.company_id==g.web_user.company_id,Branch.is_active.is_(True))):return jsonify(error="Selected branch is archived"),422
            if terminal_uuid:
                terminal=db().scalar(select(CloudTerminal).where(CloudTerminal.company_id==g.web_user.company_id,CloudTerminal.terminal_uuid==terminal_uuid))
                # Older Phase 1/1.5 clients submit their stable terminal UUID
                # directly, before the bootstrap endpoint existed. Register that
                # first successful use while still enforcing all later revocation
                # and assignment checks.
                if not terminal:
                    terminal=CloudTerminal(company_id=g.web_user.company_id,terminal_uuid=terminal_uuid,name="Browser POS",assigned_user_id=g.web_user.id,branch_id=int(payload.get("branch_id",0)),is_active=True,last_seen_at_utc=now_utc(),created_at_utc=now_utc());db().add(terminal)
                elif not terminal.is_active or terminal.assigned_user_id!=g.web_user.id or terminal.branch_id!=int(payload.get("branch_id",0)):return jsonify(error="This POS device needs administrator activation for this user and branch.",code="TERMINAL_ASSIGNMENT_REQUIRED",can_activate=g.web_user.role in ADMIN_ROLES),403
                terminal.last_seen_at_utc=now_utc();terminal.last_sync_at_utc=now_utc()
            result = create_cloud_sale(db(), g.web_user, branch_ids(g.web_user), payload)
            return jsonify(result), 200 if result.get("already_completed") else 201
        except PermissionError as exc:
            db().rollback(); return jsonify(error=str(exc)), 403
        except SaleValidationError as exc:
            db().rollback(); return jsonify(error=str(exc)), 422

    @app.post("/appearance")
    @login_required
    def save_appearance():
        data = request.get_json(silent=True) if request.is_json else request.form
        mode = str((data or {}).get("theme_mode", ""))
        accent = str((data or {}).get("theme_accent", ""))
        language = str((data or {}).get("language", g.web_user.language or "en"))
        if mode not in {"light", "dark"} or accent not in {"purple", "blue", "green"} or language not in {"en","ar"}:
            if request.is_json: return jsonify(error="Invalid appearance preference"), 422
            abort(400)
        g.web_user.theme_mode = mode; g.web_user.theme_accent = accent; g.web_user.language=language; db().commit()
        if request.is_json: return jsonify(success=True, theme_mode=mode, theme_accent=accent,language=language)
        return redirect(url_for("appearance_page"))

    @app.get("/settings/appearance")
    @login_required
    def appearance_page():
        return render_template("appearance.html")

    def financial_page(entity_type, title):
        filters = scoped(FinancialProjection) + [FinancialProjection.entity_type == entity_type]
        query = request.args.get("q", "").strip()[:120]
        branch_id = request.args.get("branch_id", type=int)
        status = request.args.get("status", "").strip()[:40]
        if branch_id:
            if branch_id not in branch_ids(g.web_user): abort(403)
            filters.append(FinancialProjection.branch_id == branch_id)
        if status: filters.append(FinancialProjection.status == status)
        if query:
            match = "%" + query + "%"
            party_key = "customer_name" if entity_type == "SALE" else "vendor_name" if entity_type == "PURCHASE" else "category"
            filters.append(or_(FinancialProjection.document_number.ilike(match),
                FinancialProjection.global_id.ilike(match),
                FinancialProjection.projection[party_key].as_string().ilike(match),
                FinancialProjection.projection["payment_method"].as_string().ilike(match),
                FinancialProjection.projection["reference"].as_string().ilike(match)))
        result = _page_result(db(), select(FinancialProjection).where(*filters).order_by(
            FinancialProjection.updated_at_utc.desc(), FinancialProjection.id.desc()),
            select(func.count()).select_from(FinancialProjection).where(*filters))
        branches = {row.id: row.name for row in db().scalars(select(Branch).where(
            Branch.company_id == g.web_user.company_id)).all()}
        event_rows = db().execute(select(ReceivedEvent.entity_global_id, Device.name).join(
            Device, Device.id == ReceivedEvent.device_id).where(ReceivedEvent.company_id == g.web_user.company_id,
            ReceivedEvent.entity_global_id.in_([row.global_id for row in result["rows"]]))).all()
        devices = {entity_id: name for entity_id, name in event_rows}
        return render_template("financial_list.html", result=result, title=title, kind=entity_type,
                               branches=branches, devices=devices, allowed_branches=[(bid, branches.get(bid,"—")) for bid in branch_ids(g.web_user)])

    @app.get("/sales")
    @login_required
    def sales_page(): return financial_page("SALE", "Sales")

    @app.get("/sales/<int:row_id>")
    @login_required
    def sale_detail(row_id):
        row = db().scalar(select(FinancialProjection).where(FinancialProjection.id == row_id,
            *scoped(FinancialProjection), FinancialProjection.entity_type == "SALE"))
        if not row: abort(404)
        lines = db().scalars(select(FinancialLine).where(FinancialLine.company_id == g.web_user.company_id,
            FinancialLine.parent_type == "SALE", FinancialLine.parent_global_id == row.global_id).order_by(FinancialLine.id)).all()
        refunds=db().scalars(select(OnlineFinancialRefund).where(OnlineFinancialRefund.company_id==g.web_user.company_id,OnlineFinancialRefund.source_global_id==row.global_id).order_by(OnlineFinancialRefund.id)).all()
        return render_template("financial_detail.html", row=row, lines=lines, refunds=refunds, title="Sale")

    @app.get("/sales/<int:row_id>/receipt")
    @login_required
    def sale_receipt(row_id):
        row=db().scalar(select(FinancialProjection).where(FinancialProjection.id==row_id,*scoped(FinancialProjection),FinancialProjection.entity_type=="SALE"))
        if not row:abort(404)
        lines=db().scalars(select(FinancialLine).where(FinancialLine.company_id==g.web_user.company_id,FinancialLine.parent_type=="SALE",FinancialLine.parent_global_id==row.global_id).order_by(FinancialLine.id)).all();branch=db().get(Branch,row.branch_id);p=row.projection or {}
        receipt_lines=[{"name":(x.data or {}).get("product_name","Item"),"quantity":x.quantity,"unit_price":(x.data or {}).get("unit_price",x.amount),"amount":x.amount} for x in lines]
        if p.get("source") in {"DINE_IN","DELIVERY"}:
            bill=db().scalar(select(OnlineDineBill).where(OnlineDineBill.company_id==g.web_user.company_id,OnlineDineBill.public_id==row.global_id,OnlineDineBill.branch_id.in_(branch_ids(g.web_user))));dine_lines=[] if not bill else db().scalars(select(OnlineDineOrderLine).where(OnlineDineOrderLine.order_id==bill.order_id).order_by(OnlineDineOrderLine.id)).all();receipt_lines=[{"name":x.product_name,"quantity":Decimal(x.placed_quantity)-Decimal(x.cancelled_quantity),"unit_price":x.unit_price,"amount":(Decimal(x.placed_quantity)-Decimal(x.cancelled_quantity))*Decimal(x.unit_price)} for x in dine_lines]
        allocation_rows=db().scalars(select(CloudPaymentAllocation).where(CloudPaymentAllocation.company_id==g.web_user.company_id,CloudPaymentAllocation.source_global_id==row.global_id).order_by(CloudPaymentAllocation.allocation_number)).all();payment_allocations=[{"method":x.method_code,"name":x.method_name,"amount":x.amount,"reference":x.reference} for x in allocation_rows] or p.get("payment_allocations") or [{"method":p.get("payment_method","UNKNOWN"),"name":p.get("payment_method","Historical payment"),"amount":row.amount,"reference":p.get("payment_reference","")}]
        balance=None;customer_gid=(row.projection or {}).get("customer_global_id");customer=None
        if customer_gid:
            balance=db().scalar(select(func.coalesce(func.sum(CustomerLedgerEntry.debit-CustomerLedgerEntry.credit),0)).where(CustomerLedgerEntry.company_id==g.web_user.company_id,CustomerLedgerEntry.customer_global_id==customer_gid));customer=db().scalar(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER",MasterProjection.global_id==customer_gid))
        customer_attrs=(customer.attributes or {}) if customer else {};phone=p.get("customer_phone") or customer_attrs.get("mobile") or customer_attrs.get("phone") or customer_attrs.get("contact") or "";whatsapp_phone=normalize_pakistan_mobile(phone)
        settings_row=g.get("company_settings");business=dict(DEFAULTS["business"]);business.update((settings_row.business if settings_row else {}) or {});restaurant=business.get("legal_name") or "KAANIX Restaurant"
        share_lines=[{"name":line["name"],"quantity":line["quantity"],"unit_price":line["unit_price"],"amount":line["amount"]} for line in receipt_lines]
        credit_amount=sum((Decimal(str(x.get("amount",0))) for x in payment_allocations if x.get("method") in {"CREDIT","CUSTOMER_CREDIT"}),Decimal("0"))
        share_message=receipt_whatsapp_message(restaurant,row.document_number,row.updated_at_utc,row.amount,business.get("currency_symbol","Rs"),share_lines,
            payment_allocations=payment_allocations,subtotal=p.get("subtotal",row.amount),discount=p.get("discount_amount",0),tax=p.get("tax_amount",0),
            customer=p.get("customer_name") if customer else None,updated_outstanding=balance if credit_amount else None,
            previous_outstanding=(Decimal(balance)-credit_amount) if credit_amount else None,credit_amount=credit_amount if credit_amount else None)
        return render_template("sale_receipt.html",row=row,receipt_lines=receipt_lines,payment_allocations=payment_allocations,has_customer_credit=any(x.get("method") in {"CREDIT","CUSTOMER_CREDIT"} for x in payment_allocations),branch=branch,customer_balance=balance,auto_print=request.args.get("print")=="1",whatsapp_phone=whatsapp_phone,whatsapp_message=share_message,can_enter_whatsapp=g.web_user.role in WRITE_ROLES)

    @app.get("/refunds/<int:row_id>/receipt")
    @login_required
    def refund_receipt(row_id):
        refund=db().scalar(select(OnlineFinancialRefund).where(OnlineFinancialRefund.id==row_id,OnlineFinancialRefund.company_id==g.web_user.company_id,OnlineFinancialRefund.branch_id.in_(branch_ids(g.web_user))))
        if not refund:abort(404)
        branch=db().get(Branch,refund.branch_id);cashier=db().get(CloudUser,refund.created_by_user_id)
        sale=db().scalar(select(FinancialProjection).where(FinancialProjection.company_id==g.web_user.company_id,FinancialProjection.branch_id.in_(branch_ids(g.web_user)),FinancialProjection.entity_type=="SALE",FinancialProjection.global_id==refund.source_global_id));payload=(sale.projection or {}) if sale else {};customer=None
        if payload.get("customer_global_id"):customer=db().scalar(select(MasterProjection).where(MasterProjection.company_id==g.web_user.company_id,MasterProjection.entity_type=="CUSTOMER",MasterProjection.global_id==payload["customer_global_id"]))
        refund_projection=db().scalar(select(FinancialProjection).where(FinancialProjection.company_id==g.web_user.company_id,FinancialProjection.entity_type=="REFUND",FinancialProjection.global_id==refund.public_id));refund_number=refund_projection.document_number if refund_projection else "REF-"+str(refund.id);source_number=sale.document_number if sale else refund.source_type
        attrs=(customer.attributes or {}) if customer else {};phone=payload.get("customer_phone") or attrs.get("mobile") or attrs.get("phone") or attrs.get("contact") or "";settings_row=g.get("company_settings");business=dict(DEFAULTS["business"]);business.update((settings_row.business if settings_row else {}) or {});message=refund_whatsapp_message(business.get("legal_name") or "KAANIX",refund_number,refund.created_at_utc,refund.amount,business.get("currency_symbol") or "Rs",refund.method,refund.reference)
        return render_template("refund_receipt.html",refund=refund,refund_number=refund_number,source_number=source_number,branch=branch,cashier=cashier,whatsapp_url=whatsapp_handoff_url(phone,message))

    @app.get("/legacy-purchases/<int:row_id>",endpoint="purchase_detail")
    @login_required
    def legacy_purchase_detail(row_id):
        row=db().scalar(select(FinancialProjection).where(FinancialProjection.id==row_id,*scoped(FinancialProjection),FinancialProjection.entity_type=="PURCHASE"))
        if not row:abort(404)
        lines=db().scalars(select(FinancialLine).where(FinancialLine.company_id==g.web_user.company_id,FinancialLine.parent_type=="PURCHASE",FinancialLine.parent_global_id==row.global_id).order_by(FinancialLine.id)).all()
        return render_template("financial_detail.html",row=row,lines=lines,title="Purchase")

    def master_page(entity_type, title):
        filters = scoped(MasterProjection) + [MasterProjection.entity_type == entity_type]
        query = request.args.get("q", "").strip()[:120]
        branch_id = request.args.get("branch_id", type=int)
        active = request.args.get("active", "")
        if branch_id:
            if branch_id not in branch_ids(g.web_user): abort(403)
            filters.append(MasterProjection.branch_id == branch_id)
        if active == "active": filters.append(MasterProjection.is_active.is_(True))
        elif active == "archived": filters.append(MasterProjection.is_active.is_(False))
        if query:
            match = "%" + query + "%"
            filters.append(or_(MasterProjection.name.ilike(match), MasterProjection.global_id.ilike(match),
                MasterProjection.attributes["contact"].as_string().ilike(match),
                MasterProjection.attributes["phone"].as_string().ilike(match),
                MasterProjection.attributes["customer_code"].as_string().ilike(match),
                MasterProjection.attributes["vendor_code"].as_string().ilike(match)))
        result = _page_result(db(), select(MasterProjection).where(*filters).order_by(MasterProjection.name, MasterProjection.id),
            select(func.count()).select_from(MasterProjection).where(*filters))
        stock_totals = {}
        if entity_type == "PRODUCT":
            stock_totals = dict(db().execute(select(StockMovement.product_global_id, func.sum(StockMovement.quantity_delta))
                .where(StockMovement.company_id == g.web_user.company_id,
                       StockMovement.branch_id.in_(branch_ids(g.web_user)))
                .group_by(StockMovement.product_global_id)).all())
        branches = db().scalars(select(Branch).where(Branch.company_id == g.web_user.company_id,
            Branch.id.in_(branch_ids(g.web_user))).order_by(Branch.name)).all()
        return render_template("master_list.html", result=result, title=title, kind=entity_type,
            stock_totals=stock_totals, branches=branches)

    @app.get("/expenses")
    @login_required
    def expenses_page(): return financial_page("EXPENSE", "Expenses")

    @app.get("/devices")
    @admin_required
    def devices_page():
        ids = branch_ids(g.web_user)
        filters = [Device.company_id == g.web_user.company_id, Device.branch_id.in_(ids)]
        query=request.args.get("q","").strip()[:120];status=request.args.get("status","")
        if query:
            match="%"+query+"%";filters.append(or_(Device.name.ilike(match),Device.global_id.ilike(match),Device.generation.ilike(match)))
        if status=="active":filters.append(Device.is_active.is_(True))
        elif status=="revoked":filters.append(Device.is_active.is_(False))
        result=_page_result(db(),select(Device).where(*filters).order_by(Device.name,Device.id),
            select(func.count()).select_from(Device).where(*filters))
        latest = dict(db().execute(select(ReceivedEvent.device_id, func.max(ReceivedEvent.received_at_utc)).where(
            ReceivedEvent.company_id == g.web_user.company_id,ReceivedEvent.device_id.in_([row.id for row in result["rows"]])).group_by(ReceivedEvent.device_id)).all())
        return render_template("devices.html", result=result, latest=latest)

    @app.get("/sync-events")
    @admin_required
    def events_page():
        filters = [ReceivedEvent.company_id == g.web_user.company_id, ReceivedEvent.branch_id.in_(branch_ids(g.web_user))]
        query=request.args.get("q","").strip()[:120];status=request.args.get("status","");kind=request.args.get("event_type","").strip()[:80]
        if query:
            match="%"+query+"%";filters.append(or_(ReceivedEvent.event_id.ilike(match),ReceivedEvent.event_type.ilike(match),
                ReceivedEvent.entity_global_id.ilike(match),ReceivedEvent.entity_type.ilike(match)))
        if status:filters.append(ReceivedEvent.processing_status==status)
        if kind:filters.append(ReceivedEvent.event_type==kind)
        result = _page_result(db(), select(ReceivedEvent).where(*filters).order_by(
            ReceivedEvent.received_at_utc.desc(), ReceivedEvent.id.desc()),
            select(func.count()).select_from(ReceivedEvent).where(*filters))
        return render_template("events.html", result=result)

    @app.get("/users")
    @admin_required
    def users_page():
        filters=[CloudUser.company_id == g.web_user.company_id];query=request.args.get("q","").strip()[:120];status=request.args.get("status","");role=request.args.get("role","")
        if query:
            match="%"+query+"%";filters.append(or_(CloudUser.display_name.ilike(match),CloudUser.email.ilike(match),CloudUser.username.ilike(match),CloudUser.mobile_number.ilike(match)))
        if status=="active":filters.append(CloudUser.is_active.is_(True))
        elif status=="inactive":filters.append(CloudUser.is_active.is_(False))
        if role in ROLES:filters.append(CloudUser.role==role)
        result=_page_result(db(),select(CloudUser).where(*filters).order_by(CloudUser.username,CloudUser.id),
            select(func.count()).select_from(CloudUser).where(*filters))
        branches = db().scalars(select(Branch).where(Branch.company_id == g.web_user.company_id).order_by(Branch.name)).all()
        grants={row.id:set() for row in result["rows"]}
        if grants:
            for uid,bid in db().execute(select(CloudUserBranch.user_id,CloudUserBranch.branch_id).where(CloudUserBranch.user_id.in_(grants))):grants[uid].add(bid)
        return render_template("users_permissions.html", result=result, branches=branches, roles=ROLE_LABELS,presets=sorted(PRESETS),grants=grants)

    @app.post("/users")
    @admin_required
    def create_user():
        role = request.form.get("role", "VIEWER").upper()
        if role not in ROLES: abort(400)
        if role=="OWNER" and g.web_user.role!="OWNER":abort(403)
        password = request.form.get("password", "")
        if not _valid_password(password): abort(400, "Password must be 12+ characters with upper, lower and number")
        all_branches = role in ADMIN_ROLES or request.form.get("all_branches") == "1"
        user = CloudUser(company_id=g.web_user.company_id, email=request.form.get("email", "").strip().lower(),
            username=request.form.get("username", "").strip().lower(), display_name=request.form.get("display_name", "").strip(),
            mobile_number=request.form.get("mobile_number", "").strip()[:40], password_hash=passwords.hash(password), role=role,
            all_branches=all_branches,permission_preset=request.form.get("permission_preset","ROLE_DEFAULT") if request.form.get("permission_preset") in PRESETS else "ROLE_DEFAULT")
        db().add(user)
        try:db().flush()
        except IntegrityError:db().rollback();abort(409,"That username or email is already in use")
        if not all_branches:
            allowed = set(db().scalars(select(Branch.id).where(Branch.company_id == g.web_user.company_id)).all())
            for raw in request.form.getlist("branch_id"):
                if int(raw) in allowed: db().add(CloudUserBranch(user_id=user.id, branch_id=int(raw)))
        app.extensions["kaanix_admin_audit"]("USER_CREATED","USERS","USER",user.id,{"role":role,"preset":user.permission_preset});db().commit(); flash("Team member added.", "success")
        return redirect(url_for("users_page"))

    @app.post("/users/<int:user_id>/toggle")
    @admin_required
    def toggle_user(user_id):
        user = db().scalar(select(CloudUser).where(CloudUser.id == user_id, CloudUser.company_id == g.web_user.company_id))
        if not user or user.id == g.web_user.id: abort(400)
        if user.role=="OWNER" and user.is_active and (db().scalar(select(func.count()).select_from(CloudUser).where(CloudUser.company_id==g.web_user.company_id,CloudUser.role=="OWNER",CloudUser.is_active.is_(True))) or 0)<=1:abort(409,"The last active OWNER cannot be deactivated")
        user.is_active = not user.is_active;app.extensions["kaanix_admin_audit"]("USER_REACTIVATED" if user.is_active else "USER_DEACTIVATED","USERS","USER",user.id,{"role":user.role});db().commit();flash("Account reactivated." if user.is_active else "Account deactivated.","success")
        return redirect(url_for("users_page"))

    @app.post("/users/<int:user_id>/reset-password")
    @admin_required
    def reset_password(user_id):
        user = db().scalar(select(CloudUser).where(CloudUser.id == user_id, CloudUser.company_id == g.web_user.company_id))
        password = request.form.get("password", "")
        if not user: abort(404)
        if not _valid_password(password): abort(400, "Password must be 12+ characters with upper, lower and number")
        user.password_hash = passwords.hash(password); user.password_changed_at_utc = now_utc();app.extensions["kaanix_admin_audit"]("PASSWORD_RESET","SECURITY","USER",user.id,{});db().commit();flash("Password reset.","success")
        return redirect(url_for("users_page"))

    @app.post("/users/<int:user_id>/edit")
    @admin_required
    def edit_user(user_id):
        user=db().scalar(select(CloudUser).where(CloudUser.id==user_id,CloudUser.company_id==g.web_user.company_id).with_for_update())
        if not user:abort(404)
        role=request.form.get("role",user.role).upper();preset=request.form.get("permission_preset",user.permission_preset)
        if role not in ROLES or preset not in PRESETS:abort(422)
        if g.web_user.role!="OWNER" and (role=="OWNER" or user.role=="OWNER"):abort(403)
        if user.id==g.web_user.id and role!=user.role:abort(403,"Self role changes are not permitted")
        if user.role=="OWNER" and role!="OWNER" and (db().scalar(select(func.count()).select_from(CloudUser).where(CloudUser.company_id==g.web_user.company_id,CloudUser.role=="OWNER",CloudUser.is_active.is_(True))) or 0)<=1:abort(409,"The last active OWNER cannot be demoted")
        old={"role":user.role,"preset":user.permission_preset,"all_branches":user.all_branches,"has_mobile":bool(user.mobile_number)};user.display_name=request.form.get("display_name",user.display_name).strip()[:160];user.mobile_number=request.form.get("mobile_number",user.mobile_number or "").strip()[:40];user.role=role;user.permission_preset=preset;user.all_branches=role in ADMIN_ROLES or request.form.get("all_branches")=="1"
        db().query(CloudUserBranch).filter(CloudUserBranch.user_id==user.id).delete(synchronize_session=False)
        if not user.all_branches:
            allowed=set(db().scalars(select(Branch.id).where(Branch.company_id==g.web_user.company_id)).all())
            requested={int(x) for x in request.form.getlist("branch_id") if x.isdigit()}
            if not requested.issubset(allowed):abort(403)
            for branch_id in requested:db().add(CloudUserBranch(user_id=user.id,branch_id=branch_id))
        app.extensions["kaanix_admin_audit"]("USER_CHANGED","USERS","USER",user.id,{"old":old,"new":{"role":role,"preset":preset,"all_branches":user.all_branches,"has_mobile":bool(user.mobile_number)}});db().commit();flash("Changes saved.","success");return redirect(url_for("users_page"))

    @app.route("/users/<int:user_id>/permissions",methods=["GET","POST"])
    @admin_required
    def user_permissions(user_id):
        user=db().scalar(select(CloudUser).where(CloudUser.id==user_id,CloudUser.company_id==g.web_user.company_id).with_for_update())
        if not user:abort(404)
        if user.role=="OWNER" and g.web_user.role!="OWNER":abort(403)
        if request.method=="POST":
            old=dict(user.permission_overrides or {});updated={}
            for group,rows in GROUPS:
                for key,label in rows:
                    value=request.form.get(key,"DEFAULT").upper()
                    if value in {"ALLOW","DENY"}:updated[key]=value
            user.permission_overrides=updated
            app.extensions["kaanix_admin_audit"]("USER_PERMISSIONS_CHANGED","USERS","USER",user.id,{"old":old,"new":updated})
            db().commit();flash("Custom permissions saved.","success");return redirect(url_for("user_permissions",user_id=user.id))
        return render_template("user_permissions.html",user=user,groups=GROUPS,defaults=ROLE_DEFAULTS.get(user.role,set()),role_label=ROLE_LABELS.get(user.role,user.role))

    @app.post("/users/<int:user_id>/permissions/reset")
    @admin_required
    def reset_user_permissions(user_id):
        user=db().scalar(select(CloudUser).where(CloudUser.id==user_id,CloudUser.company_id==g.web_user.company_id).with_for_update())
        if not user:abort(404)
        old=dict(user.permission_overrides or {});user.permission_overrides={}
        app.extensions["kaanix_admin_audit"]("USER_PERMISSIONS_RESET","USERS","USER",user.id,{"old":old});db().commit();flash("Role defaults restored.","success")
        return redirect(url_for("user_permissions",user_id=user.id))

    @app.cli.command("create-cloud-user")
    @click.option("--company-global-id", required=True)
    @click.option("--email", required=True)
    @click.option("--username", required=True)
    @click.option("--display-name", required=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_cloud_user_command(company_global_id, email, username, display_name, password):
        """Provision the first company owner without exposing a public bootstrap route."""
        if not _valid_password(password): raise click.ClickException("Password must be 12+ characters with upper, lower and number")
        database = sessions()
        try:
            company = database.scalar(select(Company).where(Company.global_id == company_global_id))
            if not company: raise click.ClickException("Company was not found")
            identity = email.strip().lower(); login_name = username.strip().lower()
            if database.scalar(select(CloudUser).where(or_(CloudUser.email == identity, CloudUser.username == login_name))):
                raise click.ClickException("Email or username is already registered")
            database.add(CloudUser(company_id=company.id, email=identity, username=login_name,
                display_name=display_name.strip(), password_hash=passwords.hash(password),
                role="OWNER", all_branches=True))
            database.commit(); click.echo("Cloud owner created.")
        finally: database.close()

    @app.cli.command("bootstrap-admin")
    def bootstrap_admin_command():
        """Live Control Portal bootstrap contract; JSON-only on success."""
        company_global_id=os.environ.get("KAANIX_BOOTSTRAP_COMPANY_GLOBAL_ID","").strip()
        company_name=os.environ.get("KAANIX_COMPANY_NAME","").strip()
        username=(os.environ.get("KAANIX_BOOTSTRAP_ADMIN_USERNAME") or os.environ.get("KAANIX_BOOTSTRAP_OWNER_USERNAME","")).strip().lower()
        email=(os.environ.get("KAANIX_BOOTSTRAP_ADMIN_EMAIL") or os.environ.get("KAANIX_BOOTSTRAP_OWNER_EMAIL") or username).strip().lower()
        display_name=(os.environ.get("KAANIX_BOOTSTRAP_ADMIN_DISPLAY_NAME") or os.environ.get("KAANIX_BOOTSTRAP_OWNER_DISPLAY_NAME","")).strip()
        password=os.environ.get("KAANIX_BOOTSTRAP_ADMIN_PASSWORD") or os.environ.get("KAANIX_BOOTSTRAP_OWNER_PASSWORD","")
        branch_name=os.environ.get("KAANIX_BRANCH_NAME","").strip();branch_code=os.environ.get("KAANIX_BRANCH_CODE","").strip().upper()
        if not all((company_global_id,company_name,username,email,display_name,password,branch_name,branch_code)):
            raise click.ClickException("Bootstrap company, administrator and branch environment values are required")
        try: company_global_id=str(uuid.UUID(company_global_id))
        except ValueError: raise click.ClickException("Bootstrap company global ID must be a UUID")
        if not _valid_password(password):
            raise click.ClickException("Bootstrap owner password does not meet policy")
        database=sessions()
        try:
            # Serialise only competing first-run attempts for this explicit
            # Portal identity.  PostgreSQL remains authoritative in staging.
            if database.get_bind().dialect.name == "postgresql":
                database.execute(text("SELECT pg_advisory_xact_lock(hashtext(:identity))"), {"identity": company_global_id})
            company=database.scalar(select(Company).where(Company.global_id==company_global_id))
            if company is None:
                if database.scalar(select(Company.id).limit(1)): raise click.ClickException("Bootstrap company identity conflicts with an existing company")
                company=Company(global_id=company_global_id,name=company_name);database.add(company);database.flush()
                database.add(CompanySettings(company_id=company.id,business={"legal_name":company_name},pos={},receipt={},inventory={},credit={},purchase={}))
            elif company.name!=company_name: raise click.ClickException("Bootstrap company identity conflicts with existing company")
            branch=database.scalar(select(Branch).where(Branch.company_id==company.id,Branch.code==branch_code))
            if branch is None:
                if database.scalar(select(Branch.id).where(Branch.company_id==company.id)): raise click.ClickException("Bootstrap branch identity conflicts with an existing branch")
                branch=Branch(company_id=company.id,global_id=str(uuid.uuid4()),name=branch_name,code=branch_code,is_active=True);database.add(branch);database.flush()
            elif branch.name!=branch_name: raise click.ClickException("Bootstrap branch identity conflicts with existing branch")
            existing=database.scalar(select(CloudUser).where(CloudUser.company_id==company.id,or_(CloudUser.email==email,CloudUser.username==username)))
            if existing:
                if existing.email!=email or existing.username!=username:
                    raise click.ClickException("Bootstrap identity conflicts with an existing user")
                database.commit();click.echo(json.dumps({"branch_id":branch.id,"warehouse_id":None,"owner_id":existing.id,"owner_created":False}));return
            owner=CloudUser(company_id=company.id,email=email,username=username,display_name=display_name[:160],password_hash=passwords.hash(password),role="OWNER",all_branches=True);database.add(owner);database.commit();click.echo(json.dumps({"branch_id":branch.id,"warehouse_id":None,"owner_id":owner.id,"owner_created":True}))
        finally: database.close()

    @app.cli.command("verify-admin")
    def verify_admin_command():
        username=os.environ.get("KAANIX_VERIFY_ADMIN_USERNAME","").strip().lower();password=os.environ.get("KAANIX_VERIFY_ADMIN_PASSWORD","")
        if not username or not password: raise click.ClickException("Verification credentials are required")
        database=sessions()
        try:
            owner=database.scalar(select(CloudUser).where(CloudUser.username==username,CloudUser.is_active.is_(True)))
            if not owner or owner.role not in ADMIN_ROLES: raise click.ClickException("Administrator credentials are invalid")
            try: passwords.verify(owner.password_hash,password)
            except VerifyMismatchError: raise click.ClickException("Administrator credentials are invalid")
            click.echo("ADMIN_CREDENTIAL_OK")
        finally: database.close()

    @app.cli.command("housekeep-activity-logs")
    def housekeep_activity_logs():
        """Retain the current and preceding two calendar months of security audit."""
        now=now_utc();month=now.month-2;year=now.year
        while month<=0:month+=12;year-=1
        cutoff=datetime(year,month,1,tzinfo=timezone.utc);database=sessions()
        try:
            removed=database.query(SecurityAudit).filter(SecurityAudit.created_at_utc<cutoff).delete(synchronize_session=False);database.commit();click.echo(f"Removed {removed} expired activity log record(s); cutoff {cutoff.date().isoformat()}.")
        finally:database.close()

    @app.cli.command("reconcile-cloud-data")
    @click.option("--company-global-id",required=True)
    def reconcile_cloud_data(company_global_id):
        """Report reconciliation discrepancies without modifying records."""
        database=sessions()
        try:
            company=database.scalar(select(Company).where(Company.global_id==company_global_id))
            if not company:raise click.ClickException("Company was not found")
            result=reconcile_company(database,company.id);click.echo(f"Customer receivables: {result['customer_receivables']}");click.echo(f"Vendor payables: {result['vendor_payables']}")
            for issue in result["issues"]:click.echo("DISCREPANCY "+str(issue))
            if result["issues"]:raise click.ClickException(f"{len(result['issues'])} discrepancy record(s) found; no data was changed")
            click.echo("Reconciliation passed; no data was changed.")
        finally:database.close()

    register_inventory_routes(app, db, branch_ids, login_required)
    register_customer_routes(app, db, login_required, branch_ids, _page_result)
    register_vendor_routes(app, db, login_required, branch_ids, _page_result)
    register_analytics_routes(app, db, branch_ids, login_required)
    register_admin_routes(app,db,branch_ids,login_required,_page_result)
    register_return_routes(app,db,login_required,branch_ids)
    register_migration_routes(app,db,login_required,branch_ids,_page_result)
    register_pos_session_routes(app,db,branch_ids,login_required)
    register_connected_restaurant_routes(app,db,branch_ids,login_required)
    if os.environ.get("KAANIX_KITCHEN_PRINT_AGENT_ENABLED","").strip().lower() in {"1","true","yes","on"}:
        register_kitchen_print_routes(app,db,branch_ids,login_required)
    register_restaurant_operations_routes(app,db,branch_ids,login_required)
    register_backup_routes(app,db,login_required)
    return app
