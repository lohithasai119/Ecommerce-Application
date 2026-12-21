from database.connection import DatabaseConnection


def createTables():
    """Create the application tables and add authentication fields to older databases."""
    categories_table_query = """
        CREATE TABLE IF NOT EXISTS CATEGORIES(
            CATEGORYID BIGINT AUTO_INCREMENT PRIMARY KEY,
            NAME VARCHAR(50) NOT NULL UNIQUE,
            IS_ACTIVE BOOLEAN DEFAULT TRUE,
            CREATED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );"""

    users_table_query = """
        CREATE TABLE IF NOT EXISTS USERS(
            USERID BIGINT AUTO_INCREMENT PRIMARY KEY,
            USERNAME VARCHAR(50) NOT NULL,
            EMAIL VARCHAR(50) NOT NULL UNIQUE,
            HASHPASSWORD VARCHAR(255) NOT NULL,
            ROLE ENUM('ADMIN','USER') NOT NULL DEFAULT 'USER',
            GENDER ENUM('MALE','FEMALE'),
            PHONE VARCHAR(20),
            DATEOFBIRTH DATE,
            PROFILENAME VARCHAR(255),
            PROFILEPATH VARCHAR(255),
            IS_ACTIVE BOOLEAN DEFAULT TRUE,
            IS_VERIFIED BOOLEAN NOT NULL DEFAULT FALSE,
            OTP_HASH CHAR(64),
            OTP_EXPIRES_AT DATETIME,
            OTP_ATTEMPTS TINYINT UNSIGNED NOT NULL DEFAULT 0,
            CREATED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UPDATED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        );"""

    products_table_query = """
        CREATE TABLE IF NOT EXISTS PRODUCTS(
            PRODUCTID BIGINT AUTO_INCREMENT PRIMARY KEY,
            PRODUCTNAME VARCHAR(100) NOT NULL,
            DESCRIPTION TEXT,
            CATEGORY VARCHAR(50),
            QUANTITY INT UNSIGNED DEFAULT 0,
            BUYPRICE FLOAT(15, 2) DEFAULT 0.0,
            SALEPRICE FLOAT(15, 2) DEFAULT 0.0,
            IMGNAME VARCHAR(100),
            STOREDPATH VARCHAR(255),
            IS_ACTIVE BOOLEAN DEFAULT TRUE,
            CREATED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UPDATED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        );"""

    orders_table_query = """
        CREATE TABLE IF NOT EXISTS ORDERS(
            ORDERID BIGINT AUTO_INCREMENT PRIMARY KEY,
            USERID BIGINT,
            STATUS ENUM('PENDING','PLACED','SHIPPED','DELIVERED','CANCELLED') DEFAULT 'PENDING',
            ADDRESS VARCHAR(255),
            CHECKOUT_KEY CHAR(64),
            RAZORPAY_ORDER_ID VARCHAR(64),
            RAZORPAY_PAYMENT_ID VARCHAR(64),
            PAYMENT_AMOUNT_PAISE BIGINT UNSIGNED,
            CREATED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (USERID) REFERENCES USERS(USERID)
        );"""

    orderdetails_table_query = """
        CREATE TABLE IF NOT EXISTS ORDER_DETAILS(
            ORDERID BIGINT,
            PRODUCTID BIGINT,
            QUANTITY INT UNSIGNED DEFAULT 1,
            PRICE FLOAT(15, 2) DEFAULT 0.0,
            SUBTOTAL FLOAT(15, 2) GENERATED ALWAYS AS (QUANTITY * PRICE) STORED,
            FOREIGN KEY (ORDERID) REFERENCES ORDERS(ORDERID),
            FOREIGN KEY (PRODUCTID) REFERENCES PRODUCTS(PRODUCTID)
        );"""

    payments_table_query = """
        CREATE TABLE IF NOT EXISTS PAYMENTS(
            PAYMENTID BIGINT AUTO_INCREMENT PRIMARY KEY,
            USERID BIGINT,
            ORDERID BIGINT,
            METHOD ENUM('CASH','CARD','UPI','NETBANKING'),
            AMOUNT FLOAT(20, 2) DEFAULT 0.0,
            CREATED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (USERID) REFERENCES USERS(USERID),
            FOREIGN KEY (ORDERID) REFERENCES ORDERS(ORDERID)
        );"""

    cart_table_query = """
        CREATE TABLE IF NOT EXISTS CART(
            CARTID BIGINT AUTO_INCREMENT PRIMARY KEY,
            USERID BIGINT,
            PRODUCTID BIGINT,
            QUANTITY INT DEFAULT 1,
            FOREIGN KEY (USERID) REFERENCES USERS(USERID),
            FOREIGN KEY (PRODUCTID) REFERENCES PRODUCTS(PRODUCTID)
        );"""

    tables = [
        categories_table_query,
        users_table_query,
        products_table_query,
        orders_table_query,
        orderdetails_table_query,
        payments_table_query,
        cart_table_query,
    ]

    with DatabaseConnection() as connection:
        with connection.cursor() as cursor:
            for table_query in tables:
                cursor.execute(table_query)

            # CREATE TABLE IF NOT EXISTS does not add fields to existing databases.
            cursor.execute(
                """SELECT COLUMN_NAME FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'USERS'"""
            )
            existing_columns = {row[0].upper() for row in cursor.fetchall()}
            migrations = {
                "IS_VERIFIED": (
                    "ALTER TABLE USERS ADD COLUMN IS_VERIFIED "
                    "BOOLEAN NOT NULL DEFAULT FALSE"
                ),
                "OTP_HASH": "ALTER TABLE USERS ADD COLUMN OTP_HASH CHAR(64)",
                "OTP_EXPIRES_AT": (
                    "ALTER TABLE USERS ADD COLUMN OTP_EXPIRES_AT DATETIME"
                ),
                "OTP_ATTEMPTS": (
                    "ALTER TABLE USERS ADD COLUMN OTP_ATTEMPTS "
                    "TINYINT UNSIGNED NOT NULL DEFAULT 0"
                ),
            }
            for column, statement in migrations.items():
                if column not in existing_columns:
                    cursor.execute(statement)

            cursor.execute(
                """SELECT COLUMN_NAME FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ORDERS'"""
            )
            order_columns = {row[0].upper() for row in cursor.fetchall()}
            order_migrations = {
                "CHECKOUT_KEY": (
                    "ALTER TABLE ORDERS ADD COLUMN CHECKOUT_KEY CHAR(64)"
                ),
                "RAZORPAY_ORDER_ID": (
                    "ALTER TABLE ORDERS ADD COLUMN RAZORPAY_ORDER_ID VARCHAR(64)"
                ),
                "RAZORPAY_PAYMENT_ID": (
                    "ALTER TABLE ORDERS ADD COLUMN RAZORPAY_PAYMENT_ID VARCHAR(64)"
                ),
                "PAYMENT_AMOUNT_PAISE": (
                    "ALTER TABLE ORDERS ADD COLUMN "
                    "PAYMENT_AMOUNT_PAISE BIGINT UNSIGNED"
                ),
            }
            for column, statement in order_migrations.items():
                if column not in order_columns:
                    cursor.execute(statement)

            cursor.execute(
                """ALTER TABLE ORDERS MODIFY STATUS
                ENUM('PENDING','PLACED','SHIPPED','DELIVERED','CANCELLED')
                DEFAULT 'PENDING'"""
            )

            category_names = [
                "Electronics",
                "Accessories",
                "Office",
                "Groceries",
                "Fashion",
                "Home",
            ]
            cursor.executemany(
                "INSERT IGNORE INTO CATEGORIES (NAME) VALUES (%s)",
                [(name,) for name in category_names],
            )

            cursor.execute("SELECT COUNT(*) FROM PRODUCTS")
            if cursor.fetchone()[0] == 0:
                sample_products = [
                    (
                        "Wireless Mouse",
                        "Comfortable 2.4 GHz wireless mouse with silent clicks and a precise optical sensor.",
                        "Accessories",
                        24,
                        799.00,
                        "WIRELESS MOUSE.jpg",
                    ),
                    (
                        "USB Keyboard",
                        "Slim plug-and-play keyboard with responsive keys and a compact footprint.",
                        "Accessories",
                        18,
                        1299.00,
                        "usb_keyboard.jpg",
                    ),
                    (
                        "Premium Apple",
                        "Fresh premium apples selected for natural sweetness and crisp texture.",
                        "Groceries",
                        40,
                        249.00,
                        "APPLE.jpg",
                    ),
                    (
                        "Fresh Banana",
                        "Naturally ripened bananas, packed fresh and ready for everyday nutrition.",
                        "Groceries",
                        35,
                        99.00,
                        "BANANA.jpg",
                    ),
                    (
                        "Noise-Cancelling Headphones",
                        "Immersive wireless headphones with active noise cancellation and all-day comfort.",
                        "Electronics",
                        12,
                        3499.00,
                        "noise-cancelling-headphones.svg",
                    ),
                    (
                        "Smart LED Watch",
                        "Modern fitness watch with activity tracking, notifications and a vivid display.",
                        "Electronics",
                        16,
                        2799.00,
                        "smart-led-watch.svg",
                    ),
                    (
                        "Everyday Backpack",
                        "Durable, water-resistant backpack with padded laptop storage and organized pockets.",
                        "Fashion",
                        20,
                        1899.00,
                        "everyday-backpack.svg",
                    ),
                    (
                        "Minimal Desk Lamp",
                        "Dimmable LED desk lamp with a clean design for work and study spaces.",
                        "Home",
                        14,
                        1499.00,
                        "minimal-desk-lamp.svg",
                    ),
                ]
                cursor.executemany(
                    """INSERT INTO PRODUCTS
                    (PRODUCTNAME, DESCRIPTION, CATEGORY, QUANTITY,
                     SALEPRICE, BUYPRICE, IMGNAME, IS_ACTIVE)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)""",
                    [
                        (name, description, category, quantity, price,
                         round(price * 0.75, 2), image)
                        for name, description, category, quantity, price, image
                        in sample_products
                    ],
                )

            cursor.execute(
                """SELECT COUNT(*) FROM information_schema.STATISTICS
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ORDERS'
                AND INDEX_NAME = 'UQ_ORDERS_USER_CHECKOUT'"""
            )
            if cursor.fetchone()[0] == 0:
                cursor.execute(
                    """CREATE UNIQUE INDEX UQ_ORDERS_USER_CHECKOUT
                    ON ORDERS(USERID, CHECKOUT_KEY)"""
                )

        connection.commit()
    return "Tables created successfully."

    