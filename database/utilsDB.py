from database.connection import DatabaseConnection
from hmac import compare_digest 
#hmac module is to generate and verify keyed-hash
#message authentication codes..

from decimal import Decimal
from mysql.connector import IntegrityError,errorcode 

class AuthQueries:
    @staticmethod
    def insertUserRecord(name,email,phone,password_hash):
        with DatabaseConnection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO USERS(USERNAME,EMAIL,
                    PHONE,HASHPASSWORD,ROLE,IS_VERIFIED)
                    VALUES(%s,%s,%s,%s,%s,FALSE)
                    """,
                    (name, email, phone, password_hash, "USER"),
                )
                user_id = cursor.lastrowid
            connection.commit()
            return user_id
    @staticmethod
    def getUserData(email):
        with DatabaseConnection() as connection:
            with connection.cursor(dictionary=True,
                                   buffered=True) as cursor:
                cursor.execute(
                    """SELECT USERID AS userid,
                    USERNAME as username,EMAIL as email,
                    HASHPASSWORD AS hashpassword,
                    ROLE AS role,
                    IS_ACTIVE AS is_active,
                    IS_VERIFIED AS is_verified
                    FROM USERS
                    WHERE EMAIL = %s""",(email,),
                )
                return cursor.fetchone()
    @staticmethod
    def saveVerificationCode(user_id,code_hash):
        with DatabaseConnection() as connection:
            #This query generates and stores a new otp for user
            #while preventing them from requesting new codes
            #too quickly
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE USERS SET OTP_HASH=%s,
                    OTP_EXPIRES_AT=UTC_TIMESTAMP() + 
                    INTERVAL 10 MINUTE,
                    OTP_ATTEMPTS=0 WHERE USERID=%s
                    AND ROLE ='USER' AND IS_ACTIVE=TRUE
                    AND IS_VERIFIED=FALSE
                    AND (OTP_EXPIRES_AT IS NULL
                    OR OTP_EXPIRES_AT <= UTC_TIMESTAMP() +
                    INTERVAL 9 MINUTE)""",(code_hash,user_id),)
                saved = cursor.rowcount == 1
                connection.commit()
                return saved
    @staticmethod
    #Email OTP Verification after Registration
    #Finds an Eligble user
    #Locks the user row during the verification
    #Compares the hashes
    #Saves the result
    def verifyCode(user_id,code_hash):
        with DatabaseConnection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(
                    """SELECT OTP_HASH AS otp_hash FROM USERS
                    WHERE USERID = %s AND ROLE = 'USER'
                    AND IS_ACTIVE = TRUE
                    AND IS_VERIFIED = FALSE
                    AND OTP_EXPIRES_AT> UTC_TIMESTAMP()
                    AND OTP_ATTEMPTS < 5 FOR UPDATE
                    """,(user_id,),
                    )
                pending_user = cursor.fetchone()
                if pending_user is None:
                    return False
                verified = compare_digest(pending_user['otp_hash'],
                                              code_hash)
                if verified:
                    cursor.execute(
                        """UPDATE USERS SET IS_VERIFIED = TRUE,
                        OTP_HASH=NULL,
                        OTP_EXPIRES_AT=NULL,
                        OTP_ATTEMPTS=0
                        WHERE USERID = %s""",(user_id,),
                        )
                else:
                    cursor.execute(
                        """UPDATE USERS SET OTP_ATTEMPTS=
                        OTP_ATTEMPTS+1
                        WHERE USERID = %s""",(user_id,),
                        )
            connection.commit()
            return verified

def get_active_products(search="", category=""):
    search_pattern = f"%{search}%"
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """SELECT PRODUCTID AS id,
                PRODUCTNAME AS name,
                CATEGORY AS category,
                SALEPRICE AS price,
                COALESCE(QUANTITY,0)AS quantity,
                IMGNAME AS image_name,
                STOREDPATH AS image_path
                FROM PRODUCTS WHERE IS_ACTIVE=TRUE
                AND (%s = '' OR PRODUCTNAME LIKE %s
                     OR CATEGORY LIKE %s)
                AND (%s = '' OR CATEGORY = %s)
                ORDER BY PRODUCTID DESC""",
                (search, search_pattern, search_pattern, category, category),
            )
            return cursor.fetchall()


def get_active_categories():
    with DatabaseConnection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT NAME AS category
                FROM CATEGORIES
                ORDER BY NAME"""
            )
            return [row[0] for row in cursor.fetchall()]


def get_active_product(product_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """SELECT PRODUCTID AS id,
                PRODUCTNAME AS name,
                DESCRIPTION AS description,
                CATEGORY AS category,
                SALEPRICE AS price,
                COALESCE(QUANTITY, 0) AS quantity,
                IMGNAME AS image_name,
                STOREDPATH AS image_path,
                IS_ACTIVE AS is_active
                FROM PRODUCTS
                WHERE PRODUCTID = %s AND IS_ACTIVE = TRUE""",
                (product_id,),
            )
            return cursor.fetchone()


def get_product_by_id(product_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """SELECT PRODUCTID AS id,
                PRODUCTNAME AS name,
                DESCRIPTION AS description,
                CATEGORY AS category,
                SALEPRICE AS price,
                COALESCE(QUANTITY, 0) AS quantity,
                IMGNAME AS image_name,
                STOREDPATH AS image_path,
                IS_ACTIVE AS is_active
                FROM PRODUCTS
                WHERE PRODUCTID = %s""",
                (product_id,),
            )
            return cursor.fetchone()

#create a function for proceeding  orders
def create_pending_order(user_id,cart,checkout_key):
    """pending orders"""
    with DatabaseConnection() as connection:
        connection.start_transaction()
        try:
            with connection.cursor(dictionary = True,
                                   buffered = True) as cursor:
                try:                   
                    cursor.execute("""INSERT INTO ORDERS(USERID,STATUS,CHECKOUT_KEY)
                    VALUES(%s,'PENDING',%s)""",(user_id,checkout_key),)
                except IntegrityError as error:
                    if error.errno != errorcode.ER_DUP_ENTRY:
                        raise
                    connection.rollback()
                    cursor.execute("""SELECT ORDERID FROM ORDERS
                    WHERE CHECKOUT_KEY = %s AND USERID = %s AND STATUS = 'PENDING'
                    """,
                    (checkout_key,user_id))
                    existing_order = cursor.fetchone()
                    if existing_order is None:
                        raise
                    return existing_order['ORDERID']   
                order_id = cursor.lastrowid
                for product_key,quantity in cart.items():
                    if isinstance(quantity, bool) or not isinstance(quantity, int):
                        raise ValueError("Cart quantity is invalid")
                    if quantity < 1:
                        raise ValueError("Cart quantity is invalid")
                    try:
                        product_id = int(product_key)
                    except (TypeError, ValueError):
                        raise ValueError("Product in your cart is invalid")
                    cursor.execute("""SELECT PRODUCTNAME,SALEPRICE,QUANTITY FROM PRODUCTS
                    WHERE PRODUCTID = %s AND IS_ACTIVE = TRUE""",(product_id,))
                    product = cursor.fetchone() 
                    if product is None or product['SALEPRICE'] is None:
                        raise ValueError("product in your cart is unavailable")
                    if not 1 <= quantity <= (product['QUANTITY'] or 0):
                        raise ValueError(f"Check the availability stock for {product['PRODUCTNAME']}")    
                    price = Decimal(str(product['SALEPRICE'])).quantize(Decimal('0.01')) 
                    if price <= 0:
                        raise ValueError(f"Check the price for {product['PRODUCTNAME']}")
                    cursor.execute("""INSERT INTO ORDER_DETAILS
                            (ORDERID, PRODUCTID, QUANTITY, PRICE)
                            VALUES (%s, %s, %s, %s)
                            """, (order_id, product_id, quantity, price))
                connection.commit()
                return order_id
        except Exception: 
            connection.rollback()
            raise    
#get customer orders 
def get_customer_order(order_id,user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True,
                                buffered=True) as cursor:
            cursor.execute(
                """SELECT o.ORDERID AS id, o.STATUS AS status,
                o.RAZORPAY_PAYMENT_ID AS payment_id,
                SUM(d.SUBTOTAL) AS total
                FROM ORDERS o
                JOIN ORDER_DETAILS d ON o.ORDERID = d.ORDERID
                WHERE o.ORDERID = %s AND o.USERID = %s
                GROUP BY o.ORDERID, o.STATUS, o.RAZORPAY_PAYMENT_ID""",
                (order_id, user_id),
            )
            return cursor.fetchone()


# Get customer orders
def get_customer_orders(user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT
                    o.ORDERID AS id,
                    o.STATUS AS status,
                    o.CREATED_AT AS created_at,
                    o.RAZORPAY_PAYMENT_ID AS payment_id,
                    COALESCE(
                        o.PAYMENT_AMOUNT_PAISE / 100,
                        SUM(d.SUBTOTAL)
                    ) AS total,
                    COUNT(d.ORDERID) AS item_count
                FROM ORDERS AS o
                LEFT JOIN ORDER_DETAILS AS d
                    ON d.ORDERID = o.ORDERID
                WHERE o.USERID = %s
                GROUP BY
                    o.ORDERID,
                    o.STATUS,
                    o.CREATED_AT,
                    o.RAZORPAY_PAYMENT_ID,
                    o.PAYMENT_AMOUNT_PAISE
                ORDER BY o.ORDERID DESC
                """,
                (user_id,)
            )
            return cursor.fetchall()

def get_order_invoice_items(order_id, user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT
                    p.PRODUCTNAME AS name,
                    d.QUANTITY AS quantity,
                    d.PRICE AS price,
                    d.SUBTOTAL AS subtotal
                FROM ORDER_DETAILS AS d
                JOIN PRODUCTS AS p
                    ON p.PRODUCTID = d.PRODUCTID
                JOIN ORDERS AS o
                    ON o.ORDERID = d.ORDERID
                WHERE o.ORDERID = %s
                  AND o.USERID = %s
                  AND o.RAZORPAY_PAYMENT_ID IS NOT NULL
                """,
                (order_id, user_id)
            )
            return cursor.fetchall()
