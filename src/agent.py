import re
import math
from datetime import datetime


class FraudDetectionAgent:
    HIGH_RISK_COUNTRIES = {"ng", "pk", "gh", "ke", "ph", "id", "vn", "ro", "bg", "cn", "ru", "br", "mx", "ar", "tr", "ir", "iq"}

    VELOCITY_WINDOWS = {
        "1h": 3,
        "6h": 8,
        "24h": 15,
    }

    AMOUNT_THRESHOLDS = {
        "micro": (0, 10),
        "small": (10, 100),
        "medium": (100, 1000),
        "large": (1000, 10000),
        "very_large": (10000, float("inf")),
    }

    def evaluate_transaction(self, transaction: dict) -> dict:
        amount = float(transaction.get("amount", 0))
        location = transaction.get("location", "Unknown")
        time_str = transaction.get("time", "12:00 AM")
        merchant = transaction.get("merchant", "")
        card_present = transaction.get("card_present", True)
        txn_count_1h = int(transaction.get("txn_count_1h", 1))
        txn_count_24h = int(transaction.get("txn_count_24h", 1))
        account_age_days = int(transaction.get("account_age_days", 365))
        country_code = transaction.get("country_code", "us").lower()

        scores = {}
        reasons = []

        scores["amount"] = self._score_amount(amount, txn_count_24h, account_age_days)
        if scores["amount"] > 30:
            reasons.append(f"Unusual transaction amount ${amount:.2f}")

        scores["velocity"] = self._score_velocity(txn_count_1h, txn_count_24h)
        if scores["velocity"] > 25:
            reasons.append(f"High transaction frequency: {txn_count_1h} in 1h, {txn_count_24h} in 24h")

        scores["geographic"] = self._score_geographic(country_code, location)
        if scores["geographic"] > 20:
            reasons.append(f"Transaction from high-risk location: {location}")

        scores["time"] = self._score_time(time_str)
        if scores["time"] > 15:
            reasons.append(f"Unusual transaction time: {time_str}")

        scores["card_not_present"] = self._score_card_not_present(card_present, amount)
        if scores["card_not_present"] > 15:
            reasons.append("Card-not-present transaction with high amount")

        scores["account_age"] = self._score_account_age(account_age_days)
        if scores["account_age"] > 15:
            reasons.append(f"New account: {account_age_days} days old")

        total = sum(scores.values())
        risk_score = min(100, max(0, total))

        action = self._determine_action(risk_score)

        return {
            "transaction_id": transaction.get("transaction_id", "TXN-UNKNOWN"),
            "risk_score": round(risk_score, 1),
            "action": action,
            "reasons": reasons if reasons else ["No anomalies detected"],
            "breakdown": {k: round(v, 1) for k, v in scores.items()},
        }

    def _score_amount(self, amount: float, txn_count_24h: int, account_age_days: int) -> float:
        if amount <= 0:
            return 0

        log_amount = math.log10(amount + 1)
        base = min(40, log_amount * 12)

        if txn_count_24h > 10:
            base *= 1.3
        if account_age_days < 30:
            base *= 1.4
        if amount > 5000:
            base += 15
        elif amount > 1000:
            base += 8

        return min(50, base)

    def _score_velocity(self, count_1h: int, count_24h: int) -> float:
        score = 0.0
        if count_1h > self.VELOCITY_WINDOWS["1h"]:
            score += min(40, (count_1h - self.VELOCITY_WINDOWS["1h"]) * 10)
        if count_24h > self.VELOCITY_WINDOWS["24h"]:
            score += min(30, (count_24h - self.VELOCITY_WINDOWS["24h"]) * 3)
        return min(50, score)

    def _score_geographic(self, country_code: str, location: str) -> float:
        score = 0.0
        if country_code in self.HIGH_RISK_COUNTRIES:
            score += 25
        suspicious_patterns = ["unknown", "proxy", "vpn", "tor"]
        loc_lower = location.lower()
        for pattern in suspicious_patterns:
            if pattern in loc_lower:
                score += 15
                break
        return min(40, score)

    def _score_time(self, time_str: str) -> float:
        hour = self._parse_hour(time_str)
        if hour is None:
            return 5.0
        if 1 <= hour <= 5:
            return 20.0
        if 6 <= hour <= 8 or 22 <= hour <= 23:
            return 10.0
        return 0.0

    def _parse_hour(self, time_str: str):
        match = re.match(r'(\d{1,2}):(\d{2})\s*(AM|PM|am|pm)?', time_str)
        if not match:
            return None
        hour = int(match.group(1))
        period = match.group(3)
        if period:
            period = period.upper()
            if period == "AM" and hour == 12:
                hour = 0
            elif period == "PM" and hour != 12:
                hour += 12
        return hour

    def _score_card_not_present(self, card_present: bool, amount: float) -> float:
        if card_present:
            return 0
        if amount > 500:
            return 25
        if amount > 100:
            return 15
        return 5

    def _score_account_age(self, days: int) -> float:
        if days < 7:
            return 25
        if days < 30:
            return 15
        if days < 90:
            return 8
        return 0

    def _determine_action(self, score: float) -> str:
        if score >= 75:
            return "Block"
        if score >= 50:
            return "Review"
        if score >= 25:
            return "Flag"
        return "Allow"


if __name__ == "__main__":
    agent = FraudDetectionAgent()
    print(agent.evaluate_transaction({
        "amount": 6000.00,
        "location": "Unknown",
        "time": "03:00 AM",
        "txn_count_1h": 5,
        "txn_count_24h": 20,
        "account_age_days": 5,
        "country_code": "ng",
    }))
