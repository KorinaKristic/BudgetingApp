from dataclasses import dataclass
from datetime import datetime, date
import sqlite3
from typing import List, Optional
import csv
from pathlib import Path
import matplotlib.pyplot as plt

@dataclass
class Transaction:
    id: int
    dt: date
    amount: float
    category: str
    description: str = ""


@dataclass
class BudgetRule:
    category: str
    monthly_limit: float


class SQLiteData:
    def __init__(self, db_path: str = "budget.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self.conn.executescript("""
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS transactions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            dt          TEXT    NOT NULL,         -- YYYY-MM-DD
            amount      REAL    NOT NULL,         -- negativno=trošak, pozitivno=prihod
            category    TEXT    NOT NULL,
            description TEXT    NOT NULL DEFAULT ""
        );

        CREATE TABLE IF NOT EXISTS budgets (
            category      TEXT PRIMARY KEY,
            monthly_limit REAL NOT NULL CHECK (monthly_limit > 0)
        );

        CREATE INDEX IF NOT EXISTS idx_transactions_dt ON transactions(dt);
        CREATE INDEX IF NOT EXISTS idx_transactions_cat_dt ON transactions(category, dt);
        """)
        self.conn.commit()

    @property
    def transactions(self) -> List[Transaction]:
        cur = self.conn.execute(
            "SELECT id, dt, amount, category, description FROM transactions ORDER BY dt, id"
        )
        items = []
        for r in cur.fetchall():
            items.append(
                Transaction(
                    id=r["id"],
                    dt=date.fromisoformat(r["dt"]),
                    amount=float(r["amount"]),
                    category=r["category"],
                    description=r["description"],
                )
            )
        return items

    @property
    def budgets(self) -> List[BudgetRule]:
        cur = self.conn.execute("SELECT category, monthly_limit FROM budgets ORDER BY lower(category)")
        return [BudgetRule(r["category"], float(r["monthly_limit"])) for r in cur.fetchall()]

    def add_transaction(self, dt: date, amount: float, category: str, description: str = "") -> Transaction:
        amt = -abs(amount)  # kao i prije: sve što unosiš u "Unos troška" spremamo negativno
        cur = self.conn.execute(
            "INSERT INTO transactions(dt, amount, category, description) VALUES (?, ?, ?, ?)",
            (dt.isoformat(), amt, category, description),
        )
        self.conn.commit()
        return Transaction(cur.lastrowid, dt, amt, category, description)

    def get_budget_value(self, category: str) -> Optional[float]:
        cur = self.conn.execute(
            "SELECT monthly_limit FROM budgets WHERE category = ?",
            (category,),
        )
        row = cur.fetchone()
        return float(row["monthly_limit"]) if row else None

    def set_budget(self, category: str, value: float) -> None:
        self.conn.execute(
            """
            INSERT INTO budgets(category, monthly_limit)
            VALUES (?, ?)
            ON CONFLICT(category) DO UPDATE SET monthly_limit = excluded.monthly_limit
            """,
            (category, value),
        )
        self.conn.commit()

    def close(self):
        self.conn.close()

    def get_expenses(self, start: date, end: date, category: str | None = None):
        """
        Vraća samo troškove (amount < 0) u periodu [start, end],
        opcionalno filtrirano po kategoriji.
        """
        if category:
            cur = self.conn.execute(
                """
                SELECT id, dt, amount, category, description
                FROM transactions
                WHERE amount < 0
                  AND dt BETWEEN ? AND ?
                  AND category = ?
                ORDER BY dt, id
                """,
                (start.isoformat(), end.isoformat(), category),
            )
        else:
            cur = self.conn.execute(
                """
                SELECT id, dt, amount, category, description
                FROM transactions
                WHERE amount < 0
                  AND dt BETWEEN ? AND ?
                ORDER BY dt, id
                """,
                (start.isoformat(), end.isoformat()),
            )

        items = []
        for r in cur.fetchall():
            items.append(
                Transaction(
                    id=r["id"],
                    dt=date.fromisoformat(r["dt"]),
                    amount=float(r["amount"]),
                    category=r["category"],
                    description=r["description"],
                )
            )
        return items

    def get_budgets_dict(self) -> dict[str, float]:
        cur = self.conn.execute("SELECT category, monthly_limit FROM budgets")
        return {r["category"]: float(r["monthly_limit"]) for r in cur.fetchall()}

    def get_month_spent_by_category(self, year: int, month: int) -> dict[str, float]:
        """
        Vraća dict {kategorija: ukupno_potrošeno} za zadani mjesec.
        Potrošeno vraćamo kao pozitivnu vrijednost.
        """
        ym = f"{year:04d}-{month:02d}"
        cur = self.conn.execute(
            """
            SELECT category, SUM(-amount) AS spent
            FROM transactions
            WHERE amount < 0
              AND substr(dt, 1, 7) = ?
            GROUP BY category
            """,
            (ym,),
        )
        out = {}
        for r in cur.fetchall():
            out[r["category"]] = float(r["spent"] or 0.0)
        return out

    def get_all_transactions(self) -> List[Transaction]:
        cur = self.conn.execute(
            "SELECT id, dt, amount, category, description FROM transactions ORDER BY dt, id"
        )
        items = []
        for r in cur.fetchall():
            items.append(
                Transaction(
                    id=r["id"],
                    dt=date.fromisoformat(r["dt"]),
                    amount=float(r["amount"]),
                    category=r["category"],
                    description=r["description"],
                )
            )
        return items

def export_transactions_csv(transactions, filepath: str):
    """
    transactions: lista Transaction objekata
    CSV stupci: id, dt, amount, category, description
    """
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "dt", "amount", "category", "description"])
        for t in transactions:
            w.writerow([t.id, t.dt.isoformat(), f"{t.amount:.2f}", t.category, t.description])

def export_budgets_csv(budgets, filepath: str):
    """
    budgets: lista BudgetRule objekata
    CSV stupci: category, monthly_limit
    """
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["category", "monthly_limit"])
        for b in budgets:
            w.writerow([b.category, f"{b.monthly_limit:.2f}"])


class BudgetEngine:
    def __init__(self, data):
        self.data = data

    def month_status(self, year, month, soft_threshold=0.80):
        # Budžeti i potrošnja sad dolaze iz baze direktno
        budgets = self.data.get_budgets_dict()
        spent = self.data.get_month_spent_by_category(year, month)

        categories = sorted(set(list(budgets.keys()) + list(spent.keys())))

        result = {}
        for cat in categories:
            b = budgets.get(cat, 0.0)
            s = spent.get(cat, 0.0)
            r = b - s
            warnings = self._warnings(cat, b, s, r, soft_threshold)
            result[cat] = {"budget": b, "spent": s, "remaining": r, "warnings": warnings}

        return result

    def _warnings(self, cat, budget, spent, remaining, soft_threshold):
        w = []

        if budget <= 0 and spent > 0:
            w.append(f"[INFO] '{cat}': potrošeno {spent:.2f}, ali budžet nije postavljen.")
            return w

        if remaining < 0:
            w.append(f"[ALERT] Prekoračen budžet za '{cat}' za {abs(remaining):.2f}.")
            return w

        if budget > 0 and spent / budget >= soft_threshold:
            w.append(f"[WARN] '{cat}': blizu limita ({spent:.2f}/{budget:.2f}).")

        return w


def money(x):
    return f"{x:.2f}"

def fmt_date(d):
    return d.strftime("%d-%m-%Y")

def read_text(prompt):
    s = input(prompt).strip()
    if s == "0":
        return None
    return s

def read_float(prompt):
    s = input(prompt).strip()
    if s == "0":
        return None
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        print("Neispravan broj. Primjer: 12.50")
        return read_float(prompt)

def read_date_or_today(prompt):
    """
    Datum: DD-MM-YYYY
    Enter -> današnji datum
    0 -> povratak na meni
    """
    s = input(prompt).strip()
    if s == "0":
        return None
    if s == "":
        return datetime.now().date()
    try:
        return datetime.strptime(s, "%d-%m-%Y").date()
    except ValueError:
        print("Neispravan datum. Format je DD-MM-YYYY (npr. 01-12-2025) ili Enter za danas.")
        return read_date_or_today(prompt)

def read_month_or_current(prompt):
    """
    Mjesec: MM-YYYY
    Enter -> trenutni mjesec
    0 -> povratak na meni
    """
    s = input(prompt).strip()
    if s == "0":
        return None
    if s == "":
        now = datetime.now()
        return now.year, now.month
    try:
        d = datetime.strptime(s, "%m-%Y")
        return d.year, d.month
    except ValueError:
        print("Neispravno. Format je MM-YYYY (npr. 12-2025) ili Enter za trenutni mjesec.")
        return read_month_or_current(prompt)




def print_expenses_table(items):
    w_date = 10
    w_amt = 7
    w_cat = 9

    print()
    print(f"{'Datum':<{w_date}} | {'Iznos':>{w_amt}} | {'Kategorija':<{w_cat}} | Opis")
    print("-" * 60)

    total = 0.0
    for t in items:
        amt = -t.amount
        total += amt
        print(
            f"{fmt_date(t.dt):<{w_date}} | "
            f"{money(amt):>{w_amt}} | "
            f"{t.category:<{w_cat}} | "
            f"{t.description}"
        )

    print("-" * 60)
    print(f"Ukupno: {money(total)}")
    print()



class BudgetCLI:
    def __init__(self, data):
        self.data = data
        self.engine = BudgetEngine(data)

    def run(self):
        while True:
            print("\n=== BUDGET APP ===")
            print("1) Unos troška")
            print("2) Prikaz troškova u periodu")
            print("3) Postavi / izmijeni budžet")
            print("4) Status budžeta")
            print("5) Export u CSV")
            print("6) Analitika mjeseca")
            print("0) Izlaz")

            c = input("Odabir: ").strip()
            if c == "1":
                self.add_expense()
            elif c == "2":
                self.list_expenses_period()
            elif c == "3":
                self.set_budget()
            elif c == "4":
                self.show_status()
            elif c == "5":
                self.export_csv()
            elif c == "6":
                self.show_month_analytics()

            elif c == "0":
                break
            else:
                print("Nepoznata opcija.")

    def add_expense(self):
        print("\n--- Unos troška ---")
        print("(Upiši 0 za povratak na glavni meni)")

        dt = read_date_or_today("Datum (DD-MM-YYYY) [Enter=danas]: ")
        if dt is None: return

        cat = read_text("Kategorija: ")
        if cat is None: return
        if cat == "":
            print("Kategorija ne smije biti prazna.")
            return

        amt = read_float("Iznos (pozitivan broj): ")
        if amt is None: return
        if amt <= 0:
            print("Iznos mora biti pozitivan.")
            return

        desc = input("Opis (opcionalno): ").strip()
        tx = self.data.add_transaction(dt, amt, cat, desc)

        print(f"\nSpremljeno: {fmt_date(tx.dt)} | {money(-tx.amount)} | {tx.category} | {tx.description}")

        status = self.engine.month_status(dt.year, dt.month)
        warnings = status.get(cat, {}).get("warnings", [])
        if warnings:
            print("\nUpozorenja:")
            for w in warnings:
                print("  " + w)

    def list_expenses_period(self):
        print("\n--- Prikaz troškova u periodu ---")
        print("(Upiši 0 za povratak na glavni meni)")

        start = read_date_or_today("Od (DD-MM-YYYY) [Enter=danas]: ")
        if start is None: return

        end = read_date_or_today("Do (DD-MM-YYYY) [Enter=danas]: ")
        if end is None: return

        if end < start:
            print("Greška: 'Do' ne može biti prije 'Od'.")
            return

        cat_filter = read_text("Filter kategorije (prazno = sve): ")
        if cat_filter is None: return
        if cat_filter == "":
            cat_filter = None

        items = self.data.get_expenses(start, end, cat_filter)

        if not items:
            print("\nNema troškova u zadanom periodu.\n")
            return

        print_expenses_table(items)

    def set_budget(self):
        print("\n--- Postavi / izmijeni budžet ---")
        print("(Upiši 0 za povratak na glavni meni)")

        budgets = sorted(self.data.budgets, key=lambda b: b.category.lower())

        if budgets:
            print("\nPostojeće kategorije:")
            for i, b in enumerate(budgets, 1):
                print(f"{i}) {b.category} (trenutno: {money(b.monthly_limit)})")
            print("N) Dodaj novu kategoriju")

            pick = input("Odabir (broj ili N): ").strip()
            if pick == "0": return

            if pick.lower() == "n":
                cat = read_text("Nova kategorija: ")
                if cat is None: return
                if cat == "":
                    print("Kategorija ne smije biti prazna.")
                    return
            else:
                if not pick.isdigit():
                    print("Neispravan odabir.")
                    return
                idx = int(pick)
                if idx < 1 or idx > len(budgets):
                    print("Neispravan odabir.")
                    return
                cat = budgets[idx - 1].category
        else:
            print("Nema još postavljenih budžeta. Dodaj novu kategoriju.")
            cat = read_text("Nova kategorija: ")
            if cat is None: return
            if cat == "":
                print("Kategorija ne smije biti prazna.")
                return

        current = self.data.get_budget_value(cat)
        if current is not None:
            print(f"Trenutni budžet za '{cat}': {money(current)}")

        val = read_float("Novi mjesečni budžet (pozitivan broj): ")
        if val is None: return
        if val <= 0:
            print("Budžet mora biti pozitivan.")
            return

        self.data.set_budget(cat, val)
        print(f"Spremljeno: {cat} = {money(val)}")

    def show_status(self):
        print("\n--- Status budžeta ---")
        print("(Upiši 0 za povratak na glavni meni)")

        ym = read_month_or_current("Mjesec (MM-YYYY) [Enter=trenutni]: ")
        if ym is None: return
        y, m = ym

        status = self.engine.month_status(y, m)

        total_budget = sum(b.monthly_limit for b in self.data.budgets)
        total_spent = sum(info["spent"] for info in status.values())
        total_remaining = total_budget - total_spent

        print(f"\n=== {m:02d}-{y} ===")
        print(f"UKUPNO | budžet={money(total_budget)} | potrošeno={money(total_spent)} | preostalo={money(total_remaining)}")

        print("\nKategorija | Budžet   | Potrošeno | Preostalo")
        print("-" * 47)

        cats = sorted(status.keys())
        for cat in cats:
            info = status[cat]
            print(
                f"{cat:<9} | {money(info['budget']):>7} | {money(info['spent']):>8} | {money(info['remaining']):>9}"
            )

        warnings = []
        for cat in cats:
            warnings += status[cat]["warnings"]

        if warnings:
            print("\nUpozorenja:")
            for w in warnings:
                print("  " + w)
        print()

    def export_csv(self):
        print("\n--- Export u CSV ---")
        print("(Upiši 0 za povratak na glavni meni)")

        print("1) Export transakcija (SVE)")
        print("2) Export troškova (PERIOD + opcionalno kategorija)")
        print("3) Export budžeta")
        pick = input("Odabir: ").strip()
        if pick == "0":
            return

        default_dir = "exports"
        Path(default_dir).mkdir(parents=True, exist_ok=True)

        if pick == "1":
            filename = input(f"Naziv filea [Enter=transactions_all.csv]: ").strip()
            if filename == "0":
                return
            if filename == "":
                filename = "transactions_all.csv"
            filepath = str(Path(default_dir) / filename)

            # Dohvat svih transakcija
            if hasattr(self.data, "get_all_transactions"):
                txs = self.data.get_all_transactions()
            else:
                txs = self.data.transactions  # fallback

            export_transactions_csv(txs, filepath)
            print(f"Exportano: {filepath}")

        elif pick == "2":
            start = read_date_or_today("Od (DD-MM-YYYY) [Enter=danas]: ")
            if start is None: return
            end = read_date_or_today("Do (DD-MM-YYYY) [Enter=danas]: ")
            if end is None: return
            if end < start:
                print("Greška: 'Do' ne može biti prije 'Od'.")
                return

            cat_filter = read_text("Filter kategorije (prazno = sve): ")
            if cat_filter is None: return
            if cat_filter == "":
                cat_filter = None

            filename = input(f"Naziv filea [Enter=transactions_{start.isoformat()}_{end.isoformat()}.csv]: ").strip()
            if filename == "0":
                return
            if filename == "":
                filename = f"transactions_{start.isoformat()}_{end.isoformat()}.csv"
            filepath = str(Path(default_dir) / filename)

            if hasattr(self.data, "get_expenses"):
                txs = self.data.get_expenses(start, end, cat_filter)
            else:
                txs = []
                for t in self.data.transactions:
                    if not (start <= t.dt <= end):
                        continue
                    if cat_filter and t.category != cat_filter:
                        continue
                    txs.append(t)

            export_transactions_csv(txs, filepath)
            print(f"Exportano: {filepath}")

        elif pick == "3":
            filename = input(f"Naziv filea [Enter=budgets.csv]: ").strip()
            if filename == "0":
                return
            if filename == "":
                filename = "budgets.csv"
            filepath = str(Path(default_dir) / filename)

            budgets = self.data.budgets
            export_budgets_csv(budgets, filepath)
            print(f"Exportano: {filepath}")

        else:
            print("Nepoznata opcija.")

    def show_month_analytics(self):
        print("\n--- Analitika mjeseca ---")
        print("(Upiši 0 za povratak na glavni meni)")

        ym = read_month_or_current("Mjesec (MM-YYYY) [Enter=trenutni]: ")
        if ym is None:
            return
        y, m = ym

        # ukupno po kategorijama
        spent_by_category = self.data.get_month_spent_by_category(y, m)
        total_spent = sum(spent_by_category.values())

        print(f"\n=== ANALITIKA {m:02d}-{y} ===")
        print(f"Ukupno potrošeno: {money(total_spent)}")

        
        budgets = self.data.get_budgets_dict()

        print("\nTroškovi po kategorijama (u odnosu na budžet):")
        for cat, spent in sorted(spent_by_category.items(), key=lambda x: x[1], reverse=True):
            budget = budgets.get(cat)

            if budget and budget > 0:
                pct = spent / budget * 100
                print(f"  {cat:<10} {money(spent)} / {money(budget)}  ({pct:.1f}%)")
            else:
                print(f"  {cat:<10} {money(spent)} / NEMA BUDŽETA")


        # top kategorija
        if spent_by_category:
            top_cat = max(spent_by_category, key=spent_by_category.get)
            print(f"\nTop kategorija: {top_cat} ({money(spent_by_category[top_cat])})")

        # najveći pojedinačni trošak
        ym_str = f"{y:04d}-{m:02d}"
        cur = self.data.conn.execute(
            """
            SELECT id, dt, amount, category, description
            FROM transactions
            WHERE amount < 0
              AND substr(dt, 1, 7) = ?
            ORDER BY amount ASC
            LIMIT 1
            """,
            (ym_str,),
        )
        r = cur.fetchone()
        if r:
            print("\nNajveći pojedinačni trošak:")
            print(
                f"  {fmt_date(date.fromisoformat(r['dt']))} | "
                f"{money(-float(r['amount']))} | "
                f"{r['category']} | "
                f"{r['description']}"
            )

        # usporedba s prošlim mjesecom
        if m == 1:
            py, pm = y - 1, 12
        else:
            py, pm = y, m - 1

        prev_spent = self.data.get_month_spent_by_category(py, pm)
        prev_total = sum(prev_spent.values())

        diff = total_spent - prev_total
        pct = (diff / prev_total * 100) if prev_total > 0 else 0.0

        print("\nUsporedba s prošlim mjesecom:")
        print(f"  Prošli mjesec: {money(prev_total)}")
        print(f"  Razlika: {money(diff)} ({pct:.2f}%)")
        print()

        # --- GRAF: potrošnja po kategorijama (bar chart) ---
        if spent_by_category:
            cats = list(spent_by_category.keys())
            values = list(spent_by_category.values())

            plt.figure(figsize=(8, 5))
            plt.bar(cats, values)
            plt.title(f"Potrošnja po kategorijama ({m:02d}-{y})")
            plt.ylabel("Iznos")
            plt.xticks(rotation=45, ha="right")
            plt.tight_layout()

            Path("exports").mkdir(exist_ok=True)
            # Save as PNG
            png_fname = f"exports/spending_by_category_{y}_{m:02d}.png"
            plt.savefig(png_fname)

            plt.close()

            print(f"\nGraf spremljen u: {png_fname}")

        # --- PIE CHART: udjeli potrošnje po kategorijama ---
        if spent_by_category:
            plt.figure(figsize=(6, 6))
            plt.pie(
                spent_by_category.values(),
                labels=spent_by_category.keys(),
                autopct="%1.1f%%",
                startangle=90
            )
            plt.title(f"Udio potrošnje po kategorijama ({m:02d}-{y})")
            plt.tight_layout()

            pie_png = f"exports/spending_pie_{y}_{m:02d}.png"
            plt.savefig(pie_png)
            plt.close()

            print(f"Pie chart spremljen u: {pie_png}")


def d(s):
    return datetime.strptime(s, "%d-%m-%Y").date()

def main():

    data = SQLiteData("budget.db")
    try:
        BudgetCLI(data).run()
    finally:
        data.close()


class Analytics:
    def __init__(self, data: SQLiteData):
        self.data = data

    def month_analysis(self, year: int, month: int):
        spent_by_category = self.data.get_month_spent_by_category(year, month)
        total_spent = sum(spent_by_category.values())

        # Top kategorija
        if spent_by_category:
            top_category = max(spent_by_category, key=spent_by_category.get)
            top_value = spent_by_category[top_category]
        else:
            top_category, top_value = None, 0.0

        # Najveći pojedinačni trošak
        ym = f"{year:04d}-{month:02d}"
        cur = self.data.conn.execute(
            """
            SELECT id, dt, amount, category, description
            FROM transactions
            WHERE amount < 0
              AND substr(dt, 1, 7) = ?
            ORDER BY amount ASC
            LIMIT 1
            """,
            (ym,),
        )
        r = cur.fetchone()
        largest = None
        if r:
            largest = Transaction(
                id=r["id"],
                dt=date.fromisoformat(r["dt"]),
                amount=float(r["amount"]),
                category=r["category"],
                description=r["description"],
            )

        # Prošli mjesec
        if month == 1:
            py, pm = year - 1, 12
        else:
            py, pm = year, month - 1

        prev_spent = self.data.get_month_spent_by_category(py, pm)
        prev_total = sum(prev_spent.values())

        diff = total_spent - prev_total
        pct = (diff / prev_total * 100) if prev_total > 0 else 0.0

        return {
            "total": total_spent,
            "by_category": spent_by_category,
            "top": (top_category, top_value),
            "largest": largest,
            "prev_total": prev_total,
            "diff": diff,
            "pct": pct,
        }


if __name__ == "__main__":
    main()
