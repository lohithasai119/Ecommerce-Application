import os
import re
import secrets
import smtplib
import threading
from decimal import Decimal
from pathlib import Path
from pathlib import PurePosixPath

import bcrypt
from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from mysql.connector import Error, errorcode
from hashlib import sha256 #operates on raw bytes rather than text 
from database.utilsDB import get_customer_orders, get_order_invoice_items
from database import AuthQueries, createTables
from admin import admin
from database.utilsDB import (
    get_active_categories,
    get_active_product,
    get_active_products,
    get_product_by_id,
    create_pending_order,
    get_customer_order,
)
from utils import generate_otp, otp_hash, send_verification_email

from payment import checkout
load_dotenv(Path(__file__).with_name(".env"))

app = Flask(__name__)
app.register_blueprint(checkout)
app.register_blueprint(admin)
app.secret_key = os.getenv("SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Set SECRET_KEY in .env before starting the app.")

app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
(Path(app.static_folder) / "images" / "products").mkdir(
    parents=True, exist_ok=True
)
_database_initialized = False
_database_initialization_lock = threading.Lock()


@app.context_processor
def add_cart_count():
    cart = session.get("cart", {})
    return {
        "cart_count": sum(
            quantity for quantity in cart.values()
            if isinstance(quantity, int)
        ),
        "csrf_token": session.get("csrf_token"),
    }


@app.before_request
def ensure_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)


@app.before_request
def initialize_database():
    global _database_initialized
    database_routes = {
        "home",
        "register",
        "verify",
        "resend_verification",
        "login",
        "products",
        "product_details",
        "add_to_cart",
        "update_cart",
        "view_cart",
        "place_order",
        "order_confirmation",
        "order_history",
        "order_invoice",
        "admin.dashboard",
        "admin.add_category",
        "admin.update_profile",
        "checkout.start_payment",
        "checkout.verify_payment",
    }
    if request.endpoint not in database_routes or _database_initialized:
        return

    with _database_initialization_lock:
        if _database_initialized:
            return
        try:
            createTables()
        except Error:
            app.logger.exception("Could not initialize the application database")
            abort(503, description="The application database is unavailable.")
        _database_initialized = True


@app.route("/")
def home():
    selected_category = request.args.get("category", "").strip()
    try:
        categories = get_active_categories()
        if selected_category and selected_category not in categories:
            selected_category = ""
        featured_products = get_active_products(
            category=selected_category
        )[:8]
    except Error:
        app.logger.exception("Could not load homepage catalog")
        featured_products = []
        categories = []

    for product in featured_products:
        set_product_image_path(product)

    return render_template(
        "home.html",
        featured_products=featured_products,
        categories=categories,
        selected_category=selected_category,
    )


def set_product_image_path(product):
    static_root = Path(app.static_folder).resolve()
    for raw_path in (product.get("image_path"), product.get("image_name")):
        if not raw_path:
            continue
        image_path = str(raw_path).strip().replace("\\", "/")
        if image_path.startswith("/static/"):
            image_path = image_path[len("/static/"):]
        elif image_path.startswith("static/"):
            image_path = image_path[len("static/"):]

        candidates = [image_path]
        filename = PurePosixPath(image_path).name
        if filename:
            candidates.append(f"images/products/{filename}")

        for candidate in candidates:
            relative_path = Path(candidate)
            if relative_path.is_absolute():
                continue
            resolved_path = (static_root / relative_path).resolve()
            try:
                relative_to_static = resolved_path.relative_to(static_root)
            except ValueError:
                continue
            if resolved_path.is_file():
                product["image_path"] = relative_to_static.as_posix()
                return

    product_name = "".join(
        character.casefold()
        for character in product.get("name", "")
        if character.isalnum()
    )
    product_images = static_root / "images" / "products"
    image_aliases = {
        "premiumapple": "APPLE.jpg",
        "freshbanana": "BANANA.jpg",
    }
    aliased_image = image_aliases.get(product_name)
    if aliased_image:
        aliased_path = product_images / aliased_image
        if aliased_path.is_file():
            product["image_path"] = aliased_path.relative_to(
                static_root
            ).as_posix()
            return

    if product_name and product_images.is_dir():
        for image_file in product_images.iterdir():
            image_stem = "".join(
                character.casefold()
                for character in image_file.stem
                if character.isalnum()
            )
            if image_file.is_file() and image_stem == product_name:
                product["image_path"] = image_file.relative_to(
                    static_root
                ).as_posix()
                return

    product["image_path"] = None


def send_registration_code(user_id, email):
    otp = generate_otp()
    try:
        saved = AuthQueries.saveVerificationCode(user_id, otp_hash(user_id, otp))
    except Error:
        app.logger.exception("Could not save registration OTP")
        flash("We couldn't save your verification code. Please try again.",
              "danger")
        return False
    if not saved:
        flash("Use your latest code or wait a minute before requesting another.",
              "info")
        return False

    try:
        send_verification_email(email, otp)
    except (smtplib.SMTPException, OSError, RuntimeError, ValueError):
        app.logger.exception("Could not send verification email")
        flash(
            "We couldn't send your verification code. Check the email "
            "settings or try resending it.",
            "danger",
        )
        return False

    flash("We mailed you a six-digit verification code.", "success")
    return True


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    phone = request.form.get("phone", "").strip()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not name or len(name) > 50 or len(phone) > 20:
        flash(
            "Enter a name up to 50 characters and a phone number "
            "up to 20 characters.",
            "danger",
        )
        return redirect(url_for("register"))
    if len(email) > 50 or not re.fullmatch(
        r"[^\s@]+@[^\s@]+\.[^\s@]+", email
    ):
        flash("Enter a valid email address.", "danger")
        return redirect(url_for("register"))

    password_bytes = password.encode("utf-8")
    if len(password_bytes) < 8 or len(password_bytes) > 72:
        flash("Use a password between 8 and 72 UTF-8 bytes.", "danger")
        return redirect(url_for("register"))
    if password != confirm_password:
        flash("Passwords don't match.", "danger")
        return redirect(url_for("register"))
    if request.form.get("terms") != "on":
        flash("Please accept the terms to create an account.", "danger")
        return redirect(url_for("register"))

    password_hash = bcrypt.hashpw(
        password_bytes, bcrypt.gensalt()
    ).decode("ascii")
    try:
        user_id = AuthQueries.insertUserRecord(
            name, email, phone or None, password_hash
        )
    except Error as error:
        if error.errno == errorcode.ER_DUP_ENTRY:
            flash("Email is already registered. Log in to continue.", "info")
            return redirect(url_for("login"))
        app.logger.exception("Could not create a user")
        flash("Registration failed. Please try again.", "danger")
        return redirect(url_for("register"))

    session.clear()
    session["pending_verification"] = {"id": user_id, "email": email}
    send_registration_code(user_id, email)
    return redirect(url_for("verify"))


@app.route("/verify", methods=["GET", "POST"])
def verify():
    pending = session.get("pending_verification")
    if not pending:
        return redirect(url_for("login"))
    if request.method == "GET":
        return render_template("verify.html", email=pending["email"])

    code = request.form.get("otp", "").strip()
    if not re.fullmatch(r"[0-9]{6}", code):
        flash("Enter the six-digit code from your email.", "danger")
        return redirect(url_for("verify"))

    user_id = pending["id"]
    try:
        verified = AuthQueries.verifyCode(user_id, otp_hash(user_id, code))
    except Error:
        app.logger.exception("Could not verify the user")
        flash("Verification failed. Please try again later.", "danger")
        return redirect(url_for("verify"))
    if not verified:
        flash("The code is incorrect, expired, or out of attempts.", "danger")
        return redirect(url_for("verify"))

    session.pop("pending_verification", None)
    flash("Email verified. You can log in.", "success")
    return redirect(url_for("login"))


@app.post("/verify/resend")
def resend_verification():
    pending = session.get("pending_verification")
    if not pending:
        return redirect(url_for("login"))
    send_registration_code(pending["id"], pending["email"])
    return redirect(url_for("verify"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").encode("utf-8")
    try:
        user = AuthQueries.getUserData(email)
    except Error:
        app.logger.exception("Could not look up user")
        flash("Login is temporarily unavailable.", "danger")
        return redirect(url_for("login"))

    password_matches = False
    if user and password and len(password) <= 72:
        try:
            password_matches = bcrypt.checkpw(
                password, user["hashpassword"].encode("ascii")
            )
        except (ValueError, TypeError):
            app.logger.exception("Stored password hash is invalid")

    if not password_matches:
        flash("Incorrect email or password.", "danger")
        return redirect(url_for("login"))
    if not user["is_active"]:
        flash("This account is inactive.", "danger")
        return redirect(url_for("login"))

    role = user["role"].upper()
    session.clear()
    if not user["is_verified"]:
        if role == "USER":
            session["pending_verification"] = {
                "id": user["userid"],
                "email": user["email"],
            }
            send_registration_code(user["userid"], user["email"])
            return redirect(url_for("verify"))
        flash("This account requires administrator setup.", "danger")
        return redirect(url_for("login"))

    session["id"] = user["userid"]
    session["name"] = user["username"]
    session["email"] = user["email"]
    session["role"] = role
    if role == "ADMIN":
        return redirect(url_for("admin.dashboard"))
    return redirect(url_for("products"))


@app.route("/products")
def products():
    search = request.args.get("q", "").strip()
    selected_category = request.args.get("category", "").strip()
    try:
        product_list = get_active_products(search, selected_category)
        categories = get_active_categories()
    except Error:
        app.logger.exception("Could not load products")
        return render_template(
            "user/products.html",
            products=[],
            categories=[],
            search=search,
            selected_category=selected_category,
            catalog_unavailable=True,
        ), 503

    for product in product_list:
        set_product_image_path(product)

    return render_template(
        "user/products.html",
        products=product_list,
        categories=categories,
        search=search,
        selected_category=selected_category,
        catalog_unavailable=False,
    )

@app.route("/products/<int:product_id>")
def product_details(product_id):
    try:
        product = get_active_product(product_id)
    except Error:
        app.logger.exception("Could not load product details")
        abort(503)
    if product is None:
        abort(404)
    set_product_image_path(product)
    if session.get("id") and "cart_token" not in session:
        session["cart_token"] = secrets.token_urlsafe(32)
    cart = session.get("cart", {}) 
    cart_quantity = cart.get(str(product_id), 0)
    remaining_to_add = max(0,product["quantity"] - cart_quantity) 
    return render_template(
        "user/product_details.html",
        product=product,
        cart_quantity=cart_quantity,
        remaining_to_add=remaining_to_add,
        cart_token=session.get("cart_token"),
    )
#--------------------------------------------------
# ADD TO Cart and View cart.....
#--------------------------------------------------
@app.route("/cart/add/<int:product_id>",methods=['GET','POST'])
def add_to_cart(product_id):
    if  not session.get("id"):
        flash("Login to add products to your cart.","info")
        return redirect(url_for('login'))
    expected_token = session.get("cart_token")
    submitted_token = request.form.get("cart_token","")
    if not expected_token or not secrets.compare_digest(
        expected_token.encode("utf-8"),
        submitted_token.encode("utf-8"),
    ):
        abort(400)
    try:
        product = get_product_by_id(product_id)
    except Error:
        app.logger.exception(
            "Could not load product %s for the cart", product_id
        )
        flash("Could not add the product. Please try again.","danger")
        return redirect(url_for("product_details", product_id=product_id))
    if product is None:
        abort(404)
    if not product.get("is_active", True):
        flash("This product is not available for purchase.","warning")
        return redirect(url_for("product_details", product_id=product_id))
    if product["price"] is None:
        flash("This product is not available for purchase.","warning")
        return redirect(url_for("product_details",product_id=product_id))
    cart = session.get("cart",{})
    product_key = str(product_id)
    quantity = cart.get(product_key,0) + 1
    if product["quantity"] is None or quantity > product["quantity"]:
        flash("Cannot add more than available stock.","warning")
        return redirect(url_for("product_details",product_id=product_id))
    cart[product_key] = quantity
    session["cart"] = cart
    flash("Product added to cart.","success")
    return redirect(url_for("view_cart"))

@app.route("/cart/update/<int:product_id>", methods=["POST"])
def update_cart(product_id):
    if  not session.get("id"):
        flash("Login to add products to your cart.","info")
        return redirect(url_for('login'))
    expected_token = session.get("cart_token")
    submitted_token = request.form.get("cart_token","")
    if not expected_token or not secrets.compare_digest(
        expected_token.encode("utf-8"),
        submitted_token.encode("utf-8"),
    ):
        abort(400)
    action = request.form.get("action")
    if action not in ("increase","decrease","remove"):
        abort(400)
    cart = session.get("cart",{})
    product_key = str(product_id)
    quantity = cart.get(product_key,0) 
    if quantity == 0:
        flash("This Product is no longer in your cart.","warning")
        return redirect(url_for("view_cart"))
    if action == "increase":
        try:
            product = get_product_by_id(product_id)
        except Error:
            app.logger.exception("Could not check stock for product %s", product_id)
            flash("Could not update the product quantity. Please try again.","danger")   
            return redirect(url_for("view_cart")) 
        if (
            product is None
            or not product.get("is_active", True)
            or product["price"] is None
        ):
            flash("This product is no longer available for purchase.","warning")
            return redirect(url_for("view_cart"))
        new_quantity = quantity + 1
        if new_quantity > product["quantity"]:
            flash("Cannot add more than available stock.","warning")
            return redirect(url_for("view_cart"))    
        cart[product_key] = new_quantity   
    elif action == "decrease" and quantity > 1:
        cart[product_key] = quantity - 1
    else:
        cart.pop(product_key)
        flash("Product removed from cart.","info")
    session["cart"] = cart    
    return redirect(url_for("view_cart"))

@app.get("/cart")
def view_cart():
    if not session.get("id"):
        flash("Log in to view your cart.", "info")
        return redirect(url_for("login"))

    if "cart_token" not in session:
        session["cart_token"] = secrets.token_urlsafe(32)
    cart = session.get("cart", {})
    items = []
    total = Decimal("0.00")
    try:
        for product_key, quantity in cart.items():
            if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
                continue
            try:
                product_id = int(product_key)
            except (TypeError, ValueError):
                continue
            product = get_product_by_id(product_id)
            item = {
                "id":product_id,
                "name":product["name"] if product else "Unavailable",
                "quantity":quantity,
                "available":False,
                "can_increase":False
            }
            if (
                 product is not None
                and product.get("is_active", True)
                and product["price"] is not None
                and quantity <= product["quantity"]
            ):
                price = Decimal(str(product["price"])).quantize(Decimal("0.01"))
                subtotal = price * quantity
                total += subtotal
                item.update(available=True,
                            can_increase = quantity<product["quantity"],
                            price=price,
                            subtotal = subtotal,)
            items.append(item)
    except Error:
        app.logger.exception("Could not load the cart")
        return "Your cart is temporarily unavailable.", 503
    return render_template("user/cart.html",
                           cart_token=session["cart_token"],
                            items=items, 
                            total=total)    
                    

@app.route('/orders', methods=["POST"])
def place_order():
    """for placing the order"""
    user_id = session.get("id")
    if not user_id:
        return redirect(url_for("login")) 
    cart = session.get("cart", {})
    if not cart:
        flash("Your cart is empty. Add products before placing an order.", "info")
        return redirect(url_for("view_cart"))
    expected_token = session.get("cart_token")
    submitted_token = request.form.get("cart_token", "")
    if not expected_token or not secrets.compare_digest(
        expected_token.encode("utf-8"),
        submitted_token.encode("utf-8"),
    ):
        abort(400)
    checkout_key = sha256(expected_token.encode("utf-8")).hexdigest()
    try:
        order_id = create_pending_order(user_id, cart, checkout_key)
    except ValueError as error:
        flash(str(error), "warning")
        return redirect(url_for("view_cart"))
    except Error:
        app.logger.exception("Could not create a pending order for user %s", user_id)
        flash("Could not place the order. Please try again.", "danger")
        return redirect(url_for("view_cart"))     
    session.pop("cart", None)
    session.pop("cart_token", None)
    return redirect(url_for("order_confirmation", order_id=order_id))    

#Route for orders with id 
@app.route('/orders/<int:order_id>/confirmation')
def order_confirmation(order_id):
    user_id = session.get("id")
    if not user_id:
        return redirect(url_for('login'))
    try:
        order = get_customer_order(order_id,user_id)
    except Error:
        app.logger.exception("Could not load order %s",
                             order_id)
        abort(503)
    if order is None:
        abort(404)
    if "payment_token" not in session:
        session["payment_token"] = secrets.token_urlsafe(32)    
    if "payment_id" not in order:
        order["payment_id"] = order.get("PAYMENT_ID")
    return render_template("user/order_confirmation.html",
                           order=order,
                           payment_complete=bool(order.get("payment_id")),
                           payment_token=session["payment_token"])

@app.get("/orders")
def order_history():
    user_id = session.get("id")
    if not user_id:
        return redirect(url_for("login"))
    orders = get_customer_orders(user_id)
    return render_template("user/order_history.html",
                           orders=orders)

@app.get('/orders/<int:order_id>/invoice')
def order_invoice(order_id):
    user_id = session.get("id")
    if not user_id:
        return redirect(url_for("login"))
    order = get_customer_order(order_id,user_id)
    if not order:
        abort(404)
    if "payment_id" not in order:
        order["payment_id"] = order.get("PAYMENT_ID")
    if not order["payment_id"]:
        abort(404)
    items = get_order_invoice_items(order_id,user_id)
    if not items:
        abort(404)
    return render_template("user/invoice.html",
                           order=order,
                           items=items)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5002, debug=True)
