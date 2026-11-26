"""Gera data/raw/vendas.csv com 60 dias de vendas fictícias.

A semente fixa (random.seed) faz o arquivo sair igual toda vez:
isso importa para os evals, que vão comparar respostas com números esperados.
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRODUCTS = ROOT / "data" / "raw" / "produtos.csv"
OUTPUT = ROOT / "data" / "raw" / "vendas.csv"

# Quanto cada produto costuma vender por dia (em unidade de venda: kg ou un).
# Os campeões vendem mais; alguns ficam quase parados de propósito.
DAILY_DEMAND = {
    1: 0.9, 2: 0.3, 3: 0.4, 4: 0.05, 5: 1.5, 6: 0.2, 7: 0.6, 8: 0.3, 9: 0.3,
    10: 3.0, 11: 0.05, 12: 0.08, 13: 0.15, 14: 0.02, 15: 1.0, 16: 0.4,
    17: 4.0, 18: 1.2, 19: 0.6, 20: 0.1,
}


def main() -> None:
    random.seed(42)
    with PRODUCTS.open(encoding="utf-8") as f:
        products = {int(row["id"]): row for row in csv.DictReader(f)}

    start = date(2026, 9, 27)
    rows = []
    sale_id = 1
    for offset in range(60):
        day = start + timedelta(days=offset)
        if day.weekday() == 6:  # domingo a loja fecha
            continue
        for product_id, demand in DAILY_DEMAND.items():
            product = products[product_id]
            # Novembro aquece as vendas (festas de fim de ano).
            factor = 1.3 if day.month == 11 else 1.0
            expected = demand * factor
            if product["unidade_venda"] == "kg":
                # Venda por peso: várias vendas pequenas de 100 g a 1 kg.
                remaining = random.gauss(expected, expected * 0.4)
                while remaining > 0.05:
                    qty = round(min(remaining, random.choice([0.1, 0.2, 0.25, 0.5, 1.0])), 3)
                    rows.append((sale_id, day.isoformat(), product_id, qty, round(qty * float(product["preco"]), 2)))
                    sale_id += 1
                    remaining -= qty
            else:
                units = max(0, round(random.gauss(expected, expected * 0.5)))
                for _ in range(units):
                    rows.append((sale_id, day.isoformat(), product_id, 1, float(product["preco"])))
                    sale_id += 1

    with OUTPUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "data", "produto_id", "quantidade", "valor"])
        writer.writerows(rows)
    print(f"{len(rows)} vendas geradas em {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
