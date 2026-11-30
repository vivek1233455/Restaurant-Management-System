import mysql.connector
from mysql.connector import Error
from tabulate import tabulate
from decimal import Decimal, InvalidOperation


DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "vicky@29",  # Change this
    "database": "restaurant_db"
}


def get_connection():
    return mysql.connector.connect(**DB_CONFIG)


def read_money(prompt):
    while True:
        try:
            value = Decimal(input(prompt).strip())
            if value < 0:
                print("Amount cannot be negative.")
                continue
            return value.quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            print("Enter a valid amount.")


def read_positive_int(prompt):
    while True:
        try:
            value = int(input(prompt))
            if value > 0:
                return value
            print("Enter a number greater than zero.")
        except ValueError:
            print("Enter a valid whole number.")


def show_menu():
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT menu_id, item_name, category, price, availability
            FROM menu ORDER BY menu_id
        """)
        rows = cur.fetchall()
        print(tabulate(rows, headers=["ID", "Item", "Category", "Price", "Available"],
                       tablefmt="grid"))
    finally:
        cur.close()
        conn.close()


def add_menu_item():
    name = input("Item name: ").strip()
    category = input("Category: ").strip()
    price = read_money("Price: ")
    if not name or not category:
        print("Item name and category are required.")
        return

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO menu (item_name, category, price) VALUES (%s, %s, %s)",
            (name, category, price)
        )
        conn.commit()
        print("Menu item added successfully.")
    except Error as exc:
        conn.rollback()
        print("Could not add menu item:", exc)
    finally:
        cur.close()
        conn.close()


def update_menu_item():
    menu_id = read_positive_int("Menu item ID to update: ")
    print("1. Update price")
    print("2. Change availability")
    choice = input("Choose: ").strip()

    conn = get_connection()
    cur = conn.cursor()
    try:
        if choice == "1":
            price = read_money("New price: ")
            cur.execute("UPDATE menu SET price=%s WHERE menu_id=%s", (price, menu_id))
        elif choice == "2":
            available = input("Available? (y/n): ").strip().lower()
            if available not in ("y", "n"):
                print("Enter y or n.")
                return
            cur.execute(
                "UPDATE menu SET availability=%s WHERE menu_id=%s",
                (available == "y", menu_id)
            )
        else:
            print("Invalid choice.")
            return

        if cur.rowcount:
            conn.commit()
            print("Menu item updated.")
        else:
            conn.rollback()
            print("Menu item not found.")
    except Error as exc:
        conn.rollback()
        print("Update failed:", exc)
    finally:
        cur.close()
        conn.close()


def register_customer():
    name = input("Customer name: ").strip()
    phone = input("Phone (optional): ").strip() or None
    email = input("Email (optional): ").strip() or None
    if not name:
        print("Customer name is required.")
        return

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO customers (customer_name, phone, email) VALUES (%s, %s, %s)",
            (name, phone, email)
        )
        conn.commit()
        print("Customer registered. Customer ID:", cur.lastrowid)
    except Error as exc:
        conn.rollback()
        print("Customer registration failed:", exc)
    finally:
        cur.close()
        conn.close()


def list_customers():
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT customer_id, customer_name, phone, email
            FROM customers ORDER BY customer_id DESC
        """)
        print(tabulate(cur.fetchall(),
                       headers=["ID", "Customer", "Phone", "Email"],
                       tablefmt="grid"))
    finally:
        cur.close()
        conn.close()


def place_order():
    print("\nAvailable menu:")
    show_menu()
    customer_id = read_positive_int("Customer ID: ")

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT customer_id FROM customers WHERE customer_id=%s",
                    (customer_id,))
        if cur.fetchone() is None:
            print("Customer not found. Register the customer first.")
            return

        cart = []
        while True:
            # Read zero as the finish command, otherwise require a positive ID.
            raw_id = input("Menu item ID (0 to finish): ").strip()
            if raw_id == "0":
                break
            try:
                menu_id = int(raw_id)
                if menu_id <= 0:
                    print("Enter a positive item ID or 0 to finish.")
                    continue
            except ValueError:
                print("Enter a valid item ID.")
                continue

            quantity = read_positive_int("Quantity: ")
            cur.execute("""
                SELECT item_name, price
                FROM menu
                WHERE menu_id=%s AND availability=TRUE
            """, (menu_id,))
            item = cur.fetchone()
            if item is None:
                print("Item not found or currently unavailable.")
                continue

            item_name, price = item
            cart.append((menu_id, item_name, quantity, Decimal(str(price))))
            print(f"Added {quantity} x {item_name}")

        if not cart:
            print("No items selected. Order not created.")
            return

        total = sum((qty * price for _, _, qty, price in cart), Decimal("0.00"))
        cur.execute(
            "INSERT INTO orders (customer_id, total_amount) VALUES (%s, %s)",
            (customer_id, total)
        )
        order_id = cur.lastrowid

        for menu_id, _, quantity, price in cart:
            line_total = (price * quantity).quantize(Decimal("0.01"))
            cur.execute("""
                INSERT INTO order_items
                    (order_id, menu_id, quantity, unit_price, line_total)
                VALUES (%s, %s, %s, %s, %s)
            """, (order_id, menu_id, quantity, price, line_total))

        conn.commit()
        print(f"Order #{order_id} placed. Total: Rs. {total:.2f}")
        print_bill(order_id)
    except Error as exc:
        conn.rollback()
        print("Order failed. No partial order was saved:", exc)
    finally:
        cur.close()
        conn.close()


def print_bill(order_id=None):
    if order_id is None:
        order_id = read_positive_int("Order ID: ")

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT o.order_id, o.order_date, o.order_status,
                   c.customer_name, c.phone, o.total_amount
            FROM orders o
            JOIN customers c ON c.customer_id=o.customer_id
            WHERE o.order_id=%s
        """, (order_id,))
        order = cur.fetchone()
        if order is None:
            print("Order not found.")
            return

        cur.execute("""
            SELECT m.item_name, oi.quantity, oi.unit_price, oi.line_total
            FROM order_items oi
            JOIN menu m ON m.menu_id=oi.menu_id
            WHERE oi.order_id=%s
        """, (order_id,))
        items = cur.fetchall()

        print("\n" + "=" * 54)
        print("                 RESTAURANT BILL")
        print("=" * 54)
        print(f"Order ID : {order[0]}")
        print(f"Date     : {order[1]}")
        print(f"Customer : {order[3]}")
        print(f"Phone    : {order[4] or '-'}")
        print("-" * 54)
        print(tabulate(items, headers=["Item", "Qty", "Rate", "Amount"],
                       tablefmt="simple"))
        print("-" * 54)
        print(f"TOTAL: Rs. {Decimal(str(order[5])):.2f}")
        print(f"Status: {order[2]}")
        print("=" * 54)
    finally:
        cur.close()
        conn.close()


def record_payment():
    order_id = read_positive_int("Order ID to pay: ")
    method = input("Payment method (CASH/CARD/UPI): ").strip().upper()
    if method not in ("CASH", "CARD", "UPI"):
        print("Invalid payment method.")
        return

    conn = get_connection()
    cur = conn.cursor()
    try:
        conn.start_transaction()
        cur.execute("""
            SELECT total_amount, order_status
            FROM orders WHERE order_id=%s FOR UPDATE
        """, (order_id,))
        order = cur.fetchone()
        if order is None:
            print("Order not found.")
            conn.rollback()
            return
        if order[1] == "CANCELLED":
            print("Cancelled orders cannot be paid.")
            conn.rollback()
            return
        if order[1] == "PAID":
            print("This order is already paid.")
            conn.rollback()
            return

        amount = Decimal(str(order[0]))
        cur.execute("""
            INSERT INTO payments (order_id, amount, payment_method, payment_status)
            VALUES (%s, %s, %s, 'SUCCESS')
        """, (order_id, amount, method))
        cur.execute("UPDATE orders SET order_status='PAID' WHERE order_id=%s",
                    (order_id,))
        conn.commit()
        print(f"Payment successful. Amount received: Rs. {amount:.2f}")
        print_bill(order_id)
    except Error as exc:
        conn.rollback()
        print("Payment failed:", exc)
    finally:
        cur.close()
        conn.close()


def daily_sales_report():
    date_text = input("Report date (YYYY-MM-DD, blank for today): ").strip()
    conn = get_connection()
    cur = conn.cursor()
    try:
        if date_text:
            cur.execute("""
                SELECT COUNT(*), COALESCE(SUM(amount), 0)
                FROM payments
                WHERE payment_status='SUCCESS' AND DATE(payment_date)=%s
            """, (date_text,))
            label = date_text
        else:
            cur.execute("""
                SELECT COUNT(*), COALESCE(SUM(amount), 0)
                FROM payments
                WHERE payment_status='SUCCESS' AND DATE(payment_date)=CURDATE()
            """)
            label = "Today"

        count, sales = cur.fetchone()
        print("\nDAILY SALES REPORT")
        print("Date             :", label)
        print("Successful orders:", count)
        print(f"Total sales      : Rs. {Decimal(str(sales)):.2f}")

        cur.execute("""
            SELECT payment_method, COUNT(*), COALESCE(SUM(amount), 0)
            FROM payments
            WHERE payment_status='SUCCESS'
              AND DATE(payment_date)=COALESCE(NULLIF(%s, ''), CURDATE())
            GROUP BY payment_method
            ORDER BY payment_method
        """, (date_text,))
        rows = cur.fetchall()
        print(tabulate(rows, headers=["Method", "Payments", "Sales (Rs.)"],
                       tablefmt="grid"))
    except Error as exc:
        print("Could not generate report:", exc)
    finally:
        cur.close()
        conn.close()


def order_history():
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT o.order_id, c.customer_name, o.order_date,
                   o.total_amount, o.order_status
            FROM orders o
            JOIN customers c ON c.customer_id=o.customer_id
            ORDER BY o.order_id DESC
        """)
        print(tabulate(cur.fetchall(),
                       headers=["Order ID", "Customer", "Date", "Total", "Status"],
                       tablefmt="grid"))
    finally:
        cur.close()
        conn.close()


def main():
    while True:
        print("""
========== RESTAURANT MANAGEMENT SYSTEM ==========
1. View food menu
2. Add menu item
3. Update menu item
4. Register customer
5. View customers
6. Place customer order
7. Generate / print bill
8. Record payment
9. Daily sales report
10. View order history
0. Exit
==================================================
""")
        choice = input("Enter choice: ").strip()
        try:
            if choice == "1":
                show_menu()
            elif choice == "2":
                add_menu_item()
            elif choice == "3":
                update_menu_item()
            elif choice == "4":
                register_customer()
            elif choice == "5":
                list_customers()
            elif choice == "6":
                place_order()
            elif choice == "7":
                print_bill()
            elif choice == "8":
                record_payment()
            elif choice == "9":
                daily_sales_report()
            elif choice == "10":
                order_history()
            elif choice == "0":
                print("Thank you for using Restaurant Management System.")
                break
            else:
                print("Invalid choice. Try again.")
        except Error as exc:
            print("Database error:", exc)
        except KeyboardInterrupt:
            print("\nOperation cancelled by user.")


if __name__ == "__main__":
    try:
        main()
    except Error as exc:
        print("Could not connect to MySQL. Check DB_CONFIG and ensure MySQL is running.")
        print("Details:", exc)
