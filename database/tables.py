from database.connection import DatabaseConnection


def createTables():
    """Create the application tables and add authentication fields to older databases."""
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
            STATUS ENUM('PENDING','SHIPPED','DELIVERED','CANCELLED') DEFAULT 'PENDING',
            ADDRESS VARCHAR(255),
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

        connection.commit()
    return "Tables created successfully."

    