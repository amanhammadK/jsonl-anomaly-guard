import re
import math
from collections import Counter
from datetime import datetime, timedelta


class FraudDetectionAgent:

    HIGH_RISK_COUNTRIES = {
        "ng", "pk", "gh", "ke", "ph", "id", "vn", "ro", "bg", "cn",
        "ru", "ua", "in", "br", "mx", "ar", "co", "za", "tr", "ir",
        "kp", "sy", "ve", "mm", "et", "sn", "ml", "bf", "ne", "td",
    }

    SUSPICIOUS_LOCATION_KEYWORDS = {"unknown", "proxy", "vpn", "tor", "anonymous", "masked"}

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
        tx_count_1h = int(transaction.get("tx_count_1h", 1))
        tx_count_24h = int(transaction.get("tx_count_24h", 1))
        account_age_days = int(transaction.get("account_age_days", 365))
        country_code = transaction.get("country_code", "us").lower()
        hist_avg = float(transaction.get("historical_avg", amount))
        hist_std = float(transaction.get("historical_std", amount * 0.3 if amount > 0 else 100))

        signals = {}
        reasons = []

        s_amount = self._score_amount(amount, hist_avg, hist_std, account_age_days)
        signals["amount_anomaly"] = round(s_amount, 1)
        if s_amount > 30:
            reasons.append(f"Unusual transaction amount ${amount:.2f} (avg: ${hist_avg:.2f}, std: ${hist_std:.2f})")

        s_velocity = self._score_velocity(tx_count_1h, tx_count_24h)
        signals["velocity"] = round(s_velocity, 1)
        if s_velocity > 25:
            reasons.append(f"High transaction frequency: {tx_count_1h} in 1h, {tx_count_24h} in 24h")

        s_geo = self._score_geographic(country_code, location)
        signals["geographic"] = round(s_geo, 1)
        if s_geo > 20:
            reasons.append(f"Transaction from high-risk location: {location} ({country_code})")

        s_time = self._score_time(time_str)
        signals["time_anomaly"] = round(s_time, 1)
        if s_time > 15:
            reasons.append(f"Unusual transaction time: {time_str}")

        s_card = self._score_card_not_present(card_present, amount)
        signals["card_not_present"] = round(s_card, 1)
        if s_card > 15:
            reasons.append(f"Card-not-present transaction with high amount ${amount:.2f}")

        s_account = self._score_account_age(account_age_days, amount)
        signals["account_age"] = round(s_account, 1)
        if s_account > 15:
            reasons.append(f"New account ({account_age_days} days) with large transaction ${amount:.2f}")

        total = sum(signals.values())
        risk_score = min(100, max(0, total))
        risk_level = self._risk_level(risk_score)
        action = self._recommended_action(risk_score)

        return {
            "transaction_id": transaction.get("transaction_id", "TXN-UNKNOWN"),
            "risk_score": round(risk_score, 1),
            "risk_level": risk_level,
            "signals": signals,
            "reasons": reasons if reasons else ["No anomalies detected"],
            "recommended_action": action,
            "breakdown": {k: round(v, 1) for k, v in signals.items()},
        }

    def _score_amount(self, amount: float, hist_avg: float, hist_std: float, account_age: int) -> float:
        if amount <= 0:
            return 0
        if hist_std <= 0:
            hist_std = max(hist_avg * 0.1, 1)
        z_score = (amount - hist_avg) / hist_std
        score = 0.0
        if z_score > 2:
            score = min(40, (z_score - 2) * 15)
        elif z_score > 1.5:
            score = (z_score - 1.5) * 10
        if amount > 5000:
            score += 10
        elif amount > 1000:
            score += 5
        if account_age < 7 and amount > 500:
            score += 15
        return min(50, score)

    def _score_velocity(self, count_1h: int, count_24h: int) -> float:
        score = 0.0
        if count_1h > 5:
            score += min(35, (count_1h - 3) * 10)
        elif count_1h > 3:
            score += (count_1h - 2) * 8
        if count_24h > 15:
            score += min(20, (count_24h - 10) * 3)
        elif count_24h > 8:
            score += (count_24h - 5) * 2
        return min(50, score)

    def _score_geographic(self, country_code: str, location: str) -> float:
        score = 0.0
        if country_code in self.HIGH_RISK_COUNTRIES:
            score += 25
        loc_lower = location.lower()
        for keyword in self.SUSPICIOUS_LOCATION_KEYWORDS:
            if keyword in loc_lower:
                score += 15
                break
        return min(40, score)

    def _score_time(self, time_str: str) -> float:
        hour = self._parse_hour(time_str)
        if hour is None:
            return 5.0
        if 2 <= hour <= 5:
            return 20.0
        if 1 <= hour <= 6:
            return 12.0
        if hour >= 23 or hour <= 1:
            return 8.0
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
        if 0 <= hour <= 23:
            return hour
        return None

    def _score_card_not_present(self, card_present: bool, amount: float) -> float:
        if card_present:
            return 0
        if amount > 1000:
            return 25
        if amount > 500:
            return 18
        if amount > 100:
            return 10
        return 3

    def _score_account_age(self, days: int, amount: float) -> float:
        if days < 7 and amount > 1000:
            return 25
        if days < 7:
            return 15
        if days < 30 and amount > 2000:
            return 12
        if days < 30:
            return 6
        if days < 90 and amount > 5000:
            return 5
        return 0

    def _risk_level(self, score: float) -> str:
        if score >= 75:
            return "critical"
        if score >= 50:
            return "high"
        if score >= 25:
            return "medium"
        return "low"

    def _recommended_action(self, score: float) -> str:
        if score >= 75:
            return "Block transaction immediately and alert fraud team"
        if score >= 50:
            return "Hold transaction for manual review"
        if score >= 25:
            return "Flag for enhanced monitoring"
        return "Allow transaction"


if __name__ == "__main__":
    agent = FraudDetectionAgent()
    print(agent.evaluate_transaction({
        "amount": 6000.00,
        "location": "Unknown",
        "time": "03:00 AM",
        "tx_count_1h": 5,
        "tx_count_24h": 20,
        "account_age_days": 5,
        "country_code": "ng",
        "card_present": False,
        "historical_avg": 150.0,
        "historical_std": 75.0,
    }))
