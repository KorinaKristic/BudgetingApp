from datetime import date
from main import SQLiteData

DB_PATH = "budget.db"

def seed():
    data = SQLiteData(DB_PATH)
    try:
        # BUDŽETI
        budgets = [
            ("Hrana", 250.0),
            ("Prijevoz", 90.0),
            ("Režije", 180.0),
            ("Zabava", 80.0),
            ("Ostalo", 60.0),
        ]

        for cat, limit in budgets:
            data.set_budget(cat, limit)

        # TROŠKOVI
        expenses = [
            (date(2025, 12, 1), 12.50, "Hrana", "pekara"),
            (date(2025, 12, 2), 6.20, "Prijevoz", "tramvaj karta"),
            (date(2025, 12, 3), 45.20, "Hrana", "dućan"),
            (date(2025, 12, 4), 25.00, "Zabava", "kava + kino"),
            (date(2025, 12, 5), 20.00, "Prijevoz", "gorivo"),
            (date(2025, 12, 7), 18.00, "Zabava", "kino"),
            (date(2025, 12, 10), 65.00, "Režije", "internet"),
            (date(2025, 12, 12), 35.00, "Prijevoz", "servis"),
            (date(2025, 12, 15), 70.00, "Hrana", "shopping"),
            (date(2025, 12, 18), 95.00, "Režije", "struja"),
            (date(2025, 12, 20), 40.00, "Hrana", "dućan"),
            (date(2025, 12, 22), 30.00, "Zabava", "koncert"),
            (date(2025, 12, 24), 12.00, "Ostalo", "poklon"),
        ]

        for dt, amt, cat, desc in expenses:
            data.add_transaction(dt, amt, cat, desc)

        # PRIHODI (ručno, jer add_transaction radi samo troškove)
        incomes = [
            ("2025-12-19", 1200.00, "Prihod", "plaća"),
            ("2025-12-30", 150.00, "Prihod", "freelance"),
        ]

        data.conn.executemany(
            "INSERT INTO transactions(dt, amount, category, description) VALUES (?, ?, ?, ?)",
            incomes
        )
        data.conn.commit()

        print("Baza uspješno popunjena.")

    finally:
        data.close()

if __name__ == "__main__":
    seed()
